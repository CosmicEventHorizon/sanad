#!/usr/bin/env python3
"""Gold-transcript CTC alignment of official RIMES splits into French word crops.

The optical reader supplies timing, never replacement transcriptions. Every crop
uses the original gold text and official split. Drive material is never opened.
"""
import argparse,concurrent.futures,hashlib,json,math,multiprocessing,os,re,time,unicodedata
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[2]
READER=None;SYMS=None;OUT=None

def initialize(model,output):
 global READER,SYMS,OUT
 cv2.setNumThreads(1)
 from benchmark_mobile_ocr import PaddleRecognizer
 READER=PaddleRecognizer(Path(model)/'recognizer.onnx',Path(model)/'ppocrv6_dict.txt',threads=1)
 READER.max_width=4608;SYMS={c:i for i,c in enumerate(READER.characters)};SYMS[' ']=len(READER.characters)-1
 OUT=Path(output)

def align(probabilities,text):
 tokens=[SYMS.get(c,98) for c in text];labels=np.zeros(len(tokens)*2+1,np.int32);labels[1::2]=tokens
 if len(tokens)>len(probabilities):return None
 scores=np.full(len(labels),-np.inf);scores[0]=math.log(max(1e-30,float(probabilities[0,0])))
 if tokens:scores[1]=math.log(max(1e-30,float(probabilities[0,tokens[0]])))
 history=np.zeros((len(probabilities),len(labels)),np.uint8)
 skip=(labels!=0)&(labels!=np.roll(labels,2));skip[:2]=False
 logp=np.log(np.maximum(probabilities,1e-30))
 for t in range(1,len(probabilities)):
  one=np.concatenate([[-np.inf],scores[:-1]])
  two=np.concatenate([[-np.inf,-np.inf],scores[:-2]]);two[~skip]=-np.inf
  transitions=np.stack([scores,one,two]);choice=transitions.argmax(0);scores=transitions[choice,np.arange(len(labels))]+logp[t,labels];history[t]=choice
 state=len(labels)-1 if scores[-1]>=scores[-2] else len(labels)-2
 if not np.isfinite(scores[state]):return None
 path=np.zeros(len(probabilities),np.int32)
 for t in range(len(probabilities)-1,-1,-1):path[t]=state;state-=int(history[t,state]) if t else 0
 times=[];confidence=[]
 for i,token in enumerate(tokens):
  indices=np.flatnonzero(path==2*i+1)
  if not len(indices):return None
  times.append(float(indices.mean()));confidence.append(float(np.exp(logp[indices,token].mean())))
 return np.array(times),np.array(confidence)

def greedy_words(probabilities):
 words=[];characters=[];previous=0;before=None
 for t,token in enumerate(probabilities.argmax(1)):
  if token and token!=previous:
   symbol=READER.characters[token]
   if symbol==' ':
    if characters:words.append(dict(text=''.join(c for c,_ in characters),characters=characters,before=before,after=t));characters=[]
    before=t
   else:characters.append((symbol,t))
  previous=token
 if characters:words.append(dict(text=''.join(c for c,_ in characters),characters=characters,before=before,after=None))
 return words

def process(task):
 split,index,raw,text=task
 text=unicodedata.normalize('NFC',text).replace('’',"'").replace('‘',"'").replace('–','-').replace('—','-')
 text=' '.join(text.split())
 if not text:return [],dict(split=split,index=index,error='empty_line')
 image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
 if image is None:return [],dict(split=split,index=index,error='decode')
 probabilities=READER.probabilities(image);alignment=align(probabilities,text)
 if alignment is None:return [],dict(split=split,index=index,error='alignment')
 times,confidence=alignment;recognized=greedy_words(probabilities)
 tensor_width=READER.prepare(image).shape[-1]
 scale=image.shape[1]/min(tensor_width,math.ceil(128*image.shape[1]/image.shape[0]))
 units=(times+.5)*8*scale
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);mask=gray<min(220.,float(np.percentile(gray,85))-22.)
 column=mask.sum(0);rows=[];group='rimes_'+split+'_'+str(index).zfill(5)
 def boundary(x):
  x=int(np.clip(round(x),0,image.shape[1]-1));radius=max(4,round(image.shape[0]*.12));lo=max(0,x-radius);hi=min(image.shape[1],x+radius+1)
  candidates=np.flatnonzero(column[lo:hi]==column[lo:hi].min())+lo
  return int(candidates[np.argmin(np.abs(candidates-x))])
 spans=[(m.start(),m.end(),'word') for m in re.finditer(r'\S+',text)]
 spans += [(m.start(),m.end(),'number') for m in re.finditer(r'\d+(?:[.,/\-]\d+)*',text) if not (m.start()==0 and m.end()==len(text))]
 used=set()
 word_matches={}
 for m in re.finditer(r'\S+',text):
  candidates=[w for w in recognized if w['text'].casefold()==m[0].casefold()]
  if not candidates:continue
  center=float(times[m.start():m.end()].mean())
  word=min(candidates,key=lambda w:abs(np.mean([t for _,t in w['characters']])-center))
  if abs(np.mean([t for _,t in word['characters']])-center)>max(4.,float(times[m.end()-1]-times[m.start()])):continue
  word_matches[(m.start(),m.end())]=word
 for ordinal,(start,end,kind) in enumerate(spans):
  label=text[start:end]
  if len(label)>80 or '�' in label or any(c not in SYMS for c in label):continue
  parent=next(((a,b,w) for (a,b),w in word_matches.items() if a<=start and b>=end),None)
  if parent is None:continue
  parent_start,_,word=parent
  score=float(confidence[start:end].mean())
  if score<.55:continue
  if kind=='word':
   left=0 if word['before'] is None else boundary((word['before']+.5)*8*scale)
   right=image.shape[1] if word['after'] is None else boundary((word['after']+.5)*8*scale)
  else:
   left=0 if start==0 else boundary((units[start-1]+units[start])*.5)
   right=image.shape[1] if end==len(text) else boundary((units[end-1]+units[end])*.5)
  if right-left<4 or (left,right,label) in used:continue
  used.add((left,right,label));local=mask[:,left:right]
  ys=np.flatnonzero(local.sum(1)>=max(1,(right-left)*.003))
  if len(ys)<3:continue
  top,bottom=int(ys.min()),int(ys.max())+1;pad=max(3,round((bottom-top)*.15));top=max(0,top-pad);bottom=min(image.shape[0],bottom+pad)
  xpad=max(2,round((bottom-top)*.04));left=max(0,left-xpad);right=min(image.shape[1],right+xpad)
  crop=image[top:bottom,left:right]
  if crop.size<30:continue
  target=OUT/split/(group+'_'+str(ordinal).zfill(3)+'.png');target.parent.mkdir(exist_ok=True)
  cv2.imwrite(str(target),crop,[cv2.IMWRITE_PNG_COMPRESSION,3])
  rows.append(dict(path=str(target.resolve()),text=label,split=split,group=group,kind='real_french',task='numbers' if kind=='number' else 'text',numeric=kind=='number',alignment_confidence=score,line_index=index,character_range=[start,end],source_box=[left,top,right,bottom],source_line_text=text,license='MIT; Teklia/RIMES-2011-line'))
 return rows,dict(split=split,index=index,crops=len(rows),characters=len(text),mean_alignment_confidence=float(confidence.mean()))

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'ai/runs/production-completion/rimes/crops');p.add_argument('--limit',type=int);p.add_argument('--workers',type=int,default=4);a=p.parse_args()
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 a.output.mkdir(parents=True,exist_ok=False)
 import pyarrow.parquet as pq
 source=ROOT/'ai/runs/production-completion/rimes/source';tasks=[];seen={};duplicates=0
 for original,split in [('validation','val'),('test','test'),('train','train')]:
  table=pq.read_table(source/(original+'.parquet'));data=table.to_pylist()
  for i,row in enumerate(data[:a.limit] if a.limit else data):
   digest=hashlib.sha256(row['image']['bytes']).hexdigest()
   if digest in seen and seen[digest]!=split:duplicates+=1;continue
   seen[digest]=split;tasks.append((split,i,row['image']['bytes'],row['text']))
 model=ROOT/'ai/runs/production-completion/pylaia_rimes';started=time.time();counts={};lines=0
 with (a.output/'manifest.jsonl').open('w') as manifest,(a.output/'line_audit.jsonl').open('w') as audit:
  with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers,mp_context=multiprocessing.get_context('spawn'),initializer=initialize,initargs=(str(model),str(a.output))) as pool:
   for rows,status in pool.map(process,tasks,chunksize=8):
    for row in rows:manifest.write(json.dumps(row,ensure_ascii=False)+'\n');counts[row['split']]=counts.get(row['split'],0)+1
    audit.write(json.dumps(status)+'\n');lines+=1
    if lines%100==0:manifest.flush();audit.flush();print(json.dumps(dict(lines=lines,total=len(tasks),crops=counts,seconds=time.time()-started)),flush=True)
 (a.output/'provenance.json').write_text(json.dumps(dict(dataset=json.loads((source/'dataset-source.json').read_text()),teacher=json.loads((model/'source.json').read_text()),official_splits_preserved=True,cross_split_duplicate_images_skipped=duplicates,transcriptions='Original gold text; CTC supplies geometry only',drive_testdata_used=False,lines=lines,crops=counts,seconds=time.time()-started),indent=2))
 print(json.dumps(dict(complete=True,counts=counts,seconds=time.time()-started)),flush=True)
if __name__=='__main__':main()
