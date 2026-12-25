#!/usr/bin/env python3
"""Qualify blank/stroke detection and word-versus-symbol abstention off Drive data."""
import sys,json,cv2,numpy as np,hashlib,os
from pathlib import Path
sys.path.insert(0,'ai/scripts')
from ink_presence import has_ink
from handwritten_marks import recognize_mark
from robust_crop_processing import augment_crop
assert os.environ.get('SANAD_ARCH_ONLY')=='1'
r=Path(__file__).resolve().parents[2]/'ai/runs/production-completion';rows=[json.loads(l) for l in (r/'ocr_data/latin/manifest.jsonl').read_text().splitlines()];rows=sorted([x for x in rows if x['split']=='val'],key=lambda x:hashlib.sha256(x['path'].encode()).hexdigest())[:1024]
false_marks=[];missed=[];positive=0;negative=0;false_positive=0;rng=np.random.default_rng(8001)
for i,row in enumerate(rows):
 image=cv2.imread(row['path'])
 for kind in ['raw','camera']:
  pixels=image if kind=='raw' else augment_crop(image,np.random.default_rng(i+771),.8)
  positive+=1
  mark=recognize_mark(pixels)
  if mark and row['text'].strip() not in ['X','x','+','-','V','v','✓']:false_marks.append(dict(path=row['path'],expected=row['text'],condition=kind,actual=mark[0]))
  if not has_ink(pixels):missed.append(dict(path=row['path'],expected=row['text'],condition=kind))
 if i%32==0:print('positives',i,flush=True)
for i in range(1024):
 h=int(rng.integers(25,100));w=int(rng.integers(90,400));base=np.float32(rng.choice([[245,238,251],[230,230,230],[250,250,250],[110,110,110],[145,145,145]]))
 a=np.clip(base+rng.normal(0,rng.uniform(2,10),(h,w,1)),0,255).astype(np.uint8)
 if i%3==0:
  cv2.rectangle(a,(0,0),(w-1,h-1),(240,240,240),max(1,round(h*.08)))
 if i%2:
  for x in range(3,w-3,6):cv2.line(a,(x,int(h*.88)),(x+1,int(h*.88)),(140,140,140),1)
 negative+=1;false_positive+=has_ink(a)
# Independent dark shaded-cell positives retain black and blue writing.
for i in range(512):
 h=64;w=240;level=int(rng.integers(100,155))
 a=np.clip(level+rng.normal(0,5,(h,w,1)),0,255).astype(np.uint8).repeat(3,axis=2)
 cv2.putText(a,'words 12',(8,45),cv2.FONT_HERSHEY_SIMPLEX,.85,(20,20,20) if i%2 else (150,70,50),2)
 positive+=1
 if not has_ink(a):missed.append(dict(condition='generated_dark_cell',seed=i))
report=dict(positive_samples=positive,false_blank=len(missed),negative_samples=negative,false_ink=false_positive,missed=missed,false_marks=false_marks,drive_testdata_used=False)
(r/'stroke_evidence_validation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)
