#!/usr/bin/env python3
"""Pregnancy-only camera/production-preprocessing augmentation with transformed label boxes.

Reads only existing generated Pregnancy training/validation/test documents, never Drive photos.
All descendants of a source page retain that page's original split.
"""
import argparse,hashlib,json,os,shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2
import numpy as np
import yaml
from document_standardization import detect_page_quad,normalize_illumination,CANONICAL_CORNERS

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
DATA=SOURCE/'data/processed/all_forms/03_current_pregnancy/anchors'

def warped_labels(rows,matrix,width,height):
    output=[]
    for label,points in rows:
        points=cv2.perspectiveTransform(points[None].astype(np.float32),matrix)[0]
        if not np.isfinite(points).all():continue
        box=cv2.boxPoints(cv2.minAreaRect(points))
        if (box[:,0]<0).any() or (box[:,0]>=width).any() or (box[:,1]<0).any() or (box[:,1]>=height).any():
            frame=np.float32([[0,0],[width-1,0],[width-1,height-1],[0,height-1]])
            area,visible=cv2.intersectConvexConvex(box,frame)
            if visible is None or area/max(cv2.contourArea(box),1)<.35:continue
            box=cv2.boxPoints(cv2.minAreaRect(visible))
            box[:,0]=np.clip(box[:,0],0,width-1);box[:,1]=np.clip(box[:,1],0,height-1)
        if cv2.contourArea(box)<8:continue
        output.append((label,box/np.float32([width,height])))
    return output

def write_labels(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(''.join(str(k)+' '+' '.join(f'{v:.8f}' for v in points.reshape(-1))+'\n' for k,points in rows))

def process(item):
    split,path,out=item
    resolved=path.resolve()
    if not resolved.is_relative_to(SOURCE/'data/forms/03_current_pregnancy'):raise ValueError('Non-generated Pregnancy source: '+str(path))
    image=cv2.imread(str(resolved));assert image is not None
    height,width=image.shape[:2]
    rows=[]
    for line in (DATA/'labels'/split/(path.stem+'.txt')).read_text().splitlines():
        values=line.split();rows.append((int(values[0]),np.array(values[1:],np.float32).reshape(4,2)*[width,height]))
    target=out/'images'/split/path.name;target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():target.hardlink_to(resolved)
    write_labels(out/'labels'/split/(path.stem+'.txt'),[(k,p/[width,height]) for k,p in rows])
    seed=int(hashlib.sha256((split+path.stem+'pregnancy-camera-v1').encode()).hexdigest()[:8],16)
    rng=np.random.default_rng(seed);scale=min(1.,1850/max(width,height));w,h=round(width*scale),round(height*scale)
    page=cv2.resize(image,(w,h),interpolation=cv2.INTER_AREA)
    fw,fh=w+160,h+180
    corners=np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]])
    destination=np.float32([[rng.uniform(25,120),rng.uniform(20,120)],
        [fw-rng.uniform(25,120),rng.uniform(20,120)],
        [fw-rng.uniform(25,120),fh-rng.uniform(20,120)],
        [rng.uniform(25,120),fh-rng.uniform(20,120)]])
    camera_matrix=cv2.getPerspectiveTransform(corners,destination)
    rotation=cv2.getRotationMatrix2D((fw/2,fh/2),float(rng.uniform(-6,6)),float(rng.uniform(.96,1.06)))
    camera_matrix=np.vstack([rotation,[0,0,1]])@camera_matrix
    if rng.random()<.20:
        zoom=float(rng.uniform(1.1,1.3));camera_matrix=np.array([[zoom,0,-fw*(zoom-1)/2],[0,zoom,-fh*(zoom-1)/2],[0,0,1]])@camera_matrix
    full_matrix=camera_matrix@np.diag([w/width,h/height,1.])
    desk=tuple(float(v) for v in rng.uniform(50,180,3))
    camera=cv2.warpPerspective(page,camera_matrix,(fw,fh),borderValue=desk)
    yy,xx=np.mgrid[0:fh,0:fw].astype(np.float32);light=rng.uniform(.78,1.12)+(xx/fw-.5)*rng.uniform(-.5,.5)+(yy/fh-.5)*rng.uniform(-.2,.2)
    shadow=np.exp(-((xx/fw-rng.uniform(0,1))/.4)**2-((yy/fh-rng.uniform(0,1))/.6)**2)
    light*=1-shadow*rng.uniform(.1,.45)
    camera=np.clip(camera.astype(np.float32)*light[:,:,None]*rng.uniform(.91,1.09,3),0,255).astype(np.uint8)
    if rng.random()<.45:camera=cv2.GaussianBlur(camera,(3,3),float(rng.uniform(.35,.95)))
    # Resolution and JPEG losses occur before production illumination normalization.
    if rng.random()<.4:
        down=float(rng.uniform(.55,.85));small=cv2.resize(camera,None,fx=down,fy=down,interpolation=cv2.INTER_AREA);camera=cv2.resize(small,(fw,fh))
    ok,encoded=cv2.imencode('.jpg',camera,[cv2.IMWRITE_JPEG_QUALITY,int(rng.integers(55,95))]);assert ok;camera=cv2.imdecode(encoded,cv2.IMREAD_COLOR)
    camera_labels=warped_labels(rows,full_matrix,fw,fh)
    name=path.stem+'__camera';cv2.imwrite(str(out/'images'/split/(name+'.jpg')),camera,[cv2.IMWRITE_JPEG_QUALITY,92]);write_labels(out/'labels'/split/(name+'.txt'),camera_labels)
    quad=detect_page_quad(camera)
    # Include the real contour-warp fallback, even when it selects an inner table.
    # Only actually visible labels survive, and their coordinates follow that warp.
    if quad is not None:
        rectification=cv2.getPerspectiveTransform(quad,CANONICAL_CORNERS);processed=cv2.warpPerspective(camera,rectification,(1654,2339),borderValue=(255,255,255));processed_matrix=rectification@full_matrix
    else:processed=camera;processed_matrix=full_matrix
    processed=normalize_illumination(processed);ph,pw=processed.shape[:2];processed_labels=warped_labels(rows,processed_matrix,pw,ph)
    name=path.stem+'__processed';cv2.imwrite(str(out/'images'/split/(name+'.jpg')),processed,[cv2.IMWRITE_JPEG_QUALITY,92]);write_labels(out/'labels'/split/(name+'.txt'),processed_labels)
    return dict(split=split,source=str(resolved),group=path.stem,seed=seed,original_labels=len(rows),camera_labels=len(camera_labels),processed_labels=len(processed_labels),used_contour=quad is not None)

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--refresh',action='store_true');args=p.parse_args();out=args.output.resolve()
    if args.refresh:assert out.is_relative_to(ROOT/'ai/runs/pregnancy-label-recovery') and (out/'provenance.json').is_file()
    out.mkdir(parents=True,exist_ok=args.refresh)
    cv2.setNumThreads(1);items=[]
    for split in ['train','val','test']:
        for path in sorted((DATA/'images'/split).glob('*.jpg')):items.append((split,path,out))
        (out/'images'/split).mkdir(parents=True,exist_ok=True);(out/'labels'/split).mkdir(parents=True,exist_ok=True)
    assert len(items)==600
    records=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i,row in enumerate(pool.map(process,items),1):
            records.append(row)
            if i%50==0:print('prepared',i,'/',len(items),flush=True)
            if i%50==0 and shutil.disk_usage(ROOT).free<12.25*2**30:raise RuntimeError('Arch free-space reserve reached')
    names=yaml.safe_load((DATA/'dataset.yaml').read_text())['names'];assert len(names)==50
    config=dict(path=str(out),train='images/train',val='images/val',test='images/test',names=names);(out/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
    counts={};groups={}
    for split in ['train','val','test']:
        frequency=Counter()
        for path in (out/'labels'/split).glob('*.txt'):
            for line in path.read_text().splitlines():
                values=line.split();assert len(values)==9
                points=np.array(values[1:],float);assert np.isfinite(points).all() and points.min()>=0 and points.max()<=1
                frequency[int(values[0])]+=1
        assert set(frequency)==set(range(50));counts[split]=dict(images=len(list((out/'images'/split).glob('*.jpg'))),labels=dict(frequency))
        groups[split]={r['group'] for r in records if r['split']==split}
    assert not (groups['train']&groups['val'] or groups['train']&groups['test'] or groups['val']&groups['test'])
    (out/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    report=dict(source=str(DATA),drive_testdata_used=False,source_groups_disjoint=True,counts=counts,variants=['original','camera','production_processed'])
    (out/'provenance.json').write_text(json.dumps(report,indent=2));print(json.dumps({s:counts[s]['images'] for s in counts}),flush=True)

if __name__=='__main__':main()
