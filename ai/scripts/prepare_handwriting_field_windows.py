#!/usr/bin/env python3
"""Train local handwriting detection on field-sized windows and camera moire.

Window placement uses form geometry, not handwriting labels. Glyph annotations
are transformed into those windows only to supervise the detector.
"""
import argparse
import collections
import json
from pathlib import Path
import cv2
import numpy as np
import yaml
from diagnose_android_pipeline import Detection,rectify
from prepare_camera_pipeline_crops import FIELD_MAP

ROOT=Path(__file__).resolve().parents[2]


def camera_grid(image,rng):
    h,w=image.shape[:2]; yy,xx=np.mgrid[0:h,0:w].astype(np.float32)
    angle=float(rng.uniform(-.25,.25)); period=float(rng.uniform(2.1,4.5))
    first=np.sin(2*np.pi*(xx*np.cos(angle)+yy*np.sin(angle))/period+float(rng.uniform(0,6.28)))
    second=np.sin(2*np.pi*yy/float(rng.uniform(2.1,4.8))+float(rng.uniform(0,6.28)))
    signal=(first+second)*float(rng.uniform(5,18))
    image=cv2.GaussianBlur(image,(3,3),float(rng.uniform(.3,.65))).astype(np.float32)
    image+=signal[:,:,None]*np.float32(rng.uniform(.5,1.4,3))
    return np.clip(image,0,255).astype(np.uint8)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--train-pages',type=Path,required=True)
    p.add_argument('--val-pages',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    args.output=args.output.resolve(); args.output.mkdir(parents=True); cv2.setNumThreads(1)
    anchors=json.loads((ROOT/'app/src/main/assets/forms/pregnancy_monitoring/anchors.json').read_text())['classes']
    windows=[]
    for anchor in anchors:
        region=anchor['relative_crop'] if anchor['field_type'] in {'text','number','numeric'} else None
        if region is None:
            option=next((o for o in anchor.get('options',[]) if o.get('handwriting_presence')),None)
            if option: region=option['relative_crop']
        if region is not None: windows.append((anchor,region))
    inverse_fields={value:key for key,value in FIELD_MAP.items()}
    rows=[]; counts=collections.Counter()
    for split,folder in [('train',args.train_pages),('val',args.val_pages)]:
        records=[json.loads(x) for x in (folder/'annotations.jsonl').read_text().splitlines()]
        for record_index,record in enumerate(records):
            image=cv2.imread(str(folder/'handwriting/images'/record['split']/(record['name']+'.jpg')))
            if image is None: raise FileNotFoundError(record['name'])
            for anchor,relative in windows:
                field=anchor['field_id']; legacy=inverse_fields.get(field,field)
                # A partly visible rendered word is not a blank negative.
                if legacy in record['fields'] and not any(h['field']==legacy for h in record['handwriting']): continue
                x1,y1,x2,y2=anchor['canonical_anchor']
                box=Detection((x1+x2)*1654/2,(y1+y2)*2339/2,(x2-x1)*1654,(y2-y1)*2339,0.,1.,anchor['class_id'])
                a,b,c,d=relative; margin=(c-a)*.05
                crop,corners=rectify(image,box,[a-margin,b-1,c+margin,d+1])
                height,width=crop.shape[:2]
                matrix=cv2.getPerspectiveTransform(corners,np.float32([[0,0],[width,0],[width,height],[0,height]]))
                polygons=[]; ambiguous=False
                for label in record['handwriting']:
                    points=cv2.perspectiveTransform(np.float32(label['polygon'])[None],matrix)[0]
                    intersection,_=cv2.intersectConvexConvex(cv2.convexHull(points),np.float32([[0,0],[width,0],[width,height],[0,height]]))
                    coverage=intersection/max(1.,cv2.contourArea(points))
                    if .02<coverage<.98: ambiguous=True
                    if coverage>=.98:
                        normalized=cv2.boxPoints(cv2.minAreaRect(points))/np.float32([width,height])
                        if np.any(normalized<0) or np.any(normalized>1):ambiguous=True
                        polygons.append(points)
                if ambiguous:
                    counts[split+'_ambiguous_supervision_windows_excluded']+=1
                    continue
                for variant in ['plain','camera_grid']:
                    seed=20261130+record_index*101+anchor['class_id']*7+(0 if split=='train' else 400000)
                    view=camera_grid(crop,np.random.default_rng(seed)) if variant=='camera_grid' else crop
                    identity=record['name']+'__'+field+'__'+variant
                    path=args.output/'images'/split/(identity+'.jpg'); path.parent.mkdir(parents=True,exist_ok=True)
                    cv2.imwrite(str(path),view,[cv2.IMWRITE_JPEG_QUALITY,92])
                    lines=[]
                    for polygon in polygons:
                        points=cv2.boxPoints(cv2.minAreaRect(polygon))/np.float32([width,height])
                        lines.append('0 '+' '.join(f'{value:.8f}' for value in points.ravel()))
                    label_path=args.output/'labels'/split/(identity+'.txt'); label_path.parent.mkdir(parents=True,exist_ok=True)
                    label_path.write_text('\n'.join(lines)+('\n' if lines else ''))
                    rows.append({'path':str(path),'split':split,'source_page':record['name'],'field':field,'variant':variant,'objects':len(lines)})
                    counts[split+'_positive' if lines else split+'_negative']+=1
            if (record_index+1)%50==0: print(split,record_index+1,'/',len(records),'pages',flush=True)
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
    config={'path':str(args.output),'train':'images/train','val':'images/val','names':{0:'handwriting'}}
    (args.output/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
    report={'kind':'Local field-window detector curriculum, with pixel-grid camera augmentation',
            'placement_uses_handwriting_ground_truth':False,'labels_transformed_through_actual_window_geometry':True,
            'counts':dict(counts),'form':'Latin Form 1','real_phone_photo_used_for_training':False}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
