#!/usr/bin/env python3
"""Paired OCR ablation of vertical whitespace on saved production inputs."""
import gc
import argparse
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
import yaml
from benchmark_mobile_ocr import PaddleDynamicRecognizer,distance
from robust_crop_processing import straighten_crop

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--limit',type=int,default=1000);parser.add_argument('--protect-center',type=float,default=.6);parser.add_argument('--extended-models',action='store_true');args=parser.parse_args()
    cv2.setNumThreads(2)
    models=[('balanced',WORK/'latin_balanced64_checkpoint/initial.pdparams',WORK/'latin_balanced64_checkpoint/input_config.yml',WORK/'latin_balanced64_checkpoint/ppocrv6_dict.txt'),
            ('corrected_trial',WORK/'latin_corrected_camera_trial/pilot/best_accuracy.pdparams',WORK/'latin_corrected_camera_trial/pilot/pilot_config.yml',WORK/'latin_corrected_camera_trial/pilot/inference/ppocrv6_dict.txt')]
    if args.extended_models:
        base=WORK/'latin_balanced64_checkpoint'
        for height,width in [(64,960),(96,960)]:
            config=yaml.safe_load((base/'input_config.yml').read_text())
            config['Global']['d2s_train_image_shape']=[3,height,width]
            path=base/f'profile_{height}_{width}.yml';path.write_text(yaml.safe_dump(config,sort_keys=False))
            models.append((f'balanced_{height}_{width}',base/'initial.pdparams',path,base/'ppocrv6_dict.txt'))
        base=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery/latin-font64-checkpoint')
        models.append(('font_stretch64',base/'initial.pdparams',base/'input_config.yml',base/'ppocrv6_dict.txt'))
    for name,checkpoint,config,dictionary in models:
        recognizer=PaddleDynamicRecognizer(checkpoint,config,dictionary)
        predictions=[];scores={};clipped=[]
        for cohort in ['grid','real','target']:
            rows=[json.loads(x) for x in (WORK/('adapted_'+cohort+'_upstream/evaluation_manifest.jsonl')).read_text().splitlines()]
            rows=sorted(rows,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
            for index,row in enumerate(rows):
                image=cv2.imread(row['path']);height=image.shape[0]
                for padding in [.75,.35,.25]:
                    fraction=(.75-padding)/2.5
                    top=round(height*fraction);bottom=height-top
                    view=image[top:bottom]
                    prepared,matrix=straighten_crop(view,protect_center=args.protect_center,return_transform=True)
                    shift=np.float64([[1,0,0],[0,1,-top],[0,0,1]])
                    polygon=cv2.perspectiveTransform(np.float32(row['glyph_polygon_in_crop'])[None],matrix@shift)[0]
                    h,w=prepared.shape[:2];area,_=cv2.intersectConvexConvex(cv2.convexHull(polygon),np.float32([[0,0],[w,0],[w,h],[0,h]]))
                    coverage=float(area/max(1.,cv2.contourArea(polygon)))
                    if coverage<.98 and row['glyph_coverage']>=.98:clipped.append(dict(path=row['path'],padding=padding,coverage=coverage))
                    predicted=recognizer.recognize(prepared)
                    predictions.append(dict(path=row['path'],expected=row['text'],predicted=predicted,
                        cohort=cohort,padding=padding,exact=predicted==row['text'],
                        distance=distance(row['text'],predicted),glyph_coverage=coverage))
                if (index+1)%100==0:print(name,cohort,index+1,'/',len(rows),flush=True)
            for padding in [.75,.35,.25]:
                group=[r for r in predictions if r['cohort']==cohort and r['padding']==padding]
                scores[cohort+'/'+str(padding)]=dict(samples=len(group),exact=sum(r['exact'] for r in group)/len(group),
                    cer=sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group))
        result=dict(kind='Saved production-crop padding ablation; new policy needs raw replay before acceptance',
            checkpoint=str(checkpoint),scores=scores,new_glyph_clipping=clipped,predictions=predictions)
        suffix='' if args.protect_center==.6 and args.limit==1000 else f'_protect{args.protect_center}_limit{args.limit}'
        (WORK/('vertical_padding_'+name+suffix+'.json')).write_text(json.dumps(result,indent=2))
        print(json.dumps({'model':name,'scores':scores,'new_glyph_clipping':len(clipped)},indent=2),flush=True)
        del recognizer;gc.collect()
        import paddle
        paddle.device.cuda.empty_cache()
