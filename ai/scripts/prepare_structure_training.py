#!/usr/bin/env python3
"""Vector-derived outline targets and camera label augmentation; organizer data only.

Classes are outlines, never checkbox state or cell contents. Splits are inherited
from source documents, including every crop and augmentation of each document.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil

import cv2
import fitz
import numpy as np
import yaml

from document_standardization import normalize_illumination, preserving_canvas
from prepare_pregnancy_label_training import warped_labels, write_labels

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
PDF = SOURCE/'data/organizer/data/Paper Registry/dossiers_specimen_10_patientes.pdf'
FORMS = ['RecordDetails', 'MotherHistory', 'Pregnancy', 'Delivery', 'MotherEarlyPP',
         'NeonateEarlyPN', 'MotherLatePP', 'NeonateLatePN']
W, H = 1654, 2339


def reserve():
    if shutil.disk_usage(ROOT).free < 12.25*2**30:
        raise RuntimeError('Stopped before Arch free-space reserve; more space is needed')


def outlines(page):
    """Find bounded faces of the printed vector line graph, without any text.

    Rasterizing just strokes handles shared table edges and merged cells. Large
    isolated panels/stamps are excluded: a cell must have a neighboring cell.
    Blue specimen handwriting and filled backgrounds never enter the graph.
    """
    scale = np.float32([W/page.rect.width, H/page.rect.height])
    mask = np.zeros((H, W), np.uint8)
    for drawing in page.get_drawings():
        color = drawing.get('color')
        if color is None or color[2] > color[0]+.2 or max(color) > .55:
            continue
        for item in drawing['items']:
            if item[0] == 'l':
                a, b = item[1:]
                cv2.line(mask, tuple(np.rint(np.array(a)*scale).astype(int)),
                         tuple(np.rint(np.array(b)*scale).astype(int)), 255, 2)
            elif item[0] == 're':
                r = item[1]
                points = np.array([[r.x0,r.y0],[r.x1,r.y0],[r.x1,r.y1],[r.x0,r.y1]])*scale
                cv2.polylines(mask, [np.rint(points).astype(np.int32)], True, 255, 2)
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    boxes, checks = [], []
    if hierarchy is None:
        return []
    for contour, info in zip(contours, hierarchy[0]):
        # White bounded faces are direct children of the black line graph.
        if info[3] < 0:
            continue
        depth, parent = 0, info[3]
        while parent >= 0:
            depth += 1
            parent = hierarchy[0][parent][3]
        if depth % 2 != 1:
            continue
        rect = cv2.minAreaRect(contour)
        a, b = sorted(rect[1])
        if a < 10 or cv2.contourArea(contour)/max(a*b,1) < .82:
            continue
        rect = (rect[0], (rect[1][0]+1.4, rect[1][1]+1.4), rect[2])
        points = cv2.boxPoints(rect)
        if 14 <= a <= 29 and 14 <= b <= 29 and b/a < 1.3:
            checks.append((0, points))
        elif a >= 30 and b >= 40:
            boxes.append(points)
    cells = []
    # Shared boundary length distinguishes actual table faces from page panels.
    for i, box in enumerate(boxes):
        found = False
        for j, other in enumerate(boxes):
            if i == j:
                continue
            for a, b in zip(box, np.roll(box,-1,axis=0)):
                length = np.linalg.norm(b-a)
                axis = (b-a)/length
                normal = np.array([-axis[1],axis[0]])
                for c, d in zip(other,np.roll(other,-1,axis=0)):
                    if max(abs(np.dot(c-a,normal)),abs(np.dot(d-a,normal))) > 7:
                        continue
                    ends = sorted([np.dot(c-a,axis),np.dot(d-a,axis)])
                    overlap = min(length,ends[1])-max(0,ends[0])
                    if overlap > .65*min(length,np.linalg.norm(d-c)) and overlap > 25:
                        found = True
                        break
                if found:
                    break
            if found:
                break
        if found:
            cells.append((1,box))
    return checks+cells


def link(source, target):
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():
        target.hardlink_to(source.resolve())


def save_image(path, image):
    path.parent.mkdir(parents=True,exist_ok=True)
    assert cv2.imwrite(str(path),image,[cv2.IMWRITE_JPEG_QUALITY,84])


def overlay(image, rows, path):
    image=image.copy()
    for cls, box in rows:
        cv2.polylines(image,[np.rint(box).astype(np.int32)],True,
                      (40,180,20) if cls==0 else (220,80,20),2)
    save_image(path, image)


def camera(image, rng, normalized=False):
    h,w=image.shape[:2]
    # Training includes rotated and zoomed camera views and corrected outputs.
    s=min(1.,1750/max(h,w));nw,nh=round(w*s),round(h*s)
    image=cv2.resize(image,(nw,nh),interpolation=cv2.INTER_AREA)
    fw,fh=nw+100,nh+120
    source=np.float32([[0,0],[nw-1,0],[nw-1,nh-1],[0,nh-1]])
    dest=np.float32([[rng.uniform(10,85),rng.uniform(10,90)],
                     [fw-rng.uniform(10,85),rng.uniform(10,90)],
                     [fw-rng.uniform(10,85),fh-rng.uniform(10,90)],
                     [rng.uniform(10,85),fh-rng.uniform(10,90)]])
    matrix=cv2.getPerspectiveTransform(source,dest)
    rotate=np.vstack([cv2.getRotationMatrix2D((fw/2,fh/2),rng.uniform(-18,18),rng.uniform(.92,1.15)),[0,0,1]])
    matrix=rotate@matrix@np.diag([nw/w,nh/h,1.])
    output=cv2.warpPerspective(image,rotate@cv2.getPerspectiveTransform(source,dest),(fw,fh),borderValue=tuple(rng.uniform(45,185,3)))
    yy,xx=np.mgrid[0:fh,0:fw].astype(np.float32)
    light=rng.uniform(.75,1.12)+(xx/fw-.5)*rng.uniform(-.6,.6)+(yy/fh-.5)*rng.uniform(-.3,.3)
    light*=1-rng.uniform(.12,.5)*np.exp(-((xx/fw-rng.random())/.3)**2-((yy/fh-rng.random())/.5)**2)
    output=np.clip(output.astype(np.float32)*light[...,None]*rng.uniform(.88,1.1,3),0,255).astype(np.uint8)
    if rng.random()<.4:
        output=cv2.GaussianBlur(output,(3,3),rng.uniform(.4,1.0))
    ok,encoded=cv2.imencode('.jpg',output,[cv2.IMWRITE_JPEG_QUALITY,int(rng.integers(45,94))]);assert ok
    output=cv2.imdecode(encoded,cv2.IMREAD_COLOR)
    if normalized:
        # The same preserving-canvas and illumination implementation used upstream.
        # Inversion is known synthetic geometry, not claimed to test registration.
        fitted=preserving_canvas(np.linalg.inv(matrix),fw,fh)
        if fitted is not None:
            correction,size,_=fitted
            output=cv2.warpPerspective(output,correction,size,borderValue=(255,255,255))
            matrix=correction@matrix
        output=normalize_illumination(output)
    if rng.random()<.25:
        # Cover all right-angle orientations, not just upright camera input.
        oh,ow=output.shape[:2]
        turns=int(rng.integers(1,4))
        rotations={1:np.array([[0,-1,oh-1],[1,0,0],[0,0,1]]),
                   2:np.array([[-1,0,ow-1],[0,-1,oh-1],[0,0,1]]),
                   3:np.array([[0,1,0],[-1,0,ow-1],[0,0,1]])}
        output=np.ascontiguousarray(np.rot90(output,-turns))
        matrix=rotations[turns]@matrix
    return output,matrix


def prepare(out, forms=None):
    reserve();out.mkdir(parents=True,exist_ok=False);cv2.setNumThreads(1)
    doc=fitz.open(PDF)
    directories=sorted((SOURCE/'data/processed/all_forms').glob('*/anchors/dataset.yaml'))
    manifest=[];summary={};structure_classes=set()
    for number,(form,config) in enumerate(zip(FORMS,directories),1):
        if forms and form not in forms:
            continue
        data=config.parent;generated=SOURCE/'data/forms'/data.parent.name
        metadata={r['image_filename']:r for r in map(json.loads,(generated/'annotations.jsonl').read_text().splitlines())}
        vector=outlines(doc[number-1]);counts=Counter(k for k,_ in vector)
        structure_classes.update(counts)
        assert counts[0]>0 or form=='Pregnancy'
        if form in ('MotherHistory','Pregnancy'):
            assert counts[1]>=60, (form,counts)
        # Validate exact source artwork against a clean generated document.
        clean=next(r for r in metadata.values() if r['profile']=='clean')
        clean_image=cv2.imread(str(generated/'images'/clean['image_filename']))
        overlay(clean_image,vector,out/'previews'/f'{form}_vector.jpg')
        shared=out/'shared';labels=out/'labels'/form
        names=yaml.safe_load(config.read_text())['names']
        groups={};form_counts={}
        for split in ('train','val','test'):
            sources=sorted((data/'images'/split).glob('*.jpg'))
            groups[split]=[p.stem for p in sources]
            shared_sources=set(p.name for p in sources[::3])
            for index,path in enumerate(sources):
                reserve()
                assert path.resolve().is_relative_to(generated/'images')
                meta=metadata[path.name]
                assert {'train':'train','validation':'val','synthetic_test':'test'}[meta['split']]==split
                original=generated/'images'/path.name
                anchor_rows=[]
                for line in (data/'labels'/split/(path.stem+'.txt')).read_text().splitlines():
                    v=line.split();anchor_rows.append((int(v[0]),np.float32(v[1:]).reshape(4,2)*[W,H]))
                link(original,labels/'images'/split/path.name)
                link(data/'labels'/split/(path.stem+'.txt'),labels/'labels'/split/(path.stem+'.txt'))
                outline_rows=warped_labels(vector,np.asarray(meta['distortions']['homography']),W,H)
                outline_pixels=[(k,p*[W,H]) for k,p in outline_rows]
                if path.name in shared_sources:
                    link(original,shared/'images'/split/path.name)
                    write_labels(shared/'labels'/split/(path.stem+'.txt'),outline_rows)
                # Camera/normalized views cover half of every source split.
                augment=index%2==0
                tile=path.name in shared_sources and index%2==0
                if augment or tile:
                    image=cv2.imread(str(original));assert image is not None
                seed=int(hashlib.sha256((form+path.stem+'structure-v1').encode()).hexdigest()[:8],16)
                rng=np.random.default_rng(seed)
                if augment:
                    processed,matrix=camera(image,rng,normalized=index%4==0)
                    h,w=processed.shape[:2];name=path.stem+'__aug.jpg'
                    target=labels/'images'/split/name;save_image(target,processed)
                    write_labels(labels/'labels'/split/(Path(name).stem+'.txt'),warped_labels(anchor_rows,matrix,w,h))
                    link(target,shared/'images'/split/name)
                    write_labels(shared/'labels'/split/(Path(name).stem+'.txt'),warped_labels(outline_pixels,matrix,w,h))
                    if index==0:
                        rows=[(k,p*[w,h]) for k,p in warped_labels(outline_pixels,matrix,w,h)]
                        overlay(processed,rows,out/'previews'/f'{form}_{split}_aug.jpg')
                if tile:
                    # Enlarge tiny checkboxes; also include table interiors/negatives.
                    choices=[p for k,p in outline_pixels if k==0] or [p for _,p in outline_pixels]
                    center=choices[index%len(choices)].mean(0) if choices else np.array([W/2,H/2])
                    size=800;left=int(np.clip(center[0]-rng.uniform(.3,.7)*size,0,W-size));top=int(np.clip(center[1]-rng.uniform(.3,.7)*size,0,H-size))
                    crop=image[top:top+size,left:left+size]
                    matrix=np.array([[1,0,-left],[0,1,-top],[0,0,1.]])
                    name=path.stem+'__tile.jpg';save_image(shared/'images'/split/name,crop)
                    # Partially visible outlines are legitimate objects too; their
                    # clipped targets follow the same production-label convention.
                    rows=warped_labels(outline_pixels,matrix,size,size)
                    write_labels(shared/'labels'/split/(Path(name).stem+'.txt'),rows)
                manifest.append(dict(form=form,source=str(original),split=split,group=path.stem,seed=seed,augmented=augment,outline_source='organizer_pdf_vector_strokes'))
            form_counts[split]=len(list((labels/'images'/split).glob('*.jpg')))
        assert not(set(groups['train'])&set(groups['val']) or set(groups['train'])&set(groups['test']) or set(groups['val'])&set(groups['test']))
        (labels/'dataset.yaml').write_text(yaml.safe_dump(dict(path=str(labels),train='images/train',val='images/val',test='images/test',names=names),sort_keys=False))
        summary[form]=dict(vector_counts=dict(counts),label_images=form_counts,source=str(data),class_count=len(names))
        print(form,json.dumps(summary[form]),flush=True)
    finish(out,summary,manifest,structure_classes)


def finish(out,summary,manifest,structure_classes):
    shared=out/'shared'
    (shared/'dataset.yaml').write_text(yaml.safe_dump(dict(path=str(shared),train='images/train',val='images/val',test='images/test',names={0:'checkbox_outline',1:'table_cell_outline'}),sort_keys=False))
    # Validate every label coordinate and enforce class coverage on each split.
    for dataset in [shared]+[out/'labels'/f for f in summary]:
        for split in ('train','val','test'):
            frequency=Counter()
            for path in (dataset/'labels'/split).glob('*.txt'):
                for line in path.read_text().splitlines():
                    v=line.split();assert len(v)==9
                    coords=np.array(v[1:],float);assert np.isfinite(coords).all() and coords.min()>=0 and coords.max()<=1
                    frequency[int(v[0])]+=1
            expected=yaml.safe_load((dataset/'dataset.yaml').read_text())['names']
            expected_ids=structure_classes if dataset==shared else set(expected)
            assert set(frequency)==expected_ids, (dataset,split,expected_ids-set(frequency))
    report=dict(forms=summary,drive_testdata_used=False,source_groups_disjoint=True,shared_classes=['checkbox_outline','table_cell_outline'],scope='Generated organizer pages; no real-camera accuracy claim',shared_images={s:len(list((shared/'images'/s).glob('*.jpg'))) for s in ('train','val','test')})
    (out/'manifest.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in manifest))
    (out/'provenance.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)


def finalize_existing(out,forms):
    """Rebuild metadata and validate complete images without re-rendering them."""
    summary={};manifest=[];classes=set();doc=fitz.open(PDF)
    directories=sorted((SOURCE/'data/processed/all_forms').glob('*/anchors/dataset.yaml'))
    for number,(form,config) in enumerate(zip(FORMS,directories),1):
        if form not in forms:continue
        data=config.parent;generated=SOURCE/'data/forms'/data.parent.name
        vector=outlines(doc[number-1]);counts=Counter(k for k,_ in vector);classes.update(counts)
        image_counts={}
        for split in ['train','val','test']:
            sources=sorted((data/'images'/split).glob('*.jpg'))
            expected=set()
            for index,path in enumerate(sources):
                expected.add(path.name)
                if index%2==0:expected.add(path.stem+'__aug.jpg')
                assert (out/'labels'/form/'labels'/split/(path.stem+'.txt')).is_file()
                seed=int(hashlib.sha256((form+path.stem+'structure-v1').encode()).hexdigest()[:8],16)
                manifest.append(dict(form=form,source=str(generated/'images'/path.name),split=split,group=path.stem,seed=seed,augmented=index%2==0,outline_source='organizer_pdf_vector_strokes'))
            actual={p.name for p in (out/'labels'/form/'images'/split).glob('*.jpg')}
            assert actual==expected,(form,split,'Incomplete preparation')
            image_counts[split]=len(actual)
            expected_shared={p.name for p in sources[::3]}|{p.stem+'__aug.jpg' for i,p in enumerate(sources) if i%2==0}|{p.stem+'__tile.jpg' for i,p in enumerate(sources) if i%6==0}
            assert {p.name for p in (out/'shared/images'/split).glob('*.jpg')}==expected_shared
        summary[form]=dict(vector_counts=dict(counts),label_images=image_counts,source=str(data),class_count=len(yaml.safe_load(config.read_text())['names']))
    finish(out,summary,manifest,classes)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--forms',nargs='+',choices=FORMS);p.add_argument('--finalize-existing',action='store_true');a=p.parse_args()
    if a.finalize_existing:finalize_existing(a.output.resolve(),a.forms or FORMS)
    else:prepare(a.output.resolve(),a.forms)
