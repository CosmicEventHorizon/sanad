#!/usr/bin/env python3
"""Independent blank-rule cleanup comparison; no Drive evaluation photos."""
import collections,hashlib,json,os,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop
from ctc_prefix_decode import prefix_beam_decode
from ocr_border_rules import without_border_rules
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion';model=run/'ocr_training/numeric_long/inference'
 reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 groups=collections.defaultdict(list)
 for line in (run/'ocr_data/numeric/manifest.jsonl').read_text().splitlines():
  row=json.loads(line)
  if row['split']=='val':groups[row['kind']].append(row)
 rows=[r for g in groups.values() for r in sorted(g,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:96]]
 buckets=collections.defaultdict(lambda:dict(samples=0,correct=0,edits=0,characters=0));predictions=[];started=time.time()
 for i,row in enumerate(rows):
  pixels=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera','camera_with_rule']:
   image=pixels if condition=='raw' else augment_crop(pixels,np.random.default_rng(seed),.8)
   if condition=='camera_with_rule':
    image=image.copy();h,w=image.shape[:2];cv2.line(image,(0,round(h*.92)),(w-1,round(h*.88)),(70,70,70),max(1,round(h*.035)))
   candidates={}
   for name,crop in [('original',image),('clean',without_border_rules(image))]:
    crop=cv2.resize(crop,(round(crop.shape[1]*1.5),crop.shape[0]),interpolation=cv2.INTER_CUBIC)
    probs=reader.probabilities(crop);floor=float(np.log(np.maximum(probs.max(1),1e-30)).sum())-4.6
    ids,_=prefix_beam_decode(probs,8,8,minimum_ctc_log_probability=floor);text=''.join(reader.characters[t] for t in ids).strip();candidates[name]=text
    for key in [name,name+'/'+condition,name+'/'+row['kind']]:
     b=buckets[key];b['samples']+=1;b['correct']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   predictions.append(dict(expected=row['text'],condition=condition,kind=row['kind'],candidates=candidates))
  if i%16==0:print(i,len(rows),flush=True)
 metrics={k:dict(**v,cer=v['edits']/max(1,v['characters'])) for k,v in buckets.items()}
 (run/'border_rule_validation.json').write_text(json.dumps(dict(metrics=metrics,predictions=predictions,drive_testdata_used=False,seconds=time.time()-started),indent=2));print(json.dumps(metrics),flush=True)
if __name__=='__main__':main()
