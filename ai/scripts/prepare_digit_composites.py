#!/usr/bin/env python3
"""Compose labelled numeric lines from disjoint original MNIST digit images."""
import collections,concurrent.futures,gzip,hashlib,json,os,struct,urllib.request,datetime
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/production-completion'
FILES={
 'train-images-idx3-ubyte.gz':'440fcabf73cc546fa21475e81ea370265605f56be210a4024d2ca8f203523609',
 'train-labels-idx1-ubyte.gz':'3552534a0a558bbed6aed32b30c495cca23d567ec52cac8be1a0730e8010255c',
 't10k-images-idx3-ubyte.gz':'8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6',
 't10k-labels-idx1-ubyte.gz':'f7ae60f92e00ec6debd23a6088c31dbd2371eca3ffa0defaefb259924204aec6'}
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1';cv2.setNumThreads(1)
 directory=RUN/'mnist';source=directory/'source';source.mkdir(parents=True,exist_ok=True)
 def download(item):
  name,sha=item;path=source/name;url='https://storage.googleapis.com/cvdf-datasets/mnist/'+name
  if not path.exists():
   with urllib.request.urlopen(url,timeout=60) as incoming,path.open('wb') as out:
    while chunk:=incoming.read(1<<20):out.write(chunk)
  assert hashlib.sha256(path.read_bytes()).hexdigest()==sha,name
  return dict(name=name,url=url,sha256=sha,bytes=path.stat().st_size)
 with concurrent.futures.ThreadPoolExecutor(4) as pool:files=list(pool.map(download,FILES.items()))
 (source/'source.json').write_text(json.dumps(dict(source='Original MNIST; LeCun, Cortes, Burges; derived from NIST handwriting',homepage='https://yann.lecun.com/exdb/mnist/',files=files,source_images_redistributed=False),indent=2))
 def load(prefix):
  images=gzip.decompress((source/(prefix+'-images-idx3-ubyte.gz')).read_bytes());labels=gzip.decompress((source/(prefix+'-labels-idx1-ubyte.gz')).read_bytes())
  magic,n,h,w=struct.unpack('>IIII',images[:16]);lm,ln=struct.unpack('>II',labels[:8]);assert magic==2051 and lm==2049 and n==ln
  return np.frombuffer(images[16:],np.uint8).reshape(n,h,w),np.frombuffer(labels[8:],np.uint8)
 train,tl=load('train');test,vl=load('t10k');rows=[];rng=np.random.default_rng(197713)
 for split,count,images,labels,indices in [('train',24000,train,tl,np.arange(len(train))),('val',1200,test,vl,np.arange(5000)),('test',1200,test,vl,np.arange(5000,10000))]:
  by_digit={str(d):indices[labels[indices]==d] for d in range(10)};folder=directory/'images'/split;folder.mkdir(parents=True,exist_ok=True)
  for i in range(count):
   kind=i%4
   if kind==0:text=str(int(rng.integers(0,10000)))
   elif kind==1:text=f'{int(rng.integers(0,100))}.{int(rng.integers(0,10))}'
   elif kind==2:
    date=datetime.date(1970,1,1)+datetime.timedelta(days=int(rng.integers(0,365*60)));text=date.strftime('%d/%m/%Y')
   else:text=f'{int(rng.integers(60,240))}/{int(rng.integers(25,160))}'
   h=64;glyphs=[];lineage=[];pen_height=int(rng.integers(28,49));paper=np.float32(rng.choice([[245,245,245],[215,195,240],[240,230,225]]));ink=np.float32(rng.choice([[165,75,50],[45,45,45],[165,130,120]]))
   for token in text:
    if token.isdigit():
     j=int(rng.choice(by_digit[token]));a=images[j];ys,xs=np.where(a>18);a=a[ys.min():ys.max()+1,xs.min():xs.max()+1]
     height=max(12,round(pen_height*rng.uniform(.85,1.05)));width=max(5,round(a.shape[1]*height/a.shape[0]*rng.uniform(.85,1.15)))
     alpha=cv2.resize(a,(width,height),interpolation=cv2.INTER_LINEAR)/255.;lineage.append(('train' if split=='train' else 'test',j,int(token)))
    else:
     height=pen_height;width=max(5,round(pen_height*(.32 if token=='/' else .12)));a=np.zeros((height,width),np.uint8)
     if token=='/':cv2.line(a,(1,height-2),(width-2,1),255,2,cv2.LINE_AA)
     else:cv2.circle(a,(width//2,height-3),1,255,-1,cv2.LINE_AA)
     alpha=a/255.
    tile=np.broadcast_to(paper,(h,alpha.shape[1]+int(rng.integers(2,7)),3)).copy();top=min(h-alpha.shape[0]-3,max(2,round(h*.75)-alpha.shape[0]+int(rng.integers(-3,4))))
    tile[top:top+alpha.shape[0],:alpha.shape[1]]=paper[None,None,:]*(1-alpha[:,:,None])+ink[None,None,:]*alpha[:,:,None];glyphs.append(tile)
   image=np.concatenate([np.broadcast_to(paper,(h,8,3)),*glyphs,np.broadcast_to(paper,(h,8,3))],axis=1).clip(0,255).astype(np.uint8)
   if i%3==0:cv2.line(image,(0,57),(image.shape[1]-1,57),(95,95,95),1)
   path=folder/f'{i:06d}.png';cv2.imwrite(str(path),image)
   rows.append(dict(path=str(path),text=text,split=split,group=f'mnist_{split}_{i}',kind='genuine_digit_composite',task='dates' if kind==2 else 'numbers',numeric=True,source_digit_images=lineage,writer_split_verified=False,license='Original MNIST attribution; no source images redistributed with app'))
  print(split,count,flush=True)
 (directory/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
 output=RUN/'ocr_data/numeric_digits_mixed';output.mkdir(exist_ok=False)
 base=[json.loads(l) for l in (RUN/'ocr_data/french_numeric_mixed/manifest.jsonl').read_text().splitlines()]
 mixed=base+rows
 (output/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in mixed))
 for split in ['train','val','test']:(output/(split+'.txt')).write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in mixed if r['split']==split))
 (output/'provenance.json').write_text(json.dumps(dict(drive_testdata_used=False,official_mnist_train_used_for_training_only=True,digit_image_identity_disjoint=True,official_test_partition='first 5000 validation; last 5000 test',writer_split_verified=False,mixture_counts=dict(collections.Counter(r['kind'] for r in mixed if r['split']=='train'))),indent=2))
 print('complete',output,flush=True)
if __name__=='__main__':main()
