#!/usr/bin/env python3
"""GNHK auxiliary recognition data, with document-disjoint validation/test.

These are annotation crops for teaching recognition, not a Form 1 detector
benchmark. Form 1 production crops remain in the mixed training curriculum.
"""
import argparse
import collections
import hashlib
import json
import unicodedata
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from robust_crop_processing import straighten_crop,augment_crop


def ordered_quad(points):
    points=np.float32(points)
    # GNHK quadrilaterals have both windings and different start corners.
    # Treating x0/y0 -> x1/y1 as the top edge can rotate a word 90 degrees.
    # Two smallest y coordinates can be BOTH left corners on a long slanted
    # line. Preserve the cyclic polygon instead of sorting it into y pairs.
    center=points.mean(axis=0)
    angles=np.arctan2(points[:,1]-center[1],points[:,0]-center[0])
    points=points[np.argsort(angles)]
    return np.roll(points,-int(np.argmin(points.sum(axis=1))),axis=0)


def word_crop(image, points, padding=.35, return_geometry=False, mask_polygons=None):
    points=ordered_quad(points)
    width=max(np.linalg.norm(points[1]-points[0]),np.linalg.norm(points[2]-points[3]))
    height=max(np.linalg.norm(points[3]-points[0]),np.linalg.norm(points[2]-points[1]))
    if min(width,height)<4: return None
    width,height=max(4,round(width)),max(4,round(height))
    matrix=cv2.getPerspectiveTransform(points,np.float32([[0,0],[width,0],[width,height],[0,height]]))
    pad=max(4,round(height*padding))
    matrix=np.float64([[1,0,pad],[0,1,pad],[0,0,1]])@matrix
    crop=cv2.warpPerspective(image,matrix,(width+2*pad,height+2*pad),borderValue=(255,255,255))
    original_h,original_w=crop.shape[:2]
    scale=min(1.,160/crop.shape[0],1400/crop.shape[1])
    if scale<1: crop=cv2.resize(crop,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    geometry=np.float32([[pad,pad],[pad+width,pad],[pad+width,pad+height],[pad,pad+height]])
    geometry*=np.float32([crop.shape[1]/original_w,crop.shape[0]/original_h])
    if mask_polygons is not None:
        effective=np.diag([crop.shape[1]/original_w,crop.shape[0]/original_h,1.])@matrix
        mask=np.zeros(crop.shape[:2],np.uint8)
        for polygon in mask_polygons:
            mapped=cv2.perspectiveTransform(np.float32(polygon)[None],effective)[0]
            cv2.fillConvexPoly(mask,cv2.convexHull(np.round(mapped).astype(np.int32)),255)
        mask=cv2.dilate(mask,np.ones((5,5),np.uint8))
        crop=np.where(mask[:,:,None]>0,crop,255).astype(np.uint8)
    return (crop,geometry) if return_geometry else crop


def line_annotations(annotations):
    grouped=collections.defaultdict(list)
    for item in annotations: grouped[item['line_idx']].append(item)
    result=[]
    for line_index,items in sorted(grouped.items()):
        if any(item.get('type')!='H' or '%' in item['text'] or not item['text'].strip() for item in items): continue
        items=sorted(items,key=lambda item:np.mean([item['polygon'][f'x{k}'] for k in range(4)]))
        chunks=[];chunk=[]
        for item in items:
            if chunk and (len(' '.join(x['text'].strip() for x in chunk+[item]))>32 or len(chunk)>=5):
                chunks.append(chunk);chunk=[]
            chunk.append(item)
        if chunk: chunks.append(chunk)
        for chunk in chunks:
            if len(chunk)<2:continue
            text=' '.join(item['text'].strip() for item in chunk)
            polygons=[[[item['polygon'][f'x{k}'],item['polygon'][f'y{k}']] for k in range(4)] for item in chunk]
            corners=cv2.boxPoints(cv2.minAreaRect(np.float32(polygons).reshape(-1,2)))
            result.append({'text':text,'type':'H','word_polygons':polygons,
                'polygon':{key:float(corners[k,j]) for k in range(4) for j,key in enumerate([f'x{k}',f'y{k}'])}})
    return result


def prepare_document(task):
    archive_path,name,output,lines_only,preprocessing,*options=task
    isolate_annotations=options[0] if options else False
    clean_only=options[1] if len(options)>1 else False
    audit_horizontal=options[2] if len(options)>2 else False
    cv2.setNumThreads(1)
    stem=Path(name).stem
    split='test' if archive_path.name=='test_data.zip' else ('val' if int(hashlib.sha256(stem.encode()).hexdigest()[:8],16)%10==0 else 'train')
    rows=[]; rejected=collections.Counter()
    with zipfile.ZipFile(archive_path) as archive:
        image_name=str(Path(name).with_suffix('.jpg'))
        if image_name not in archive.namelist(): return stem,split,[],{'missing_image':1}
        image=cv2.imdecode(np.frombuffer(archive.read(image_name),np.uint8),cv2.IMREAD_COLOR)
        if image is None: raise ValueError(image_name)
        annotations=json.loads(archive.read(name))
        if lines_only:
            annotations=line_annotations(annotations)
        for index,item in enumerate(annotations):
            text=unicodedata.normalize('NFC',item['text']).strip()
            if item.get('type')!='H' or not text or '%' in text or len(text)>32:
                rejected['not_readable_handwritten_word']+=1; continue
            if any(unicodedata.category(c).startswith('L') and 'LATIN' not in unicodedata.name(c,'') for c in text):
                rejected['non_latin']+=1; continue
            poly=item['polygon']; points=[[poly[f'x{k}'],poly[f'y{k}']] for k in range(4)]
            result=word_crop(image,points,return_geometry=True,
                mask_polygons=item.get('word_polygons',[points]) if isolate_annotations else None)
            if result is None: rejected['small_geometry']+=1; continue
            crop,geometry=result
            identity=f'gnhk_{stem}_{"line_" if lines_only else ""}{index:04d}'
            for variant in (['clean','augmented'] if split=='train' and not clean_only else ['clean']):
                seed=int(hashlib.sha256((identity+variant).encode()).hexdigest()[:8],16)
                rng=np.random.default_rng(seed)
                if variant=='augmented': view,augmentation=augment_crop(crop,rng,float(rng.uniform(.3,1.7)),return_transform=True)
                else: view,augmentation=crop,np.eye(3)
                view,processing=straighten_crop(view,return_transform=True,protect_center=.8 if preprocessing=='protected_deskew' else 0.)
                mapped=cv2.perspectiveTransform(geometry[None],processing@augmentation)[0]
                vh,vw=view.shape[:2]
                intersection,_=cv2.intersectConvexConvex(cv2.convexHull(mapped),np.float32([[0,0],[vw,0],[vw,vh],[0,vh]]))
                coverage=float(intersection/max(1.,cv2.contourArea(mapped)))
                if coverage<.98:
                    rejected['preprocessing_clipped_'+variant]+=1
                    continue
                if audit_horizontal and split=='train':
                    frames=max(32,min(2048,128*vw//vh))//8
                    required=len(text)+sum(a==b for a,b in zip(text,text[1:]))
                    if frames<required:
                        rejected['training_insufficient_horizontal_ctc_frames']+=1
                        continue
                path=output/'images'/split/(identity+'_'+variant+'.png'); path.parent.mkdir(parents=True,exist_ok=True)
                if not cv2.imwrite(str(path),view): raise OSError(path)
                rows.append({'path':str(path),'file_name':str(path),'text':text,'split':split,
                             'group':'gnhk_'+stem,'sample_id':identity,'font':'real_handwriting',
                             'field':'auxiliary_line' if lines_only else 'auxiliary_word','variant':'clean','training_variant':variant,
                             'source_kind':'real_handwriting','preprocessing':preprocessing,
                             'preprocessing_glyph_coverage':coverage,
                             'glyph_polygon_in_crop':mapped.tolist(),
                             'annotation_isolation':isolate_annotations,
                             'quad_ordering':'cyclic_minimum_sum_v2',
                             'license':'CC-BY-4.0','source_document':stem,'annotation_crop':True})
    return stem,split,rows,dict(rejected)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw',type=Path,required=True)
    parser.add_argument('--base',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--lines-only',action='store_true')
    parser.add_argument('--isolate-annotations',action='store_true')
    parser.add_argument('--clean-only',action='store_true')
    parser.add_argument('--real-only',action='store_true')
    parser.add_argument('--audit-horizontal-ctc',action='store_true',help='Remove unalignable auxiliary TRAINING labels; retain all evaluation cases.')
    parser.add_argument('--splits',nargs='+',choices=['train','val','test'],default=['train','val','test'])
    parser.add_argument('--preprocessing',choices=['deskew','protected_deskew'],default='protected_deskew')
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    args.output=args.output.resolve(); args.output.mkdir(parents=True)
    cv2.setNumThreads(1)
    rows=[]; rejected=collections.Counter(); documents=collections.defaultdict(set)
    tasks=[]
    for archive_name in ['train_data.zip','test_data.zip']:
        with zipfile.ZipFile(args.raw/archive_name) as archive:
            for name in sorted(archive.namelist()):
                if not name.endswith('.json'): continue
                stem=Path(name).stem
                split='test' if archive_name=='test_data.zip' else ('val' if int(hashlib.sha256(stem.encode()).hexdigest()[:8],16)%10==0 else 'train')
                if split in args.splits:
                    tasks.append((args.raw/archive_name,name,args.output,args.lines_only,args.preprocessing,args.isolate_annotations,args.clean_only,args.audit_horizontal_ctc))
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for document_index,(stem,split,new_rows,counts) in enumerate(executor.map(prepare_document,tasks)):
            rows.extend(new_rows); rejected.update(counts); documents[split].add(stem)
            if (document_index+1)%50==0: print(document_index+1,'/',len(tasks),'documents',len(rows),'crops',flush=True)
    for a,b in [('train','val'),('train','test'),('val','test')]:
        assert not documents[a].intersection(documents[b])
    # Evaluation contains both Form 1 and real-handwriting subsets. Never present
    # their pooled number as Form 1 end-to-end accuracy.
    real_rows=list(rows)
    base=[] if args.real_only else [json.loads(x) for x in (args.base/'manifest.jsonl').read_text().splitlines()]
    rows=base+rows
    for split in ['train','val','test']:
        (args.output/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in rows if r['split']==split))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    (args.output/'real_handwriting_manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in real_rows))
    report={'kind':'Auxiliary real handwriting recognition; annotation crops, NOT Form 1 pipeline qualification',
            'source':'https://github.com/GoodNotes/GNHK-dataset','license':'CC-BY-4.0',
            'lines_only':args.lines_only,
            'annotation_isolation':args.isolate_annotations,'clean_only':args.clean_only,'requested_splits':args.splits,
            'quad_ordering':'cyclic_minimum_sum_v2','training_horizontal_ctc_audited':args.audit_horizontal_ctc,
            'preprocessing':args.preprocessing,'glyph_preservation_checked':True,
            'download_mirror':'https://huggingface.co/datasets/staghado/GNHK-Dataset',
            'document_disjoint_splits':True,'writer_disjoint_splits_verified':False,
            'official_test_excluded_from_training':True,'base':str(args.base.resolve()),
            'documents':{k:len(v) for k,v in documents.items()},
            'real_crop_counts':dict(collections.Counter(r['split'] for r in real_rows)),
            'total_counts':dict(collections.Counter(r['split'] for r in rows)),'rejected':dict(rejected)}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (args.output/'ATTRIBUTION.txt').write_text('GNHK: A Dataset for English Handwriting in the Wild. Alex W. C. Lee, Jonathan Chung, Marco Lee. ICDAR 2021. CC BY 4.0. https://github.com/GoodNotes/GNHK-dataset\nDerived word images: polygon rectification, margin padding, crop straightening, and camera augmentation.\n')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
