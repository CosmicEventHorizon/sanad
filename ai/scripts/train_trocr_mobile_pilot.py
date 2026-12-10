#!/usr/bin/env python3
"""Bounded handwriting-specialist pilot; no deployment or long training."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
os.environ.setdefault('USE_TF','0')
import cv2
import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset,DataLoader
from transformers import TrOCRProcessor,VisionEncoderDecoderModel
from transformers.utils import logging
from robust_crop_processing import preprocess_crop
from benchmark_mobile_ocr import distance

ROOT=Path(__file__).resolve().parents[2]


class Crops(Dataset):
    def __init__(self,rows,mode): self.rows=rows; self.mode=mode
    def __len__(self): return len(self.rows)
    def __getitem__(self,index):
        row=self.rows[index]; image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        image=preprocess_crop(image,self.mode)
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)).resize((384,384),Image.Resampling.BICUBIC)
        pixels=torch.from_numpy(np.asarray(pil).copy()).permute(2,0,1).float()/127.5-1
        return pixels,row['text']


@torch.inference_mode()
def evaluate(model,processor,loader):
    model.eval(); rows=[]
    for pixels,expected in loader:
        tokens=model.generate(pixels.cuda(),max_new_tokens=48,num_beams=1,use_cache=False)
        predicted=processor.batch_decode(tokens,skip_special_tokens=True)
        rows.extend({'expected':a,'predicted':b,'exact':a==b,'distance':distance(a,b)} for a,b in zip(expected,predicted))
    return {'samples':len(rows),'exact':sum(x['exact'] for x in rows)/len(rows),
            'cer':sum(x['distance'] for x in rows)/sum(len(x['expected']) for x in rows),'predictions':rows}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,default=ROOT/'dataset/prepared/robust_form1_v2/manifest.jsonl')
    parser.add_argument('--model',default='microsoft/trocr-small-handwritten')
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/trocr_small_pilot')
    parser.add_argument('--steps',type=int,default=200)
    parser.add_argument('--batch-size',type=int,default=8)
    parser.add_argument('--mode',default='tight')
    args=parser.parse_args()
    if not 1<=args.steps<=300: raise SystemExit('Pilot is limited to 1–300 steps.')
    logging.set_verbosity_error(); torch.set_num_threads(4); cv2.setNumThreads(1); torch.manual_seed(20261130)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    train=[r for r in rows if r['split']=='train']
    val=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:128]
    train_loader=DataLoader(Crops(train,args.mode),batch_size=args.batch_size,shuffle=True,num_workers=2,pin_memory=True)
    val_loader=DataLoader(Crops(val,args.mode),batch_size=8,num_workers=2)
    processor=TrOCRProcessor.from_pretrained(args.model,local_files_only=True)
    model=VisionEncoderDecoderModel.from_pretrained(args.model,local_files_only=True,attn_implementation='eager').cuda()
    model.config.decoder_start_token_id=processor.tokenizer.cls_token_id
    model.config.pad_token_id=processor.tokenizer.pad_token_id
    model.generation_config.decoder_start_token_id=processor.tokenizer.cls_token_id
    model.generation_config.pad_token_id=processor.tokenizer.pad_token_id
    model.generation_config.eos_token_id=processor.tokenizer.eos_token_id
    model.generation_config.use_cache=False
    optimizer=torch.optim.AdamW(model.parameters(),lr=3e-5,weight_decay=.01)
    scaler=torch.amp.GradScaler('cuda'); iterator=iter(train_loader)
    args.output.mkdir(parents=True,exist_ok=True)
    best=-1.; history=[]; started=time.time()
    for step in range(1,args.steps+1):
        try: pixels,texts=next(iterator)
        except StopIteration:
            iterator=iter(train_loader); pixels,texts=next(iterator)
        model.train(); optimizer.zero_grad(set_to_none=True)
        labels=processor.tokenizer(list(texts),padding=True,max_length=64,truncation=True,return_tensors='pt').input_ids.cuda()
        labels[labels==processor.tokenizer.pad_token_id]=-100
        with torch.autocast(device_type='cuda',dtype=torch.float16):
            loss=model(pixel_values=pixels.cuda(non_blocking=True),labels=labels).loss
        scaler.scale(loss).backward(); scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
        scaler.step(optimizer); scaler.update()
        if step%25==0: print(f'step {step}/{args.steps} loss={float(loss.detach()):.4f} elapsed={time.time()-started:.1f}s',flush=True)
        if step%100==0 or step==args.steps:
            metrics=evaluate(model,processor,val_loader)
            small={k:v for k,v in metrics.items() if k!='predictions'}; small['step']=step
            history.append(small); print(json.dumps(small),flush=True)
            if small['exact']>best:
                best=small['exact']; model.save_pretrained(args.output/'best'); processor.save_pretrained(args.output/'best')
                (args.output/'validation.json').write_text(json.dumps(metrics,indent=2,ensure_ascii=False)+'\n')
    report={'status':'pilot_complete','model':args.model,'long_training':False,'steps':args.steps,
            'mode':args.mode,'history':history,'elapsed_seconds':time.time()-started,'production_accepted':False}
    (args.output/'state.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
