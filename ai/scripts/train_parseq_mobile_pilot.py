#!/usr/bin/env python3
"""Bounded PARSeq crop pilot with Latin accents, spaces and longer text lines."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import sys
import time
import unicodedata
from pathlib import Path
os.environ.setdefault('USE_TF','0')
import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import Dataset,DataLoader

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'.tools/parseq'))
from strhub.models.utils import create_model
from robust_crop_processing import preprocess_crop
from benchmark_mobile_ocr import distance


def initialize_model():
    old=create_model('parseq',pretrained=True)
    alphabet=old.hparams.charset_train+' '+''.join(x for x in 'ÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸàâäçéèêëîïôöùûüÿœŒ’' if x not in old.hparams.charset_train)
    model=create_model('parseq',pretrained=False,img_size=(32,256),max_label_length=40,
                       charset_train=alphabet,charset_test=alphabet,perm_num=4,perm_mirrored=False)
    source=old.model.state_dict(); target=model.model.state_dict()
    for key in target:
        if key in source and target[key].shape==source[key].shape:
            target[key]=source[key]
    pos=source['encoder.pos_embed'].reshape(1,8,16,-1).permute(0,3,1,2)
    target['encoder.pos_embed']=F.interpolate(pos,size=(8,32),mode='bicubic',align_corners=False).permute(0,2,3,1).reshape(1,256,-1)
    target['pos_queries'][:,:26]=source['pos_queries']
    for char,new_id in model.tokenizer._stoi.items():
        source_char=char
        if source_char not in old.tokenizer._stoi and len(char)==1:
            source_char=''.join(x for x in unicodedata.normalize('NFD',char) if not unicodedata.combining(x))
        if source_char not in old.tokenizer._stoi:
            continue
        old_id=old.tokenizer._stoi[source_char]
        target['text_embed.embedding.weight'][new_id]=source['text_embed.embedding.weight'][old_id]
        if new_id<target['head.weight'].shape[0] and old_id<source['head.weight'].shape[0]:
            target['head.weight'][new_id]=source['head.weight'][old_id]
            target['head.bias'][new_id]=source['head.bias'][old_id]
    model.model.load_state_dict(target)
    return model


def load_candidate(path):
    checkpoint=torch.load(path,map_location='cpu',weights_only=False)
    model=create_model('parseq',pretrained=False,**checkpoint['configuration'])
    model.load_state_dict(checkpoint['state_dict'])
    return model


class CropDataset(Dataset):
    def __init__(self,rows,mode='tight'):
        self.rows=rows; self.mode=mode

    def __len__(self): return len(self.rows)

    def __getitem__(self,index):
        row=self.rows[index]; image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        image=preprocess_crop(image,self.mode)
        rgb=cv2.cvtColor(cv2.resize(image,(256,32)),cv2.COLOR_BGR2RGB)
        pixels=torch.from_numpy(rgb.copy()).permute(2,0,1).float()/127.5-1
        return pixels,row['text']


@torch.inference_mode()
def evaluate(model,loader):
    model.eval(); results=[]
    for pixels,labels in loader:
        predictions,_=model.tokenizer.decode(model(pixels.cuda()).softmax(-1))
        results.extend({'expected':truth,'predicted':pred,'distance':distance(truth,pred),'exact':truth==pred}
                       for truth,pred in zip(labels,predictions))
    return {'exact':sum(x['exact'] for x in results)/len(results),
            'cer':sum(x['distance'] for x in results)/sum(len(x['expected']) for x in results),
            'samples':len(results),'predictions':results}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,default=ROOT/'dataset/prepared/robust_form1_v2/manifest.jsonl')
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/parseq_pilot')
    parser.add_argument('--steps',type=int,default=300)
    parser.add_argument('--batch-size',type=int,default=24)
    parser.add_argument('--mode',default='tight')
    parser.add_argument('--replay-fraction',type=float,default=0.)
    args=parser.parse_args()
    if not 1<=args.steps<=400:
        raise SystemExit('This is a bounded pilot: steps must be 1–400.')
    args.output.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(4); cv2.setNumThreads(1); torch.manual_seed(20261130); np.random.seed(20261130)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    train=[x for x in rows if x['split']=='train']
    val=sorted([x for x in rows if x['split']=='val'],key=lambda x:hashlib.sha256(x['path'].encode()).hexdigest())[:256]
    if args.replay_fraction:
        replay=[r.get('source_kind')=='production_crop_replay' for r in train]
        replay_count=sum(replay)
        if not replay_count or replay_count==len(train): raise SystemExit('Replay requires both source groups.')
        weights=[args.replay_fraction/replay_count if is_replay else (1-args.replay_fraction)/(len(train)-replay_count) for is_replay in replay]
        sampler=torch.utils.data.WeightedRandomSampler(weights,len(train),replacement=True)
        train_loader=DataLoader(CropDataset(train,args.mode),batch_size=args.batch_size,sampler=sampler,num_workers=2,pin_memory=True)
    else:
        train_loader=DataLoader(CropDataset(train,args.mode),batch_size=args.batch_size,shuffle=True,num_workers=2,pin_memory=True)
    val_loader=DataLoader(CropDataset(val,args.mode),batch_size=16,num_workers=2)
    model=initialize_model().cuda()
    configuration={key:model.hparams[key] for key in ['charset_train','charset_test','img_size','max_label_length','perm_num','perm_mirrored']}
    parameters=sum(p.numel() for p in model.parameters())
    optimizer=torch.optim.AdamW(model.parameters(),lr=5e-5,weight_decay=1e-4)
    scaler=torch.amp.GradScaler('cuda')
    iterator=iter(train_loader); best=0; history=[]; started=time.time()
    for step in range(1,args.steps+1):
        try: pixels,labels=next(iterator)
        except StopIteration:
            iterator=iter(train_loader); pixels,labels=next(iterator)
        model.train(); optimizer.zero_grad(set_to_none=True)
        pixels=pixels.cuda(non_blocking=True)
        with torch.autocast(device_type='cuda',dtype=torch.float16):
            # Use the reference permutation objective, including reverse/null
            # contexts needed by its inference-time cloze refinement.
            loss=model.training_step((pixels,list(labels)),step)
        scaler.scale(loss).backward(); scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
        scaler.step(optimizer); scaler.update()
        for group in optimizer.param_groups:
            group['lr']=5e-5*(.25+.75*(1+math.cos(math.pi*step/args.steps))/2)
        if step%25==0:
            print(f'step {step}/{args.steps} loss={float(loss.detach()):.4f} elapsed={time.time()-started:.1f}s',flush=True)
        if step%100==0 or step==args.steps:
            metrics=evaluate(model,val_loader)
            small={k:v for k,v in metrics.items() if k!='predictions'}; small.update(step=step)
            history.append(small); print(json.dumps(small),flush=True)
            if small['exact']>best:
                best=small['exact']
                torch.save({'state_dict':model.state_dict(),'configuration':configuration,'mode':args.mode},args.output/'best.pt')
                (args.output/'validation.json').write_text(json.dumps(metrics,indent=2,ensure_ascii=False)+'\n')
    report={'status':'pilot_complete','long_training':False,'steps':args.steps,'parameters':parameters,
            'float32_weights_mib':parameters*4/1024**2,'elapsed_seconds':time.time()-started,
            'mode':args.mode,'history':history,'production_accepted':False}
    (args.output/'state.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    main()
