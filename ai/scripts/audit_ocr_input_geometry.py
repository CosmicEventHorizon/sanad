#!/usr/bin/env python3
"""Audit glyph retention through crop rectification, straightening, and resize.

Ground truth is used only to measure saved inputs, never to choose a crop.
"""
import argparse
import collections
import html
import json
from pathlib import Path
import cv2
import numpy as np
from diagnose_android_pipeline import Detection,local_corners
from prepare_camera_pipeline_crops import FIELD_MAP
from robust_crop_processing import straighten_crop


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--pages',type=Path,required=True)
    p.add_argument('--crops',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--height',type=int,default=48)
    p.add_argument('--width',type=int,default=320)
    p.add_argument('--protect-center',type=float,default=0.)
    args=p.parse_args(); cv2.setNumThreads(1)
    args.output.mkdir(parents=True,exist_ok=True)
    records=[json.loads(x) for x in (args.pages/'annotations.jsonl').read_text().splitlines()]
    truth={(r['name'],FIELD_MAP.get(h['field'],h['field'])):(r,h) for r in records for h in r['handwriting']}
    audit=json.loads((args.crops/'detection_audit.json').read_text())
    padding=audit['padding']; rows=[]
    for item in audit['audit']:
        if not item['matched']: continue
        record,label=truth[(item['page'],item['field'])]
        raw_path=args.crops/item['file_name']; image=cv2.imread(str(raw_path))
        if image is None: raise FileNotFoundError(raw_path)
        detection=Detection(**item['handwriting_detection'])
        padded=Detection(**{**detection.__dict__,'width':detection.width+2*max(4.,detection.height*padding),
                            'height':detection.height+2*max(3.,detection.height*padding)})
        corners=local_corners(padded,[0.,0.,1.,1.])
        height,width=image.shape[:2]
        matrix=cv2.getPerspectiveTransform(corners,np.float32([[0,0],[width,0],[width,height],[0,height]]))
        prepared,processing=straighten_crop(image,return_transform=True,protect_center=args.protect_center)
        points=cv2.perspectiveTransform(np.float32(label['polygon'])[None],processing@matrix)[0]
        ph,pw=prepared.shape[:2]
        rectangle=np.float32([[0,0],[pw,0],[pw,ph],[0,ph]])
        area,_=cv2.intersectConvexConvex(cv2.convexHull(points),rectangle)
        coverage=float(area/max(1.,cv2.contourArea(points)))
        ink_height=min(np.linalg.norm(points[1]-points[0]),np.linalg.norm(points[2]-points[1]))
        ink_width=max(np.linalg.norm(points[1]-points[0]),np.linalg.norm(points[2]-points[1]))
        aspect_width=min(args.width,max(1,int(np.ceil(args.height*pw/ph))))
        rows.append({'page':item['page'],'field':item['field'],'font':record['font'],'text':label['text'],
                     'raw_crop_path':str(raw_path),'detection_coverage':item['coverage'],'after_preprocessing_coverage':coverage,
                     'input_glyph_height_pixels':float(ink_height*args.height/ph),
                     'mean_character_width_aspect_pixels':float(ink_width*aspect_width/pw/max(1,len(label['text']))),
                     'mean_character_width_stretch_pixels':float(ink_width*args.width/pw/max(1,len(label['text']))),
                     'prepared_shape':[ph,pw]})
    values=np.array([r['input_glyph_height_pixels'] for r in rows])
    clipped=[r for r in rows if r['after_preprocessing_coverage']<.98]
    fonts={}
    for font in sorted({r['font'] for r in rows}):
        group=[r for r in rows if r['font']==font]
        fonts[font]={'samples':len(group),'clipped':sum(r['after_preprocessing_coverage']<.98 for r in group),
                     'median_glyph_height_pixels':float(np.median([r['input_glyph_height_pixels'] for r in group])),
                     'median_character_width_pixels':float(np.median([r['mean_character_width_aspect_pixels'] for r in group]))}
    result={'expected_fields':audit['expected_fields'],'actual_crops':len(rows),'clipped_after_preprocessing':len(clipped),
            'glyph_height_pixels_p5_median_p95':np.percentile(values,[5,50,95]).tolist(),
            'glyph_height_below_12':int(sum(values<12)),'glyph_height_below_16':int(sum(values<16)),
            'diagnostic_not_runtime_rejection':True,'ground_truth_affects_cropping':False,
            'protect_center':args.protect_center,'fonts':fonts,'rows':rows}
    (args.output/'audit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    selected=sorted(rows,key=lambda r:(r['after_preprocessing_coverage']>=.98,r['input_glyph_height_pixels']))[:40]
    sections=[]
    for index,row in enumerate(selected):
        prepared=straighten_crop(cv2.imread(row['raw_crop_path']),protect_center=args.protect_center)
        h,w=prepared.shape[:2]; resized_width=min(args.width,max(1,int(np.ceil(args.height*w/h))))
        preview=np.full((args.height,args.width,3),128,np.uint8)
        preview[:,:resized_width]=cv2.resize(prepared,(resized_width,args.height),interpolation=cv2.INTER_LINEAR)
        path=args.output/f'{index:02d}_model_input.png'; cv2.imwrite(str(path),preview)
        sections.append(f'<p>{html.escape(row["font"]+" / "+row["field"]+" / "+row["text"])} · glyph height {row["input_glyph_height_pixels"]:.1f}px · retained {row["after_preprocessing_coverage"]:.1%}</p><img src="{path.name}">')
    (args.output/'index.html').write_text('<!doctype html><meta charset="utf-8"><h1>Actual resized OCR inputs</h1>'+''.join(sections))
    print(json.dumps({k:v for k,v in result.items() if k not in {'rows','fonts'}},indent=2),flush=True)


if __name__=='__main__': main()
