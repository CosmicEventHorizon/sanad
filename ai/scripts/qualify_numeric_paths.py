#!/usr/bin/env python3
"""Evaluate greedy versus open CTC paths on held-out training-source groups."""
import hashlib,json,os,time
from collections import defaultdict
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion/ocr_training';model=run/'numeric_long/inference'
 output=run/'numeric_paths';output.mkdir(exist_ok=False)
 reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 groups=defaultdict(list)
 for row in json.loads((run/'numeric_long/evaluation.json').read_text()):groups[row['kind']].append(row)
 rows=[row for group in groups.values() for row in group[:96]]
 buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[];start=time.time()
 for i,row in enumerate(rows):
  pixels=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera']:
   image=pixels if condition=='raw' else augment_crop(pixels,np.random.default_rng(seed),.8)
   probabilities=reader.probabilities(image);greedy=reader.decode(probabilities)
   floor=float(np.log(np.maximum(probabilities.max(1),1e-30)).sum())-4.6
   ids,_=prefix_beam_decode(probabilities,8,8,minimum_ctc_log_probability=floor)
   beam=''.join(reader.characters[t] for t in ids).strip() or greedy
   for label,text in [('greedy',greedy),('beam',beam)]:
    for key in [label,label+'/'+row['kind'],label+'/'+condition]:
     b=buckets[key];b['samples']+=1;b['exact']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   predictions.append(dict(expected=row['text'],greedy=greedy,beam=beam,kind=row['kind'],condition=condition))
  if i%32==0:print(i,len(rows),flush=True)
 metrics={k:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
 (output/'predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
 (output/'report.json').write_text(json.dumps(dict(metrics=metrics,seconds=time.time()-start,drive_testdata_used=False),indent=2));print(json.dumps(metrics),flush=True)
if __name__=='__main__':main()
