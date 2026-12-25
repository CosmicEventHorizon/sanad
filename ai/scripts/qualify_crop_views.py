#!/usr/bin/env python3
"""Independent camera validation of illumination views; no evaluation-photo inputs."""
import argparse,hashlib,json,time
from collections import defaultdict
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop,normalize_crop
from ocr_ink_view import ink_view
ROOT=Path(__file__).resolve().parents[2]

def main():
    p=argparse.ArgumentParser();p.add_argument('--reader',choices=['latin','numeric'],required=True);a=p.parse_args()
    out=ROOT/'ai/runs/production-completion/ocr_training'/f'{a.reader}_pilot'
    model=out/'inference';reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
    rows=json.loads((out/'evaluation.json').read_text());groups=defaultdict(list)
    for r in rows:groups[r['kind']].append(r)
    rows=[r for group in groups.values() for r in group[:64]]
    buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[]
    started=time.time()
    for i,row in enumerate(rows):
        image=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
        for condition in ['raw','camera']:
            pixels=image if condition=='raw' else augment_crop(image,np.random.default_rng(seed),.8)
            transformed,active=ink_view(pixels)
            for mode in ['raw','normalized','ink']:
                source=pixels if mode=='raw' else normalize_crop(pixels) if mode=='normalized' else transformed
                predicted,confidence=reader.recognize_scored(source)
                for key in [mode,mode+'/'+row['kind'],mode+'/'+condition]+([mode+'/blue_dominant'] if active else []):
                    b=buckets[key];b['samples']+=1;b['exact']+=predicted==row['text'];b['edits']+=distance(row['text'],predicted);b['characters']+=len(row['text'])
                predictions.append(dict(path=row['path'],expected=row['text'],predicted=predicted,confidence=confidence,kind=row['kind'],condition=condition,view=mode))
        if i%50==0:print('views',i,len(rows),flush=True)
    metrics={k:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
    (out/'crop_view_ink_predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
    report=dict(metrics=metrics,seconds=time.time()-started,drive_testdata_used=False)
    (out/'crop_views_ink.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)

if __name__=='__main__':main()
