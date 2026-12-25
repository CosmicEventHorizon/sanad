#!/usr/bin/env python3
"""Independent frozen-reader test of horizontal numeric/date sampling."""
import os,sys,json,hashlib,collections,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion';model=run/'ocr_training/numeric_long/inference'
 reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 rows=[json.loads(l) for l in (run/'ocr_data/numeric/manifest.jsonl').read_text().splitlines()]
 groups=collections.defaultdict(list)
 for row in rows:
  if row['split']=='val':groups[row['kind']].append(row)
 rows=[row for group in groups.values() for row in sorted(group,key=lambda row:hashlib.sha256(row['path'].encode()).hexdigest())[:96]]
 buckets=collections.defaultdict(lambda:dict(samples=0,correct=0,edits=0,characters=0));predictions=[]
 for i,row in enumerate(rows):
  pixels=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera']:
   original=pixels if condition=='raw' else augment_crop(pixels,np.random.default_rng(seed),.8);candidates={}
   for factor in [1.,1.5,2.,2.5]:
    image=original if factor==1 else cv2.resize(original,(round(original.shape[1]*factor),original.shape[0]),interpolation=cv2.INTER_CUBIC)
    probabilities=reader.probabilities(image);greedy=reader.decode(probabilities);floor=float(np.log(np.maximum(probabilities.max(1),1e-30)).sum())-4.6
    ids,_=prefix_beam_decode(probabilities,8,8,minimum_ctc_log_probability=floor);text=''.join(reader.characters[t] for t in ids).strip() or greedy;candidates[str(factor)]=text
    for key in [str(factor),str(factor)+'/'+condition,str(factor)+'/'+row['kind'],str(factor)+'/'+('dates' if row['task']=='dates' else 'numbers')]:
     b=buckets[key];b['samples']+=1;b['correct']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   predictions.append(dict(expected=row['text'],condition=condition,candidates=candidates,kind=row['kind']))
  if i%32==0:print(i,len(rows),flush=True)
 metrics={k:dict(**v,cer=v['edits']/max(1,v['characters'])) for k,v in buckets.items()}
 (run/'numeric_sampling_validation.json').write_text(json.dumps(dict(metrics=metrics,predictions=predictions,drive_testdata_used=False),indent=2));print(json.dumps(metrics),flush=True)
if __name__=='__main__':main()
