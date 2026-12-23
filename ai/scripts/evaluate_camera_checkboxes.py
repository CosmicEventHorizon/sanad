#!/usr/bin/env python3
"""Independent checkbox validation against the existing linear classifier."""
import json
from collections import defaultdict
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort
from diagnose_android_pipeline import CheckboxLinearClassifier
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2'

def main():
    old=CheckboxLinearClassifier(RUN/'assets/models/checkbox_linear.json')
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    model=ort.InferenceSession(str(RUN/'checkbox/checkbox.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    rows=[json.loads(x) for x in (RUN/'data/checkbox/manifest.jsonl').read_text().splitlines() if json.loads(x)['split'] in ['val','test']]
    scores=defaultdict(lambda:dict(samples=0,correct=0,false_positives=0,false_negatives=0))
    for i,row in enumerate(rows):
        image=cv2.imread(row['path']);rng=np.random.default_rng(20261222+i)
        matrix=cv2.getRotationMatrix2D((24,24),float(rng.uniform(-6,6)),float(rng.uniform(.95,1.05)));matrix[:,2]+=rng.uniform(-2,2,2)
        camera=cv2.warpAffine(image,matrix,(48,48),borderMode=cv2.BORDER_REPLICATE)
        camera=np.clip(camera.astype(np.float32)*rng.uniform(.65,1.05)+rng.normal(0,3,camera.shape),0,255).astype(np.uint8)
        camera=cv2.GaussianBlur(camera,(3,3),.6)
        for condition,crop in [('clean',image),('camera',camera)]:
            tensor=(cv2.resize(crop,(32,32)).astype(np.float32).transpose(2,0,1)[None]/127.5-1)
            candidate=float(model.run(None,{model.get_inputs()[0].name:tensor})[0].flat[0])>=0
            for label,prediction in [('released',old.checked(crop)),('candidate',candidate)]:
                b=scores[f'{row["split"]}/{condition}/{label}'];b['samples']+=1;b['correct']+=prediction==row['checked'];b['false_positives']+=prediction and not row['checked'];b['false_negatives']+=not prediction and row['checked']
    for b in scores.values():b['accuracy']=b['correct']/b['samples']
    passed=all(scores[f'val/{condition}/candidate']['accuracy']>=max(.98,scores[f'val/{condition}/released']['accuracy']) for condition in ['clean','camera'])
    report=dict(passed=passed,scope='Local generated form documents with disjoint original splits; mild fixed camera degradation; no Drive testdata or real-camera quality claim',scores=dict(scores))
    (RUN/'checkbox/qualification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));return 0 if passed else 2

if __name__=='__main__':raise SystemExit(main())
