"""Local quantized vision OCR baseline; no images leave localhost."""
import argparse
import base64
import collections
import hashlib
import json
from pathlib import Path
import time
import cv2
import numpy as np
import requests
from benchmark_mobile_ocr import augmentation_seed,distance
from robust_crop_processing import augment_crop,preprocess_crop


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',default='qwen3-vl:2b')
    p.add_argument('--manifest',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--limit',type=int,default=128); p.add_argument('--preprocessing',default='detector_deskew')
    p.add_argument('--conditions',nargs='+',default=['clean','camera'])
    args=p.parse_args(); cv2.setNumThreads(1)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']=='val' and r.get('variant','clean')=='clean'],
        key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    predictions=[]; groups=collections.defaultdict(list); client=requests.Session()
    for index,row in enumerate(rows):
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            view=image if condition=='clean' else augment_crop(image,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
            view=preprocess_crop(view,args.preprocessing)
            ok,encoded=cv2.imencode('.png',view)
            if not ok: raise RuntimeError('PNG encoding failed')
            body={'model':args.model,'prompt':'Transcribe the text in this cropped image exactly. Preserve spelling, capitalization, accents, digits and punctuation. Do not correct words or infer missing text. Output only the transcription.',
                'images':[base64.b64encode(encoded).decode()],'stream':False,'think':False,'keep_alive':'1m',
                'options':{'num_ctx':4096,'num_predict':64,'temperature':0,'seed':20261130}}
            started=time.perf_counter(); error=None
            try:
                response=client.post('http://127.0.0.1:11434/api/generate',json=body,timeout=60)
                response.raise_for_status(); result=response.json(); text=result['response'].strip()
            except (requests.RequestException,KeyError) as problem:
                text=''; error=repr(problem)
            item={'path':row['path'],'font':row.get('font'),'condition':condition,'expected':row['text'],
                'predicted':text,'exact':text==row['text'],'distance':distance(row['text'],text),'seconds':time.perf_counter()-started,'error':error}
            predictions.append(item); groups[condition].append(item)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.with_suffix('.progress.json').write_text(json.dumps({'completed':index+1,'total':len(rows),'predictions':predictions},ensure_ascii=False))
        if (index+1)%10==0: print(index+1,'/',len(rows),flush=True)
    scores={key:{'samples':len(items),'exact':sum(r['exact'] for r in items)/len(items),
        'cer':sum(r['distance'] for r in items)/sum(len(r['expected']) for r in items),
        'mean_seconds':float(np.mean([r['seconds'] for r in items])),'errors':sum(r['error'] is not None for r in items)} for key,items in groups.items()}
    report={'model':args.model,'runtime':'local desktop Ollama; not a phone timing','scores':scores,
        'source_images_leave_localhost':False,'production_accepted':False,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    client.post('http://127.0.0.1:11434/api/generate',json={'model':args.model,'keep_alive':0},timeout=30).raise_for_status()
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
