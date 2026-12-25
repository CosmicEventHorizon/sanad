#!/usr/bin/env python3
"""Qualify reuse of Latin outputs from existing multilingual readers."""
import collections,hashlib,json,os,re,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop,recolor_handwriting
from form_configured_ocr import FormConfiguredOCR,arabic_logical_order,is_arabic_letter
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion';assets=ROOT/'app/src/main/assets';primary=FormConfiguredOCR(assets,'RecordDetails')
 readers={name:PaddleRecognizer(assets/'models'/name/'recognizer.onnx',assets/'models'/name/'ppocrv6_dict.txt',threads=2) for name in ['ppocrv5_arabic','ppocrv5_arabic_handwriting','ppocrv5_arabic_numeric']}
 groups=collections.defaultdict(list)
 for line in (run/'ocr_data/french_mixed/manifest.jsonl').read_text().splitlines():
  row=json.loads(line)
  if row['split']=='val':groups[row['kind']].append(row)
 rows=[r for g in groups.values() for r in sorted(g,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:64]]
 buckets=collections.defaultdict(lambda:dict(samples=0,correct=0,edits=0,characters=0));predictions=[];start=time.time()
 for i,row in enumerate(rows):
  original=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera','ink_camera']:
   image=original if condition=='raw' else augment_crop(recolor_handwriting(original,np.random.default_rng(seed+571)) if condition=='ink_camera' else original,np.random.default_rng(seed),.8)
   first=primary.ctc_read(image,'latin');candidates={name:reader.recognize_scored(image) for name,reader in readers.items()};outputs={'primary':first['text']}
   for name,(raw,confidence) in candidates.items():
    text=arabic_logical_order(raw)
    valid=any(c.isalpha() for c in text) and not any(is_arabic_letter(c) for c in text) and re.findall(r'\d+',text)==re.findall(r'\d+',first['text'])
    for cutoff in [.85,.9,.95]:
     for margin in [.1,.2]:
      outputs[name+'/'+str(cutoff)+'/'+str(margin)]=text if valid and confidence>=cutoff and confidence>=first['confidence']+margin else first['text']
   for name,text in outputs.items():
    for key in [name,name+'|'+row['kind'],name+'|'+condition]:
     b=buckets[key];b['samples']+=1;b['correct']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
   predictions.append(dict(path=row['path'],expected=row['text'],kind=row['kind'],condition=condition,primary=first['text'],primary_confidence=first['confidence'],candidates=candidates))
  if i%16==0:print(i,len(rows),flush=True)
 metrics={k:dict(**b,cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
 (run/'multilingual_text_validation.json').write_text(json.dumps(dict(metrics=metrics,predictions=predictions,drive_testdata_used=False,seconds=time.time()-start),indent=2,ensure_ascii=False));print({k:round(v['cer'],4) for k,v in metrics.items() if '|' not in k},flush=True)
if __name__=='__main__':main()
