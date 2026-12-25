#!/usr/bin/env python3
"""Verify geometric component crops improve held-out synthetic pressure OCR."""
import collections,os,json,re,hashlib
from pathlib import Path
import cv2,numpy as np
from pressure_pair_crop import split_pressure_pair
from robust_crop_processing import augment_crop,recolor_handwriting,tight_crop
from benchmark_mobile_ocr import PaddleRecognizer,distance
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 run=ROOT/'ai/runs/production-completion';model=run/'ocr_training/numeric_long/inference';reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
 def read(image):
  image=cv2.resize(image,(round(image.shape[1]*1.5),image.shape[0]),interpolation=cv2.INTER_CUBIC);probs=reader.probabilities(image)
  ids,_=prefix_beam_decode(probs,8,8,minimum_ctc_log_probability=float(np.log(np.maximum(probs.max(1),1e-30)).sum())-4.6)
  return ''.join(reader.characters[t] for t in ids).strip()
 source_rows=[json.loads(l) for l in (run/'ocr_data/numeric/manifest.jsonl').read_text().splitlines()]
 real=[r for r in source_rows if r['split']=='val' and r['kind']=='real' and r['text'].isdigit() and 1<=len(r['text'])<=3]
 real=sorted(real,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())
 rng=np.random.default_rng(867732);counts=collections.defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));details=[]
 for i in range(768):
  font=int(rng.integers(0,8));size=float(rng.uniform(.75,1.6));thickness=int(rng.integers(1,3));a=str(rng.integers(80,220));b=str(rng.integers(35,140));text=a+'/'+b
  (w,h),base=cv2.getTextSize(text,font,size,thickness);image=np.full((h+base+18,w+18,3),230,np.uint8);color=(155,70,50) if i%3 else (30,30,30);cv2.putText(image,text,(9,h+8),font,size,color,thickness,cv2.LINE_AA)
  if i>=512:
   first=real[(i*7)%len(real)];second=real[(i*19+3)%len(real)];parts=[]
   for source in [first,second]:
    crop=recolor_handwriting(tight_crop(cv2.imread(source['path'])),np.random.default_rng(i+12019))
    crop=cv2.resize(crop,(max(8,round(crop.shape[1]*60/crop.shape[0])),60))
    parts.append(crop)
   image=np.full((80,parts[0].shape[1]+parts[1].shape[1]+38,3),240,np.uint8)
   image[10:70,8:8+parts[0].shape[1]]=parts[0]
   sx=18+parts[0].shape[1];cv2.line(image,(sx,61),(sx+9,20),(155,70,50),2,cv2.LINE_AA)
   image[10:70,sx+14:sx+14+parts[1].shape[1]]=parts[1]
   text=first['text']+'/'+second['text']
  for condition in ['raw','camera']:
   pixels=image if condition=='raw' else augment_crop(image,np.random.default_rng(i+5521),.8)
   original=read(pixels);pair=split_pressure_pair(pixels);candidate=original
   # Keep a readable explicit pair. Geometry is only a recovery path for a
   # missed delimiter, never a reason to replace a valid original read.
   if pair and not re.fullmatch(r'\d+\s*/\s*\d+',original):
    parts=[read(p) for p in pair]
    if all(re.fullmatch(r'\d{1,6}',p) for p in parts):candidate='/'.join(parts)
   for mode,actual in [('original',original),('split',candidate)]:
    for key in [mode,mode+'/'+condition,mode+('/real_composite' if i>=512 else '/font'),mode+('/split_detected' if pair else '/unsplit')]:
     c=counts[key];c['samples']+=1;c['exact']+=actual==text;c['edits']+=distance(text,actual);c['characters']+=len(text)
   details.append(dict(expected=text,condition=condition,original=original,candidate=candidate,split=pair is not None))
  if i%32==0:print(i,flush=True)
 metrics={k:dict(**v,cer=v['edits']/max(1,v['characters'])) for k,v in counts.items()}
 passed=metrics['split']['cer']<metrics['original']['cer'] and all(metrics['split/'+c]['cer']<=metrics['original/'+c]['cer'] for c in ['raw','camera'])
 (run/'pressure_pair_ocr_recovery.json').write_text(json.dumps(dict(metrics=metrics,passed=passed,drive_testdata_used=False,predictions=details),indent=2));print(metrics,passed,flush=True)
if __name__=='__main__':main()
