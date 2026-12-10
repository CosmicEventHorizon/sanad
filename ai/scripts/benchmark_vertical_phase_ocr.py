#!/usr/bin/env python3
"""Measure fixed vertical input phases without lexical or field corrections."""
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
    p.add_argument('--dictionary',type=Path,required=True)
    p.add_argument('--reference-model',type=Path)
    p.add_argument('--reference-config',type=Path)
    p.add_argument('--reference-dictionary',type=Path)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--limit',type=int,default=128)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();cv2.setNumThreads(1)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    candidate=PaddleDynamicRecognizer(args.model,args.config,args.dictionary)
    reference=PaddleDynamicRecognizer(args.reference_model,args.reference_config,args.reference_dictionary) if args.reference_model else None
    reference_indices=[{c:i for i,c in enumerate(reference.characters)}[c] for c in candidate.characters] if reference else None
    results=[];equivalence=[]
    for index,row in enumerate(rows):
        original=cv2.imread(row['path'])
        for condition in ['clean','camera','hard']:
            image=original if condition=='clean' else augment_crop(original,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
            image=preprocess_crop(image,'detector_deskew')
            tensor=candidate.prepare(image);height=tensor.shape[2]
            padded=np.pad(tensor,((0,0),(0,0),(1,1),(0,0)),mode='edge')
            batch=np.concatenate([padded[:,:,1+shift:1+shift+height,:] for shift in [-1,0,1]])
            with candidate.paddle.no_grad():probs=candidate.model(candidate.paddle.to_tensor(batch)).numpy()
            individual=[candidate.decode(value) for value in probs]
            counts=collections.Counter(individual)
            majority=max(individual,key=lambda text:(counts[text],text==individual[1]))
            texts={'baseline':individual[1],'probability_mean':candidate.decode(probs.mean(axis=0)),
                'majority':majority}
            if reference:
                with reference.paddle.no_grad():old_probs=reference.model(reference.paddle.to_tensor(batch)).numpy()
                retained=old_probs[:,:,reference_indices]
                retained/=np.maximum(retained.sum(axis=2,keepdims=True),1e-20)
                error=float(np.max(np.abs(retained-probs)))
                if error>.002:raise AssertionError('Latin probability remapping error: '+str(error))
                before=reference.decode(old_probs[1])
                all_retained=set(before)<=set(candidate.characters)
                equivalence.append({'path':row['path'],'condition':condition,'reference':before,
                    'latin':individual[1],'all_reference_characters_retained':all_retained,'equal':before==individual[1],
                    'maximum_probability_difference_after_remapping':error})
            for method,text in texts.items():results.append({'path':row['path'],'condition':condition,
                'method':method,'expected':row['text'],'predicted':text,'individual':individual,
                'exact':text==row['text'],'distance':distance(row['text'],text)})
        if (index+1)%20==0:print(index+1,'/',len(rows),'crops',flush=True)
    grouped=collections.defaultdict(list)
    for row in results:grouped[row['condition']+'/'+row['method']].append(row)
    scores={key:{'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
        'cer':sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group)} for key,group in grouped.items()}
    report={'kind':'Fixed input-phase crop benchmark; not full-pipeline acceptance','scores':scores,
        'vocabulary_equivalence':equivalence,'predictions':results}
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(scores,indent=2),flush=True)


if __name__=='__main__':main()
