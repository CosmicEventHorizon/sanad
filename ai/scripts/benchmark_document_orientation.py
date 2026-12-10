#!/usr/bin/env python3
"""Test a small pretrained orientation model on actual raw Form 1 images."""
from __future__ import annotations
import argparse
import json
import time
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/data/forms/01_pregnancy_postpartum_monitoring')


class DocumentOrientation:
    def __init__(self,path):
        options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(path),sess_options=options,providers=['CPUExecutionProvider'])

    def predict(self,image):
        h,w=image.shape[:2]
        scale=256/min(h,w)
        resized=cv2.resize(image,(round(w*scale),round(h*scale)))
        h,w=resized.shape[:2]
        crop=resized[(h-224)//2:(h-224)//2+224,(w-224)//2:(w-224)//2+224]
        rgb=cv2.cvtColor(crop,cv2.COLOR_BGR2RGB).astype(np.float32)/255
        tensor=((rgb-np.float32([.485,.456,.406]))/np.float32([.229,.224,.225])).transpose(2,0,1)[None]
        output=self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0].reshape(-1)
        return int(output.argmax()),float(output.max())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--model',type=Path,default=ROOT/'ai/pretrained/document_orientation/orientation.onnx')
    parser.add_argument('--limit',type=int,default=32)
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/orientation.json')
    args=parser.parse_args()
    cv2.setNumThreads(2)
    model=DocumentOrientation(args.model)
    records=[json.loads(x) for x in (SOURCE/'annotations.jsonl').read_text().splitlines()]
    records=[x for x in records if x['language'] in ['en','fr']][:args.limit]
    rows=[]
    for record in records:
        image=cv2.imread(str(SOURCE/'images'/record['image_filename']))
        scale=min(1.,1600/max(image.shape[:2])); image=cv2.resize(image,None,fx=scale,fy=scale)
        for quarter in range(4):
            rotated=np.ascontiguousarray(np.rot90(image,quarter))
            start=time.perf_counter(); predicted,confidence=model.predict(rotated)
            rows.append({'image':record['image_filename'],'profile':record['profile'],'quarter_ccw':quarter,
                         'predicted':predicted,'confidence':confidence,'seconds':time.perf_counter()-start})
    # Official labels describe the input's clockwise orientation. Applying the
    # predicted number of counter-clockwise quarter turns corrects the page.
    correct=sum(row['predicted']==(-row['quarter_ccw'])%4 for row in rows)
    report={'samples':len(rows),'exact_orientation':correct/len(rows),
            'correction':'np.rot90(image, predicted_class)',
            'mean_seconds':float(np.mean([r['seconds'] for r in rows])),
            'evaluation_kind':'synthetic page orientation; not a real camera acceptance set','rows':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2),flush=True)


if __name__=='__main__':
    main()
