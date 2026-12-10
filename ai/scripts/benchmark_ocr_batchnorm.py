#!/usr/bin/env python3
"""Isolate fine-tuning batch-normalization drift without updating any weights."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleDynamicRecognizer,augmentation_seed,distance
from robust_crop_processing import augment_crop,preprocess_crop


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--original',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--limit',type=int,default=128)
    args=p.parse_args(); cv2.setNumThreads(1)
    model=PaddleDynamicRecognizer(args.model,args.config,Path('.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt'))
    paddle=model.paddle; source=paddle.load(str(args.original)); state=model.model.state_dict()
    keys=[key for key in state if key.endswith(('._mean','._variance')) and key in source]
    saved={key:state[key].numpy().copy() for key in keys}
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    scores={}; predictions=[]
    for mode in ['fine_tuned','original_backbone_statistics','original_all_statistics']:
        for key in keys:
            restore=mode=='original_all_statistics' or (mode=='original_backbone_statistics' and key.startswith('backbone.'))
            state[key].set_value(source[key] if restore else saved[key])
        groups=collections.defaultdict(list)
        for index,row in enumerate(rows):
            image=cv2.imread(row['path'])
            if image is None: raise FileNotFoundError(row['path'])
            for condition in ['clean','camera','hard']:
                crop=image if condition=='clean' else augment_crop(image,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
                text=model.recognize(preprocess_crop(crop,'protected_deskew'))
                item={'mode':mode,'path':row['path'],'condition':condition,'expected':row['text'],'predicted':text,
                      'exact':text==row['text'],'distance':distance(row['text'],text)}
                groups[condition].append(item); predictions.append(item)
        for condition,group in groups.items():
            scores[mode+'/'+condition]={'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                                       'cer':sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group)}
        print(mode,{k:v for k,v in scores.items() if k.startswith(mode+'/')},flush=True)
    result={'model':str(args.model),'original':str(args.original),'batchnorm_buffers':len(keys),
            'trainable_weights_changed':False,'uses_validation_pixels_for_training':False,
            'scores':scores,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')


if __name__=='__main__': main()
