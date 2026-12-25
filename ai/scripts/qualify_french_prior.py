#!/usr/bin/env python3
"""Compare open character priors on held-out source groups; no camera testdata."""
import argparse,collections,hashlib,json,os,re,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop,recolor_handwriting
from character_language_model import CharacterLanguageModel
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 parser=argparse.ArgumentParser();parser.add_argument('--split',choices=['val','test'],default='val');args=parser.parse_args()
 run=ROOT/'ai/runs/production-completion';training=run/'ocr_training';model=training/'french_pilot/inference'
 reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 priors={name:CharacterLanguageModel(json.loads(path.read_text())) for name,path in [('original',ROOT/'app/src/main/assets/models/ppocrv5_latin/character_prior.json'),('french',training/'french_character_prior.json')]}
 profiles={'original_0.2':('original',.2),'french_0.1':('french',.1),'french_0.2':('french',.2),'french_0.3':('french',.3)}
 if args.split=='test':profiles={k:v for k,v in profiles.items() if k in ['original_0.2','french_0.2']}
 scorers={name:priors[p].prefix_scorer(reader.characters,w) for name,(p,w) in profiles.items()}
 groups=collections.defaultdict(list)
 for line in (run/'ocr_data/french_mixed/manifest.jsonl').read_text().splitlines():
  row=json.loads(line)
  if row['split']==args.split:groups[row['kind']].append(row)
 rows=[row for g in groups.values() for row in sorted(g,key=lambda x:hashlib.sha256(x['path'].encode()).hexdigest())[:64]]
 buckets=collections.defaultdict(lambda:dict(samples=0,correct=0,edits=0,characters=0));predictions=[];started=time.time()
 pattern=r'(?<![^\W_])\d+(?:[.,/-]\d+)*(?![^\W_])'
 for i,row in enumerate(rows):
  pixels=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera','ink_camera']:
   original=pixels if condition=='raw' else augment_crop(recolor_handwriting(pixels,np.random.default_rng(seed+571)) if condition=='ink_camera' else pixels,np.random.default_rng(seed),.8)
   probs=reader.probabilities(original);greedy=reader.decode(probs);numbers=re.findall(pattern,greedy);floor=float(np.log(np.maximum(probs.max(1),1e-30)).sum())-4.6
   accepts=lambda prefix:re.findall(pattern,''.join(reader.characters[t] for t in prefix).strip())==numbers
   candidates={}
   for name,scorer in scorers.items():
    ids,score=prefix_beam_decode(probs,8,8,scorer,accepts,floor)
    text=''.join(reader.characters[t] for t in ids).strip() or greedy;candidates[name]=text
    for key in [name,name+'/'+row['kind'],name+'/'+condition]:
     b=buckets[key];b['samples']+=1;b['correct']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   predictions.append(dict(path=row['path'],expected=row['text'],condition=condition,kind=row['kind'],greedy=greedy,candidates=candidates))
  if i%16==0:print(i,len(rows),flush=True)
 metrics={k:dict(**b,cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
 (run/('french_prior_'+args.split+'_validation.json')).write_text(json.dumps(dict(metrics=metrics,predictions=predictions,drive_testdata_used=False,seconds=time.time()-started),indent=2,ensure_ascii=False));print(json.dumps(metrics),flush=True)
if __name__=='__main__':main()
