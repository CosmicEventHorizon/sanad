#!/usr/bin/env python3
"""Compare greedy with true CTC sequence scores on identical model outputs."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleDynamicRecognizer,augmentation_seed,distance
from robust_crop_processing import augment_crop,straighten_crop
from ctc_prefix_decode import prefix_beam_decode


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--split',default='val')
    p.add_argument('--limit',type=int,default=100000)
    p.add_argument('--conditions',nargs='+',default=['clean','camera','hard'])
    p.add_argument('--preprocessing',choices=['raw','deskew'],default='deskew')
    p.add_argument('--dictionary',type=Path,default=Path('.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt'))
    args=p.parse_args(); cv2.setNumThreads(1)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']==args.split],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    model=PaddleDynamicRecognizer(args.model,args.config,args.dictionary)
    predictions=[]; grouped=collections.defaultdict(list)
    for index,row in enumerate(rows):
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            crop=image if condition=='clean' else augment_crop(image,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
            if args.preprocessing=='deskew': crop=straighten_crop(crop)
            probabilities=model.probabilities(crop)
            greedy=model.decode(probabilities)
            tokens,score=prefix_beam_decode(probabilities)
            beam=''.join(model.characters[token] for token in tokens).strip()
            for decoder,value in [('greedy',greedy),('beam8',beam)]:
                item={'path':row['path'],'expected':row['text'],'predicted':value,'decoder':decoder,
                      'condition':condition,'exact':value==row['text'],'distance':distance(row['text'],value)}
                grouped[condition+'/'+decoder].append(item); predictions.append(item)
        if (index+1)%50==0: print(index+1,'/',len(rows),flush=True)
    scores={key:{'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                 'cer':sum(r['distance'] for r in group)/max(1,sum(len(r['expected']) for r in group))}
            for key,group in grouped.items()}
    report={'scores':scores,'model':str(args.model),'beam_width':8,'token_candidates':8,
            'decoders_share_identical_logits':True,'decoding_uses_ground_truth_or_vocabulary':False,
            'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
