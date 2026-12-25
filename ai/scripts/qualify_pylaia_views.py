#!/usr/bin/env python3
"""Model-specific paper/ink normalization controls for the French optical reader."""
import collections,hashlib,json,os,time
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop
from ocr_ink_view import ink_view
ROOT=Path(__file__).resolve().parents[2]
def normalized_gray(image):
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY).astype(np.float32);lo,hi=np.percentile(gray,[1,90])
 gray=np.clip((gray-lo)*255/max(20,hi-lo),0,255).astype(np.uint8)
 return cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
def local_ink(image):
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);size=max(9,round(min(image.shape[:2])*.4))|1
 background=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,np.ones((size,size),np.uint8));contrast=np.maximum(0,background.astype(np.float32)-gray)
 gray=np.clip(255-contrast*255/max(35,float(np.percentile(contrast,99))),0,255).astype(np.uint8)
 return cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion';model=run/'pylaia_rimes_int8';reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 groups=collections.defaultdict(list)
 for line in (run/'ocr_data/french_mixed/manifest.jsonl').read_text().splitlines():
  row=json.loads(line)
  if row['split']=='val':groups[row['kind']].append(row)
 rows=[r for g in groups.values() for r in sorted(g,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:64]]
 counts=collections.defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[]
 for i,row in enumerate(rows):
  source=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
  for condition in ['raw','camera']:
   image=source if condition=='raw' else augment_crop(source,np.random.default_rng(seed),.8)
   ink,active=ink_view(image);views=dict(original=image,global_gray=normalized_gray(image),opponent=ink,opponent_gray=ink if active else normalized_gray(image),opponent_local=ink if active else local_ink(image))
   for name,pixels in views.items():
    text=reader.recognize(pixels)
    for key in [name,name+'/'+condition,name+'/'+row['kind']]:
     c=counts[key];c['samples']+=1;c['exact']+=text==row['text'];c['edits']+=distance(row['text'],text);c['characters']+=len(row['text'])
    predictions.append(dict(path=row['path'],expected=row['text'],actual=text,view=name,condition=condition,kind=row['kind']))
  if i%16==0:print(i,len(rows),flush=True)
 metrics={k:dict(**v,cer=v['edits']/max(1,v['characters'])) for k,v in counts.items()}
 (run/'pylaia_view_validation.json').write_text(json.dumps(dict(metrics=metrics,predictions=predictions,drive_testdata_used=False),indent=2,ensure_ascii=False));print({k:round(v['cer'],4) for k,v in metrics.items()},flush=True)
if __name__=='__main__':main()
