#!/usr/bin/env python3
"""Score anchors on raw rotated pages, with no oracle rectification at inference."""
from __future__ import annotations
import argparse
import json
import time
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

from benchmark_document_orientation import DocumentOrientation,SOURCE
from document_standardization import register_from_template,standardize_initial
from diagnose_android_pipeline import run_detector

ROOT=Path(__file__).resolve().parents[2]


def standardize_candidate(image,template,orientation):
    quarter,confidence=orientation.predict(image)
    oriented=np.ascontiguousarray(np.rot90(image,quarter))
    # Template matching handles zoom without inventing visible page borders.
    result=register_from_template(oriented,template)
    if result is not None:
        return result[0],result[1],quarter,confidence
    result=standardize_initial(oriented)
    return result[0],result[1],quarter,confidence


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--limit',type=int,default=24)
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/raw_detection.json')
    parser.add_argument('--pipeline',choices=['baseline','candidate'],default='candidate')
    args=parser.parse_args()
    cv2.setNumThreads(2)
    assets=ROOT/'app/src/main/assets'
    spec=json.loads((assets/'forms/pregnancy_monitoring/spec.json').read_text())
    anchors=json.loads((assets/spec['anchors']).read_text())['classes']
    template=cv2.imread(str(assets/spec['registration_template']))
    ori=DocumentOrientation(ROOT/'ai/pretrained/document_orientation/orientation.onnx')
    options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
    model=ort.InferenceSession(str(assets/spec['pipeline']['anchor_detection']['model']),sess_options=options)
    records=[json.loads(x) for x in (SOURCE/'annotations.jsonl').read_text().splitlines()]
    records=[x for x in records if x['language'] in ['en','fr']][:args.limit]
    rows=[]
    for i,record in enumerate(records):
        image=cv2.imread(str(SOURCE/'images'/record['image_filename']))
        for quarter in range(4):
            raw=np.ascontiguousarray(np.rot90(image,quarter))
            started=time.perf_counter()
            if args.pipeline=='candidate':
                page,mode,pred,confidence=standardize_candidate(raw,template,ori)
            else:
                page,mode=standardize_initial(raw); pred=-1; confidence=0.
                if mode=='deskew_only':
                    result=register_from_template(raw,template)
                    if result is not None:
                        page,mode,_=result
            boxes,_,_=run_detector(page,model,spec['pipeline']['anchor_detection'],len(anchors))
            by_class={}
            for box in boxes:
                if box.class_id not in by_class or box.confidence>by_class[box.class_id].confidence:
                    by_class[box.class_id]=box
            hits=[]
            for anchor in anchors:
                box=by_class.get(anchor['class_id'])
                x1,y1,x2,y2=anchor['canonical_anchor']
                tx,ty=(x1+x2)/2*1654,(y1+y2)/2*2339
                # Tight center tolerance catches wrong quarter-turns and label misassignment.
                correct=box is not None and np.hypot(box.center_x-tx,box.center_y-ty)<35
                hits.append(bool(correct))
            rows.append({'image':record['image_filename'],'profile':record['profile'],'quarter_ccw':quarter,
                         'mode':mode,'orientation_prediction':pred,'orientation_confidence':confidence,
                         'correct_anchors':sum(hits),'expected_anchors':len(anchors),'seconds':time.perf_counter()-started})
        print(f'{i+1}/{len(records)} raw pages',flush=True)
    report={'pipeline':args.pipeline,'pages':len(rows),'anchor_recall':sum(x['correct_anchors'] for x in rows)/sum(x['expected_anchors'] for x in rows),
            'all_anchors_page_accuracy':sum(x['correct_anchors']==x['expected_anchors'] for x in rows)/len(rows),
            'p95_seconds_desktop':float(np.percentile([x['seconds'] for x in rows],95)),
            'evaluation_kind':'raw synthetic Form 1 pages at 0/90/180/270; no oracle homography used at inference',
            'rows':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2),flush=True)


if __name__=='__main__':
    main()
