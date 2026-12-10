#!/usr/bin/env python3
"""Small paired test of a photometric-only OCR input change; no pixel cropping."""
import argparse
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import preprocess_crop

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'
BACKUP=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')


def ink_channel(image):
    pixels=image.reshape(-1,3).astype(np.float32)
    paper=np.percentile(pixels,75,axis=0)
    dark=np.percentile(pixels,.5,axis=0)
    noise=[]
    for c in range(3):
        values=pixels[:,c];bright=values[values>=np.median(values)]
        noise.append(max(8.,float(np.std(bright))))
    scores=(paper-dark)/np.float32(noise)
    channel=int(np.argmax(scores))
    return cv2.cvtColor(image[:,:,channel],cv2.COLOR_GRAY2BGR),channel


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--per-cohort',type=int,default=16);args=p.parse_args()
    cv2.setNumThreads(2)
    recognizer=PaddleRecognizer(BACKUP/'grid-balanced-ocr-trial/pilot/inference/recognizer.onnx',
        ROOT/'app/src/main/assets/models/ppocrv6/ppocrv6_dict.txt',threads=2)
    records=[];scores={}
    for cohort in ['grid','real']:
        rows=[json.loads(x) for x in (WORK/('adapted_'+cohort+'_upstream/evaluation_manifest.jsonl')).read_text().splitlines()]
        rows=sorted(rows,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.per_cohort]
        for row in rows:
            image=preprocess_crop(cv2.imread(row['path']),'detector_deskew')
            transformed,channel=ink_channel(image)
            for mode,view in [('color',image),('ink_channel',transformed)]:
                predicted=recognizer.recognize(view)
                records.append(dict(cohort=cohort,path=row['path'],expected=row['text'],predicted=predicted,
                    mode=mode,channel=channel if mode=='ink_channel' else None,
                    exact=predicted==row['text'],distance=distance(row['text'],predicted)))
    for cohort in ['grid','real']:
        for mode in ['color','ink_channel']:
            group=[r for r in records if r['cohort']==cohort and r['mode']==mode]
            scores[cohort+'/'+mode]=dict(samples=len(group),exact=sum(r['exact'] for r in group)/len(group),
                cer=sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group))
    result=dict(kind='Small paired photometric screen; not production acceptance',geometry_changed=False,
                scores=scores,predictions=records)
    (WORK/('ink_channel_screen'+str(args.per_cohort*2)+'.json')).write_text(json.dumps(result,indent=2))
    print(json.dumps(scores,indent=2),flush=True)
