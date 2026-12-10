#!/usr/bin/env python3
"""Measure margin sensitivity and label-free selection among OCR views."""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleDynamicRecognizer,distance,augmentation_seed
from robust_crop_processing import augment_crop,straighten_crop,tight_crop


def crop_views(image):
    straight=straighten_crop(image)
    views=[('raw',image),('deskew',straight),('tight',tight_crop(image)),('deskew_tight',tight_crop(straight))]
    for name,source in [('raw',image),('deskew',straight)]:
        h,w=source.shape[:2]
        for fraction in [.12,.22]:
            pad=round(h*fraction)
            if h-2*pad>=8 and w-2*pad>=12:
                views.append((f'{name}_inset{fraction}',source[pad:h-pad,pad:w-pad]))
    return views


def select_views(views):
    for candidate in views:
        candidate['mean_disagreement']=sum(distance(candidate['text'],other['text'])/max(1,len(candidate['text']),len(other['text'])) for other in views)/len(views)
    selected={
        'confidence':max(views,key=lambda r:r['confidence']),
        'medoid':min(views,key=lambda r:(r['mean_disagreement'],-r['confidence'])),
        'confidence_medoid':max(views,key=lambda r:r['confidence']-.25*r['mean_disagreement'])}
    selected['character_vote']={'text':character_vote(views,selected['medoid']['text'])}
    return selected


def alignment(anchor,text):
    n,m=len(anchor),len(text)
    table=np.zeros((n+1,m+1),np.int32); table[:,0]=np.arange(n+1); table[0,:]=np.arange(m+1)
    for i in range(1,n+1):
        for j in range(1,m+1):
            table[i,j]=min(table[i-1,j-1]+(anchor[i-1]!=text[j-1]),table[i-1,j]+1,table[i,j-1]+1)
    matched=[None]*n; gaps=[[] for _ in range(n+1)]; i,j=n,m
    while i or j:
        if i and j and table[i,j]==table[i-1,j-1]+(anchor[i-1]!=text[j-1]):
            matched[i-1]=j-1; i-=1; j-=1
        elif i and table[i,j]==table[i-1,j]+1: i-=1
        else: gaps[i].append(j-1); j-=1
    return matched,[list(reversed(gap)) for gap in gaps]


def character_vote(views,anchor):
    letters=[collections.defaultdict(float) for _ in anchor]
    insertions=[collections.defaultdict(float) for _ in range(len(anchor)+1)]
    def weight(probability):
        p=min(.9999,max(.0001,probability))
        return max(.02,math.log(p/(1-p)))
    for view in views:
        text=view['text']; probabilities=view.get('character_confidences',[view['confidence']]*len(text))
        matched,gaps=alignment(anchor,text)
        reliability=math.exp(-2*view['mean_disagreement'])
        for i,j in enumerate(matched):
            token='' if j is None else text[j]
            confidence=view['confidence'] if j is None else probabilities[j]
            letters[i][token]+=weight(confidence)*reliability
        for i,indices in enumerate(gaps):
            token=''.join(text[j] for j in indices)
            confidence=float(np.mean([probabilities[j] for j in indices])) if indices else view['confidence']
            insertions[i][token]+=weight(confidence)*reliability
    result=[]
    for i in range(len(anchor)+1):
        if insertions[i]: result.append(max(insertions[i],key=insertions[i].get))
        if i<len(anchor) and letters[i]: result.append(max(letters[i],key=letters[i].get))
    return ''.join(result).strip()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--split',default='val')
    parser.add_argument('--limit',type=int,default=100000)
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--dictionary',type=Path,default=Path('.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt'))
    parser.add_argument('--conditions',nargs='+',default=['clean','camera','hard'])
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    cv2.setNumThreads(1)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']==args.split],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    model=PaddleDynamicRecognizer(args.model,args.config,args.dictionary)
    predictions=[]; grouped=collections.defaultdict(list)
    for index,row in enumerate(rows):
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            seed=augmentation_seed(row,condition)
            source=image if condition=='clean' else augment_crop(image,np.random.default_rng(seed),1 if condition=='camera' else 1.6)
            views=[]
            for name,view in crop_views(source):
                text,confidence,character_confidences=model.recognize_detailed(view)
                views.append({'view':name,'text':text,'confidence':confidence,'character_confidences':character_confidences})
            choices=select_views(views)
            for name,choice in choices.items():
                grouped[condition+'/'+name].append((row['text'],choice['text']))
            predictions.append({'path':row['path'],'expected':row['text'],'condition':condition,
                                'views':views,'choices':{k:v['text'] for k,v in choices.items()},
                                'oracle_any_view_diagnostic_only':any(v['text']==row['text'] for v in views)})
        if (index+1)%25==0: print(f'{index+1}/{len(rows)}',flush=True)
    scores={key:{'samples':len(values),'exact':sum(a==b for a,b in values)/len(values),
                 'cer':sum(distance(a,b) for a,b in values)/sum(len(a) for a,b in values)} for key,values in grouped.items()}
    oracle={c:sum(r['oracle_any_view_diagnostic_only'] for r in predictions if r['condition']==c)/len(rows) for c in args.conditions}
    report={'model':str(args.model),'scores':scores,'oracle_any_view_diagnostic_only':oracle,
            'selection_uses_expected_text':False,'oracle_is_not_a_deployable_score':True,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2))


if __name__=='__main__': main()
