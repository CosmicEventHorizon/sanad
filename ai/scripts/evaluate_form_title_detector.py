#!/usr/bin/env python3
"""Title detection TP/FP at the exact deployment thresholds and max-two NMS."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path

import cv2
import numpy as np

from camera_audit_trace import android_load
from dayone_ocr import session
from diagnose_android_pipeline import run_detector

ROOT=Path(__file__).resolve().parents[2]


def polygon(box,padding=0.):
    width=box.width+2*max(4.,box.height*padding) if padding else box.width
    height=box.height+2*max(3.,box.height*padding) if padding else box.height
    return cv2.boxPoints(((box.center_x,box.center_y),(width,height),math.degrees(box.angle))).astype(np.float32)


def overlap(first,second):
    area,_=cv2.intersectConvexConvex(first,second)
    return area/max(1.,cv2.contourArea(first)+cv2.contourArea(second)-area)


def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True)
    p.add_argument('--model',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--splits',nargs='+',default=['val','test'],choices=['val','test'])
    a=p.parse_args();assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    provenance=json.loads((a.data/'provenance.json').read_text())
    assert not provenance['drive_testdata_used'] and provenance['source_groups_disjoint']
    cv2.setNumThreads(1);model=session(a.model)
    rows=[json.loads(line) for line in (a.data/'manifest.jsonl').read_text().splitlines()]
    counts=defaultdict(lambda:dict(expected=0,tp=0,fp=0,negative_pages=0,negative_false_detections=0))
    details=[]
    for index,row in enumerate((r for r in rows if r['split'] in a.splits),1):
        image=android_load(a.data/row['image'],2048);h,w=image.shape[:2]
        truth=[np.float32(points)*[w,h] for points in row['title_boxes']]
        predictions,_,_=run_detector(image,model,dict(input=dict(width=1024),confidence_threshold=.25,
                                                     iou_threshold=.45,maximum_detections=2),1)
        results={}
        for threshold in (.25,.35):
            found=[box for box in predictions if box.confidence>=threshold]
            unused=list(truth);hits=0;coverage=[]
            for box in found:
                poly=polygon(box)
                overlaps=[overlap(poly,t.astype(np.float32)) for t in unused]
                if overlaps and max(overlaps)>=.5:
                    target=unused.pop(int(np.argmax(overlaps)));hits+=1
                    area,_=cv2.intersectConvexConvex(polygon(box,.15),target.astype(np.float32))
                    coverage.append(float(area/max(1.,cv2.contourArea(target.astype(np.float32)))))
            value=dict(expected=len(truth),tp=hits,fp=len(found)-hits,
                       negative_pages=int(not truth),negative_false_detections=len(found) if not truth else 0)
            results[str(threshold)]=dict(value,padded_box_coverage=coverage)
            for group in ('all',row['form'],row['variant']):
                bucket=counts[(row['split'],str(threshold),group)]
                for key,number in value.items():bucket[key]+=number
        details.append(dict(image=row['image'],form=row['form'],split=row['split'],variant=row['variant'],results=results))
        if index%80==0:print('FIXED_THRESHOLD_EVALUATED',index,flush=True)
    metrics={}
    for (split,threshold,group),value in counts.items():
        metrics.setdefault(split,{}).setdefault(threshold,{})[group]=dict(value,
            precision=value['tp']/max(1,value['tp']+value['fp']),recall=value['tp']/max(1,value['expected']))
    gate=all(metrics[s]['0.25']['all']['precision']>=.95 and metrics[s]['0.25']['all']['recall']>=.95 for s in a.splits)
    report=dict(scope='Generated held-out documents; exact .25/.35 confidence thresholds, max2 detections, rotated IoU>=.5, Android-equivalent sampled pixels',
                drive_testdata_used=False,model=str(a.model),model_sha256=hashlib.sha256(a.model.read_bytes()).hexdigest(),
                metrics=metrics,quality_gate_passed=gate,details=details)
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2))
    print(json.dumps(dict(quality_gate_passed=gate,metrics={s:{t:v['all'] for t,v in values.items()} for s,values in metrics.items()}),indent=2))
    return 0 if gate else 2


if __name__=='__main__':raise SystemExit(main())
