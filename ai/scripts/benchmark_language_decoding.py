"""Compare a training-text character prior against identical greedy logits."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleDynamicRecognizer,augmentation_seed,distance
from robust_crop_processing import augment_crop,preprocess_crop
from character_language_model import CharacterLanguageModel
from ctc_prefix_decode import prefix_beam_decode


def main():
    p=argparse.ArgumentParser()
    for name in ['model','config','manifest','language-model','output']: p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dictionary',type=Path,default=Path('.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt'))
    p.add_argument('--limit',type=int,default=128); p.add_argument('--preprocessing',default='protected_deskew')
    p.add_argument('--conditions',nargs='+',default=['clean','camera','hard'])
    p.add_argument('--weights',nargs='+',type=float,default=[0.,.1,.25,.5])
    args=p.parse_args(); cv2.setNumThreads(1)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']=='val' and r.get('variant','clean')=='clean'],
        key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    model=PaddleDynamicRecognizer(args.model,args.config,args.dictionary)
    lm=CharacterLanguageModel(json.loads(args.language_model.read_text()))
    predictions=[]; groups=collections.defaultdict(list)
    for index,row in enumerate(rows):
        source=cv2.imread(row['path'])
        if source is None: raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            view=source if condition=='clean' else augment_crop(source,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
            probabilities=model.probabilities(preprocess_crop(view,args.preprocessing))
            choices={'greedy':model.decode(probabilities)}
            for weight in args.weights:
                scorer=lm.prefix_scorer(model.characters,weight) if weight else None
                tokens,_=prefix_beam_decode(probabilities,beam_width=16,token_candidates=8,prefix_score=scorer)
                choices[f'character_prior_{weight}']=''.join(model.characters[t] for t in tokens).strip()
            for decoder,text in choices.items():
                item={'path':row['path'],'font':row.get('font'),'condition':condition,'decoder':decoder,
                    'expected':row['text'],'predicted':text,'exact':text==row['text'],'distance':distance(row['text'],text)}
                predictions.append(item); groups[condition+'/'+decoder].append(item)
        if (index+1)%10==0: print(index+1,'/',len(rows),flush=True)
    scores={key:{'samples':len(items),'exact':sum(r['exact'] for r in items)/len(items),
        'cer':sum(r['distance'] for r in items)/sum(len(r['expected']) for r in items)} for key,items in groups.items()}
    report={'scores':scores,'model':str(args.model),'language_model':str(args.language_model),
        'prior_uses_training_split_only':True,'closed_field_vocabulary':False,'identical_image_logits':True,
        'production_accepted':False,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
