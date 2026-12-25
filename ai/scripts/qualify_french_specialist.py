#!/usr/bin/env python3
"""Qualify a bounded second reader on uncertain Latin text, never field answers."""
import argparse,collections,hashlib,json,os,re,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop,recolor_handwriting
from pylaia_crop_processing import prepare_pylaia_crop
from character_language_model import CharacterLanguageModel
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 parser=argparse.ArgumentParser();parser.add_argument('--split',choices=['val','test'],default='val');parser.add_argument('--primary-model',type=Path);parser.add_argument('--specialist-model',type=Path);parser.add_argument('--specialist-preprocessing',choices=['pylaia','native'],default='pylaia');parser.add_argument('--fixed-policy',action='store_true');parser.add_argument('--suffix',default='');parser.add_argument('--quantity-policy',action='store_true');parser.add_argument('--offset',type=int,default=0);parser.add_argument('--limit',type=int,default=96);args=parser.parse_args()
 run=ROOT/'ai/runs/production-completion';paths={'primary':args.primary_model or run/'ocr_training/french_long/inference','specialist':args.specialist_model or run/'ocr_training/pylaia_word_pilot/analysis_inference'}
 readers={n:PaddleRecognizer(p/'recognizer.onnx',p/'ppocrv6_dict.txt',threads=2) for n,p in paths.items()};prior=CharacterLanguageModel(json.loads((ROOT/'app/src/main/assets/models/ppocrv5_latin/character_prior.json').read_text()));scorers={n:prior.prefix_scorer(r.characters,.2) for n,r in readers.items()};pattern=r'(?<![^\W_])\d+(?:[.,/-]\d+)*(?![^\W_])'
 def read(image,name):
  reader=readers[name];probs=reader.probabilities(prepare_pylaia_crop(image) if name=='specialist' and args.specialist_preprocessing=='pylaia' else image);ids=probs.argmax(1);positions=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])];raw=reader.decode(probs);confidence=float(np.mean(probs[positions,ids[positions]])) if positions else 0.;numbers=re.findall(pattern,raw);scorer=scorers[name]
  accepts=lambda prefix:re.findall(pattern,''.join(reader.characters[t] for t in prefix).strip())==numbers
  floor=float(np.log(np.maximum(probs.max(1),1e-30)).sum());tokens,score=prefix_beam_decode(probs,8,8,scorer,accepts,floor-4.6);text=''.join(reader.characters[t] for t in tokens).strip() or raw
  if text!=raw:confidence=min(.65,confidence,float(np.exp((score-scorer(tokens)-floor)/max(1,len(text)))))
  return text,confidence
 groups=collections.defaultdict(list)
 for line in (run/'ocr_data/french_clean_training/manifest.jsonl').read_text().splitlines():
  row=json.loads(line)
  if row['split']==args.split and row['kind']!='generated_numeric':groups[row['kind']].append(row)
 rows=[r for g in groups.values() for r in sorted(g,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[args.offset:args.offset+args.limit]]
 counts=collections.defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));details=[]
 for i,row in enumerate(rows):
  source=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera','ink_camera']:
   rng=np.random.default_rng(seed);image=source if condition=='raw' else augment_crop(recolor_handwriting(source,rng) if condition=='ink_camera' else source,rng,.8)
   base,bc=read(image,'primary');other,oc=read(image,'specialist');outputs={'primary':base}
   eligible=sum(c.isalpha() for c in other)>=2 and .6*max(1,len(base))<=len(other)<=1.6*max(1,len(base)) and re.findall(pattern if args.quantity_policy else r'\d+',base)==re.findall(pattern if args.quantity_policy else r'\d+',other)
   if args.quantity_policy:eligible=eligible and len(base)>=2 and any(c.isalpha() for c in base) and '\ufffd' not in other
   for minimum in ([.95] if args.split=='test' or args.fixed_policy else [.8,.9,.95,.98]):
    for limit in ([.85] if args.split=='test' or args.fixed_policy else [.7,.85]):
     name=f'{minimum}_{limit}';outputs[name]=other if eligible and bc<limit and oc>=minimum and oc>=bc+.1 else base
   for name,text in outputs.items():
    for key in [name,name+'/'+row['kind'],name+'/'+condition]:
     b=counts[key];b['samples']+=1;b['exact']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   details.append(dict(path=row['path'],expected=row['text'],primary=base,primary_confidence=bc,specialist=other,specialist_confidence=oc,eligible=eligible,kind=row['kind'],condition=condition))
  if i%16==0:print(i,len(rows),flush=True)
 metrics={k:dict(**b,cer=b['edits']/max(1,b['characters'])) for k,b in counts.items()}
 accepted=[]
 for minimum in ([.95] if args.split=='test' or args.fixed_policy else [.8,.9,.95,.98]):
  for limit in ([.85] if args.split=='test' or args.fixed_policy else [.7,.85]):
   name=f'{minimum}_{limit}'
   if metrics[name]['cer']<metrics['primary']['cer']-.001 and all(metrics[name+'/'+c]['cer']<=metrics['primary/'+c]['cer'] for c in ['organizer','real','french','camera','ink_camera']):accepted.append(name)
 report=dict(metrics=metrics,accepted=accepted,primary_model=str(paths['primary']),specialist_model=str(paths['specialist']),fixed_policy=args.fixed_policy or args.split=='test',drive_testdata_used=False,predictions=details)
 (run/('french_specialist_'+args.split+('_'+args.suffix if args.suffix else '')+'_validation.json')).write_text(json.dumps(report,indent=2,ensure_ascii=False));print({k:round(v['cer'],4) for k,v in metrics.items() if '/' not in k},accepted,flush=True)
if __name__=='__main__':main()
