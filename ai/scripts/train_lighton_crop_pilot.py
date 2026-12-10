#!/usr/bin/env python3
"""Bounded crop-transcription adaptation of a phone-sized OCR language model."""
import argparse
import hashlib
import json
import math
import os
import time
from pathlib import Path
os.environ.setdefault('USE_TF','0')
import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from transformers import AutoProcessor,AutoModelForImageTextToText
from benchmark_mobile_ocr import distance


class LowRankLinear(torch.nn.Module):
    def __init__(self,base,rank=8,alpha=16):
        super().__init__()
        self.base=base
        self.scale=alpha/rank
        self.lora_a=torch.nn.Parameter(torch.empty(rank,base.in_features,device=base.weight.device,dtype=torch.float32))
        self.lora_b=torch.nn.Parameter(torch.zeros(base.out_features,rank,device=base.weight.device,dtype=torch.float32))
        torch.nn.init.kaiming_uniform_(self.lora_a,a=math.sqrt(5))

    def forward(self,x):
        update=F.linear(F.linear(x.float(),self.lora_a),self.lora_b)
        return self.base(x)+update.to(x.dtype)*self.scale


def inject_adapters(model,rank=8,alpha=16,include_vision=False):
    for parameter in model.parameters(): parameter.requires_grad=False
    selected=[]
    for name,module in list(model.named_modules()):
        if not isinstance(module,torch.nn.Linear): continue
        if not ('language_model' in name or '.visual.merger.' in name or
                (include_vision and '.visual.' in name)): continue
        parent,_,child=name.rpartition('.')
        setattr(model.get_submodule(parent),child,LowRankLinear(module,rank,alpha))
        selected.append(name)
    assert selected
    return selected


def load_adapters(model,path):
    saved=torch.load(path,map_location='cpu',weights_only=False)
    inject_adapters(model,saved['rank'],saved['alpha'],saved.get('include_vision',False))
    result=model.load_state_dict(saved['state_dict'],strict=False)
    assert not result.unexpected_keys
    return saved


def read_image(row,longest_edge):
    image=Image.open(row['path']).convert('RGB')
    scale=longest_edge/max(image.size)
    return image.resize((max(1,round(image.width*scale)),max(1,round(image.height*scale))),Image.Resampling.LANCZOS)


def conversation(image,text=None,task_prompt=None):
    messages=[{'role':'user','content':[{'type':'image','image':image}]}]
    if task_prompt: messages[0]['content'].append({'type':'text','text':task_prompt})
    if text is not None: messages.append({'role':'assistant','content':[{'type':'text','text':text}]})
    return messages


def inputs_for(processor,image,text=None,task_prompt=None):
    return processor.apply_chat_template(conversation(image,text,task_prompt),add_generation_prompt=text is None,
        tokenize=True,return_dict=True,return_tensors='pt',enable_thinking=False)


def to_device(batch):
    return {key:value.to(device='cuda',dtype=torch.bfloat16) if value.is_floating_point() else value.cuda() for key,value in batch.items()}


@torch.inference_mode()
def evaluate(model,processor,rows,longest_edge,task_prompt=None):
    model.eval(); predictions=[]
    for row in rows:
        image=read_image(row,longest_edge)
        inputs=to_device(inputs_for(processor,image,task_prompt=task_prompt))
        ids=model.generate(**inputs,do_sample=False,max_new_tokens=64,use_cache=True)
        text=processor.decode(ids[0,inputs['input_ids'].shape[1]:],skip_special_tokens=True).strip()
        predictions.append({'path':row['path'],'expected':row['text'],'predicted':text,'exact':text==row['text'],
                            'source_kind':row.get('source_kind'),'font':row.get('font'),
                            'distance':distance(row['text'],text)})
    return {'samples':len(rows),'exact':sum(r['exact'] for r in predictions)/len(rows),
            'cer':sum(r['distance'] for r in predictions)/sum(len(r['expected']) for r in predictions),'predictions':predictions}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--steps',type=int,default=100)
    parser.add_argument('--accumulate',type=int,default=2)
    parser.add_argument('--longest-edge',type=int,default=768)
    parser.add_argument('--val-limit',type=int,default=16)
    parser.add_argument('--learning-rate',type=float,default=0.0001)
    parser.add_argument('--rank',type=int,default=8)
    parser.add_argument('--eval-every',type=int,default=25)
    parser.add_argument('--initial-adapter',type=Path)
    parser.add_argument('--engine',choices=['lighton','glm_ocr'],default='lighton')
    parser.add_argument('--adapt-vision',action='store_true')
    args=parser.parse_args()
    if not 1<=args.steps<=400 or args.accumulate*args.steps>1600:
        raise SystemExit('This pilot is bounded to <=400 updates and <=1600 training exposures.')
    args.output.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(4); torch.manual_seed(20261130)
    rng=np.random.default_rng(20261130)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    training=[r for r in rows if r['split']=='train']
    replay=[r for r in training if r.get('source_kind')=='production_crop_replay']
    other=[r for r in training if r.get('source_kind')!='production_crop_replay']
    validation=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.val_limit]
    assert training and validation
    processor=AutoProcessor.from_pretrained(str(args.model),local_files_only=True)
    model=AutoModelForImageTextToText.from_pretrained(str(args.model),dtype=torch.bfloat16,
        local_files_only=True,attn_implementation='sdpa').cuda()
    if args.initial_adapter: load_adapters(model,args.initial_adapter)
    else: inject_adapters(model,args.rank,2*args.rank,args.adapt_vision)
    task_prompt='Text Recognition:' if args.engine=='glm_ocr' else None
    parameters=[p for p in model.parameters() if p.requires_grad]
    optimizer=torch.optim.AdamW(parameters,lr=args.learning_rate,weight_decay=.01)
    best=-1.; history=[]; started=time.time(); sampled=[]
    state={'status':'short_pilot_training','long_training':False,'steps':args.steps,
           'training_exposure_budget':args.steps*args.accumulate,'trainable_parameters':sum(p.numel() for p in parameters),
           'base_model':str(args.model.resolve()),'manifest':str(args.manifest.resolve()),'longest_edge':args.longest_edge,
           'engine':args.engine,'include_vision':args.adapt_vision,'task_prompt':task_prompt}
    (args.output/'state.json').write_text(json.dumps(state,indent=2)+'\n')
    try:
        baseline=evaluate(model,processor,validation,args.longest_edge,task_prompt)
        (args.output/'baseline_validation.json').write_text(json.dumps(baseline,indent=2,ensure_ascii=False)+'\n')
        history.append({'step':0,**{k:v for k,v in baseline.items() if k!='predictions'}})
        print(json.dumps(history[-1]),flush=True)
        for step in range(1,args.steps+1):
            if time.time()-started>900: raise TimeoutError('Bounded pilot exceeded 15 minutes.')
            model.train(); optimizer.zero_grad(set_to_none=True); loss_sum=0.
            for micro in range(args.accumulate):
                pool=replay if replay and other and rng.random()<.65 else other or training
                row=pool[int(rng.integers(len(pool)))]; sampled.append(row['path'])
                image=read_image(row,args.longest_edge)
                prefix=inputs_for(processor,image,task_prompt=task_prompt)
                batch=inputs_for(processor,image,row['text'],task_prompt)
                prompt_length=prefix['input_ids'].shape[1]
                assert torch.equal(prefix['input_ids'],batch['input_ids'][:,:prompt_length]), 'Prompt/response label alignment failed'
                labels=batch['input_ids'].clone(); labels[:,:prompt_length]=-100
                labels[batch['attention_mask']==0]=-100
                batch=to_device(batch); labels=labels.cuda()
                with torch.autocast(device_type='cuda',dtype=torch.bfloat16):
                    result=model(**batch,labels=labels,use_cache=False)
                    loss=result.loss/args.accumulate
                if not torch.isfinite(loss): raise FloatingPointError('Nonfinite training loss')
                loss.backward(); loss_sum+=float(loss.detach())
            torch.nn.utils.clip_grad_norm_(parameters,1.)
            optimizer.step()
            for group in optimizer.param_groups:
                group['lr']=args.learning_rate*(.2+.8*(1+math.cos(math.pi*step/args.steps))/2)
            if step%5==0: print(f'step {step}/{args.steps} loss={loss_sum:.4f} elapsed={time.time()-started:.1f}s',flush=True)
            if step%args.eval_every==0 or step==args.steps:
                metrics=evaluate(model,processor,validation,args.longest_edge,task_prompt)
                summary={k:v for k,v in metrics.items() if k!='predictions'}; summary.update(step=step)
                history.append(summary); print(json.dumps(summary),flush=True)
                if metrics['exact']>best:
                    best=metrics['exact']
                    adapters={k:v.detach().cpu() for k,v in model.state_dict().items() if '.lora_' in k}
                    torch.save({'state_dict':adapters,'rank':args.rank,'alpha':args.rank*2,
                                'base_model':str(args.model.resolve()),'longest_edge':args.longest_edge,
                                'engine':args.engine,'task_prompt':task_prompt,'include_vision':args.adapt_vision},args.output/'best_adapter.pt')
                    (args.output/'validation.json').write_text(json.dumps(metrics,indent=2,ensure_ascii=False)+'\n')
                state.update(step=step,history=history,elapsed_seconds=time.time()-started)
                (args.output/'state.json').write_text(json.dumps(state,indent=2)+'\n')
        state.update(status='pilot_complete',elapsed_seconds=time.time()-started,history=history)
    except BaseException as error:
        state.update(status='failed',error=repr(error)); raise
    finally:
        (args.output/'state.json').write_text(json.dumps(state,indent=2)+'\n')
        (args.output/'sampled_training_paths.json').write_text(json.dumps(sampled,indent=2)+'\n')


if __name__=='__main__': main()
