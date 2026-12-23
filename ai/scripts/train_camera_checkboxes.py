#!/usr/bin/env python3
"""Tiny checkbox CNN trained on labeled generated form cells and procedural pen marks.

No Drive photographs. Source documents and random seeds are disjoint between splits.
Camera jitter affects crop placement, lighting, blur, paper colour and pen colour.
"""
import argparse,json,time
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import Dataset,DataLoader

ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2'

class CheckboxNet(nn.Module):
    def __init__(self):
        super().__init__();self.features=nn.Sequential(nn.Conv2d(3,16,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),nn.Conv2d(16,24,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),nn.Conv2d(24,32,3,padding=1),nn.ReLU(),nn.AdaptiveAvgPool2d(1));self.head=nn.Linear(32,1)
    def forward(self,x):return self.head(self.features(x).flatten(1)).squeeze(1)

class Marks(Dataset):
    def __init__(self,split,count,epoch=0):
        self.split,self.count,self.epoch=split,count,epoch
        self.real=[r for r in (json.loads(x) for x in (RUN/'data/checkbox/manifest.jsonl').read_text().splitlines()) if r['split']==split]
    def __len__(self):return self.count
    def __getitem__(self,index):
        seed=dict(train=123456,val=987654,test=2345678)[self.split]+index+self.epoch*100003
        rng=np.random.default_rng(seed);checked=index%2;size=64
        if index%3!=0 and self.real:
            row=self.real[(index//3*2+index%3-1)%len(self.real)];crop=cv2.imread(row['path']);checked=int(row['checked'])
            if self.split=='train':
                matrix=cv2.getRotationMatrix2D((24,24),float(rng.uniform(-7,7)),float(rng.uniform(.92,1.06)));matrix[:,2]+=rng.uniform(-3,3,2)
                crop=cv2.warpAffine(crop,matrix,(48,48),borderMode=cv2.BORDER_REPLICATE)
                crop=np.clip(crop.astype(np.float32)*rng.uniform(.65,1.15)+rng.normal(0,rng.uniform(0,4),crop.shape),0,255).astype(np.uint8)
                if rng.random()<.3:crop=cv2.GaussianBlur(crop,(3,3),float(rng.uniform(.3,.9)))
            crop=cv2.resize(crop,(32,32),interpolation=cv2.INTER_LINEAR)
            return torch.from_numpy((crop.transpose(2,0,1).astype(np.float32)/127.5-1).copy()),torch.tensor(float(checked))
        # Canvas includes adjacent paper/printed rules; markings are drawn before crop jitter.
        background=rng.uniform(185,255,3);background[2]=max(background[2],background[0])
        canvas=np.full((96,96,3),background,np.uint8)
        left,top=27+int(rng.integers(-3,4)),27+int(rng.integers(-3,4));right,bottom=left+42,top+42
        border=tuple(int(x) for x in rng.uniform(30,115,3));cv2.rectangle(canvas,(left,top),(right,bottom),border,int(rng.integers(1,3)),cv2.LINE_AA)
        if rng.random()<.45:
            y=int(rng.choice([18,78]));cv2.line(canvas,(0,y),(95,y),border,1)
        if checked:
            color=tuple(int(x) for x in (rng.uniform([80,15,10],[190,80,65]) if rng.random()<.65 else rng.uniform(10,95,3)))
            center=np.array([48,48])+rng.uniform(-8,8,2);extent=float(rng.uniform(12,23));thickness=int(rng.integers(1,5));style=int(rng.integers(0,5))
            def line(points):cv2.polylines(canvas,[np.round(np.array(points)+center+rng.normal(0,1,(len(points),2))).astype(np.int32)],False,color,thickness,cv2.LINE_AA)
            if style==0:line([[-extent,-extent],[extent,extent]]);line([[-extent,extent],[extent,-extent]])
            elif style==1:line([[-extent,0],[-extent*.2,extent*.6],[extent,-extent]])
            elif style==2:line([[-extent,extent],[extent,-extent]])
            elif style==3:
                for x in np.linspace(-extent,extent,6):line([[x,-extent],[x,extent]])
            else:cv2.circle(canvas,tuple(center.astype(int)),int(extent*.6),color,thickness,cv2.LINE_AA)
        angle=float(rng.uniform(-10,10));matrix=cv2.getRotationMatrix2D((48,48),angle,float(rng.uniform(.8,1.12)))
        canvas=cv2.warpAffine(canvas,matrix,(96,96),borderValue=tuple(float(x) for x in background))
        x,y=rng.integers(10,23,2);crop=canvas[y:y+64,x:x+64].astype(np.float32)
        crop*=rng.uniform(.65,1.1)+np.linspace(-.12,.12,64)[None,:,None]
        crop=np.clip(crop+rng.normal(0,float(rng.uniform(0,5)),crop.shape),0,255).astype(np.uint8)
        if rng.random()<.4:crop=cv2.GaussianBlur(crop,(3,3),float(rng.uniform(.3,1.1)))
        crop=cv2.resize(crop,(32,32),interpolation=cv2.INTER_LINEAR)
        # BGR / 127.5 - 1 matches the Android optional CNN reader.
        return torch.from_numpy((crop.transpose(2,0,1).astype(np.float32)/127.5-1).copy()),torch.tensor(float(checked))

def main():
    p=argparse.ArgumentParser();p.add_argument('--epochs',type=int,default=20);p.add_argument('--samples',type=int,default=24000);p.add_argument('--output',type=Path,default=RUN/'checkbox');a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(2);torch.manual_seed(20261222);device='cuda' if torch.cuda.is_available() else 'cpu';model=CheckboxNet().to(device);optimizer=torch.optim.AdamW(model.parameters(),lr=.001);loss_fn=nn.BCEWithLogitsLoss();best=0;start=time.time();history=[]
    for epoch in range(a.epochs):
        model.train();total=0
        for x,y in DataLoader(Marks('train',a.samples,epoch),batch_size=128,shuffle=True,num_workers=2):
            optimizer.zero_grad();loss=loss_fn(model(x.to(device)),y.to(device));loss.backward();optimizer.step();total+=float(loss)
        model.eval();correct=fp=fn=0
        with torch.no_grad():
            for x,y in DataLoader(Marks('val',2000),batch_size=128,num_workers=2):
                pred=model(x.to(device)).cpu()>0;truth=y.bool();correct+=int((pred==truth).sum());fp+=int((pred&~truth).sum());fn+=int((~pred&truth).sum())
        row=dict(epoch=epoch+1,accuracy=correct/2000,false_positives=fp,false_negatives=fn,elapsed=time.time()-start);history.append(row);print(json.dumps(row),flush=True)
        if row['accuracy']>best:best=row['accuracy'];torch.save(model.state_dict(),a.output/'best.pt')
        (a.output/'history.json').write_text(json.dumps(history,indent=2))
    model.load_state_dict(torch.load(a.output/'best.pt',weights_only=True));model.cpu().eval()
    torch.onnx.export(model,torch.zeros(1,3,32,32),a.output/'checkbox.onnx',input_names=['image'],output_names=['logit'],opset_version=17,dynamo=False)
    (a.output/'classifier.json').write_text(json.dumps(dict(input_size=32,threshold=.5,model='models/checkbox_camera.onnx',output='logit',color='BGR',normalization='x/127.5-1',provenance='Labeled generated form crops plus procedural pen marks; no Drive testdata'),indent=2))
    (a.output/'result.json').write_text(json.dumps(dict(best_validation_accuracy=best,elapsed_seconds=time.time()-start,production_accepted=False),indent=2))

if __name__=='__main__':main()
