"""Measure complementary OCR readers without expected-value substitutions."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleDynamicRecognizer,augmentation_seed,distance
from benchmark_ocr_views import select_views
from robust_crop_processing import augment_crop,preprocess_crop


def main():
    p=argparse.ArgumentParser()
    for name in ['primary','secondary','synthetic-manifest','real-manifest','output']: p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--limit',type=int,default=256)
    p.add_argument('--conditions',nargs='+',default=['clean','camera','hard'])
    args=p.parse_args(); cv2.setNumThreads(1)
    dictionary=Path('.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt')
    models=[PaddleDynamicRecognizer(folder/'best_accuracy.pdparams',folder/'pilot_config.yml',dictionary) for folder in [args.primary,args.secondary]]
    predictions=[]; groups=collections.defaultdict(list); oracle=collections.defaultdict(list)
    for scope,manifest in [('synthetic',args.synthetic_manifest),('real',args.real_manifest)]:
        rows=[json.loads(x) for x in manifest.read_text().splitlines()]
        rows=sorted([r for r in rows if r['split']=='val' and r.get('variant','clean')=='clean'],
            key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
        for index,row in enumerate(rows):
            source=cv2.imread(row['path'])
            if source is None: raise FileNotFoundError(row['path'])
            for condition in args.conditions:
                image=source if condition=='clean' else augment_crop(source,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
                if scope=='synthetic' or condition!='clean': image=preprocess_crop(image,'protected_deskew')
                views=[]
                for model in models:
                    text,confidence,character_confidences=model.recognize_detailed(image)
                    views.append({'text':text,'confidence':confidence,'character_confidences':character_confidences})
                selected=select_views(views)
                choices={'primary':views[0]['text'],'secondary':views[1]['text'],
                    'maximum_confidence':selected['confidence']['text'],'character_vote':selected['character_vote']['text'],
                    'conservative_fallback':views[1]['text'] if views[0]['confidence']<.9 and views[1]['confidence']>views[0]['confidence']+.05 else views[0]['text']}
                oracle[scope+'/'+condition].append(any(v['text']==row['text'] for v in views))
                for selection,text in choices.items():
                    key=scope+'/'+condition+'/'+selection
                    item={'path':row['path'],'scope':scope,'condition':condition,'selection':selection,
                        'expected':row['text'],'predicted':text,'exact':row['text']==text,'distance':distance(row['text'],text)}
                    predictions.append(item); groups[key].append(item)
            if (index+1)%20==0: print(scope,index+1,'/',len(rows),flush=True)
    scores={key:{'samples':len(items),'exact':sum(r['exact'] for r in items)/len(items),
        'cer':sum(r['distance'] for r in items)/sum(len(r['expected']) for r in items)} for key,items in groups.items()}
    report={'scores':scores,'selection_uses_ground_truth':False,'models':[str(args.primary),str(args.secondary)],
        'oracle_either_reader_diagnostic_only':{key:sum(values)/len(values) for key,values in oracle.items()},
        'oracle_is_not_deployable':True,'production_accepted':False,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
