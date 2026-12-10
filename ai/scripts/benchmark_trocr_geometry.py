#!/usr/bin/env python3
"""Test handwriting recognizer line geometry without vocabulary corrections."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import TrocrRecognizer,distance
from robust_crop_processing import normalize_crop,preprocess_crop


def pad_line(image,ratio,center=True):
    h,w=image.shape[:2]; width=max(w,int(np.ceil(h*ratio)))
    output=np.full((h,width,3),255,np.uint8)
    start=(width-w)//2 if center else 0
    output[:,start:start+w]=image
    return output


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--form-manifest',type=Path,required=True)
    p.add_argument('--real-manifest',type=Path,required=True)
    p.add_argument('--model',default='/tmp/sanad-trocr-base')
    p.add_argument('--limit',type=int,default=128)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(); cv2.setNumThreads(1)
    model=TrocrRecognizer(args.model); predictions=[]; grouped=collections.defaultdict(list)
    for scope,manifest in [('form1',args.form_manifest),('real_handwriting',args.real_manifest)]:
        rows=[json.loads(x) for x in manifest.read_text().splitlines()]
        rows=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
        for index,row in enumerate(rows):
            image=cv2.imread(row['path'])
            if image is None: raise FileNotFoundError(row['path'])
            safe=preprocess_crop(image,'protected_deskew') if scope=='form1' else image
            gray=cv2.cvtColor(cv2.cvtColor(normalize_crop(safe),cv2.COLOR_BGR2GRAY),cv2.COLOR_GRAY2BGR)
            views={'protected_raw':safe,'pad8_center':pad_line(safe,8),
                   'pad8_left':pad_line(safe,8,False),'gray_pad8':pad_line(gray,8),'gray_pad12':pad_line(gray,12)}
            for name,view in views.items():
                text=model.recognize(view)
                item={'path':row['path'],'expected':row['text'],'predicted':text,'scope':scope,'view':name,
                      'exact':text==row['text'],'distance':distance(row['text'],text)}
                grouped[scope+'/'+name].append(item); predictions.append(item)
            if (index+1)%16==0: print(scope,index+1,'/',len(rows),flush=True)
    scores={name:{'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                  'cer':sum(r['distance'] for r in group)/max(1,sum(len(r['expected']) for r in group))} for name,group in grouped.items()}
    result={'model':args.model,'kind':'Controlled recognizer input-geometry trial; not pipeline acceptance',
            'no_expected_text_or_vocabulary_at_inference':True,'scores':scores,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
