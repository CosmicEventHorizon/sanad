#!/usr/bin/env python3
"""Bounded real-handwriting CTC adaptation with an unchanged validation set."""
import argparse
import collections
import hashlib
import itertools
import json
import time
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn
from PIL import Image,ImageOps
from benchmark_mobile_ocr import distance
from pylaia_crop_recognizer import RimesCRNN,legacy_load,prepare_rgb_input
from robust_crop_processing import augment_crop


def prepare(image,max_width=2048):
    return prepare_rgb_input(image,max_width)


def collate(examples):
    widths=torch.tensor([image.shape[2] for image,label,fallback in examples])
    images=torch.zeros(len(examples),3,128,int(widths.max()))
    for index,(image,label,fallback) in enumerate(examples): images[index,:,:,:image.shape[2]]=image
    labels=torch.cat([label for image,label,fallback in examples])
    return images,widths//8,labels,torch.tensor([len(label) for image,label,fallback in examples]),sum(fallback for image,label,fallback in examples)


class CropDataset(torch.utils.data.Dataset):
    def __init__(self,rows,encode): self.rows=rows;self.encode=encode
    def __len__(self):return len(self.rows)
    def __getitem__(self,index):
        row=self.rows[index];image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        rng=np.random.default_rng(int(hashlib.sha256((row['path']+'pylaia-train').encode()).hexdigest()[:8],16))
        original=image
        if rng.random()<.3: image=augment_crop(image,rng,.5)
        tensor=prepare(image)
        required=len(row['text'])+sum(a==b for a,b in zip(row['text'],row['text'][1:]))
        fallback=0
        if tensor.shape[2]//8<required and image is not original:
            tensor=prepare(original);fallback=1
        if tensor.shape[2]//8<required:
            raise ValueError('Unalignable supervised crop: '+row['path']+' / '+repr(row['text']))
        return tensor,torch.tensor([self.encode[c] for c in row['text']],dtype=torch.long),fallback


@torch.inference_mode()
def evaluate(model,rows,characters):
    model.eval();predictions=[]
    for row in rows:
        image=cv2.imread(row['path'])
        ids=model(prepare(image)[None].cuda())[:,0].argmax(-1).cpu().tolist()
        text=''.join(characters[k] for k,g in itertools.groupby(ids) if k).strip()
        predictions.append({'path':row['path'],'expected':row['text'],'predicted':text,
            'exact':text==row['text'],'distance':distance(row['text'],text),
            'source_kind':row.get('source_kind'),'font':row.get('font')})
    def score(group):
        return {'samples':len(group),'exact':sum(r['exact'] for r in group)/max(1,len(group)),
            'cer':sum(r['distance'] for r in group)/max(1,sum(len(r['expected']) for r in group))}
    slices=collections.defaultdict(list)
    for row in predictions:slices[row['source_kind']].append(row)
    return {**score(predictions),'slices':{key:score(group) for key,group in slices.items()},'predictions':predictions}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--samples',type=int,default=4096)
    p.add_argument('--epochs',type=int,default=2)
    p.add_argument('--batch-size',type=int,default=8)
    p.add_argument('--learning-rate',type=float,default=.0003)
    args=p.parse_args()
    if not 1<=args.epochs<=3 or args.samples*args.epochs>16384:
        raise SystemExit('Short trial is capped at 16,384 exposures and three epochs.')
    args.output.mkdir(parents=True,exist_ok=False)
    torch.manual_seed(20261130);torch.set_num_threads(4);cv2.setNumThreads(1)
    rng=np.random.default_rng(20261130)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    train=[r for r in rows if r['split']=='train']
    if any(r.get('font')=='real_handwriting' and r.get('quad_ordering')!='cyclic_minimum_sum_v2' for r in rows):
        raise ValueError('Real crop geometry must be rebuilt before training')
    source_metadata={r.get('raw_source_path',r['path']):r for r in rows}
    selection=[json.loads(x) for x in args.selection.read_text().splitlines()]
    selection=[{**source_metadata[r['source']],**r} for r in selection if r.get('condition','clean')=='clean']
    if any(r['split']!='val' for r in selection):raise ValueError('Selection contains a non-validation source')
    # Each source style/document contributes at most one fixed selection row.
    chosen={}
    for row in sorted(selection,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest()):
        chosen.setdefault(row.get('font') if row.get('font')!='real_handwriting' else row.get('group'),row)
    validation=list(chosen.values())[:160]
    if not train or not validation:raise ValueError('Missing train/validation data')
    groups=collections.defaultdict(set)
    for row in rows:groups[row['split']].add(row['group'])
    if groups['train']&groups['val']:raise ValueError('Source groups overlap')
    old={int(index):symbol for symbol,index in [line.rsplit(' ',1) for line in (args.base/'syms.txt').read_text().splitlines()]}
    characters=['']+[old[index] for index in range(1,99)]
    extra=sorted(set(''.join(r['text'] for r in train))-set(characters)-{' '})
    characters+=extra+[' ']
    encode={character:index for index,character in enumerate(characters)}
    model=RimesCRNN(channels=3,labels=len(characters))
    original=legacy_load(args.base/'weights.ckpt')['state_dict']
    original={key.removeprefix('model.'):value for key,value in original.items()}
    # RGB luminance coefficients preserve the original gray-filter response.
    original['conv.0.conv.weight']=original['conv.0.conv.weight']*torch.tensor([.299,.587,.114])[None,:,None,None]
    weights=model.state_dict()
    weights.update({key:value for key,value in original.items() if not key.startswith('linear.')})
    for source_index in range(100):
        target=0 if source_index==0 else len(characters)-1 if source_index==99 else source_index
        weights['linear.weight'][target]=original['linear.weight'][source_index]
        weights['linear.bias'][target]=original['linear.bias'][source_index]
    model.load_state_dict(weights);model.cuda()
    buckets=collections.defaultdict(lambda:collections.defaultdict(list))
    for row in train:
        kind=row.get('source_kind');bucket=kind if kind in ['real_handwriting','production_crop_replay'] else 'other'
        buckets[bucket][row.get('font') if row.get('font')!='real_handwriting' else row['group']].append(row)
    sampled=[]
    for kind,fraction in [('real_handwriting',.35),('production_crop_replay',.55),('other',.1)]:
        count=round(args.samples*fraction);keys=sorted(buckets[kind])
        if not keys:raise ValueError('Empty source bucket '+kind)
        for index in range(count):
            group=buckets[kind][keys[index%len(keys)]];sampled.append(group[int(rng.integers(len(group)))])
    rng.shuffle(sampled)
    loader=torch.utils.data.DataLoader(CropDataset(sampled,encode),batch_size=args.batch_size,
        shuffle=True,num_workers=2,collate_fn=collate,pin_memory=True)
    optimizer=torch.optim.AdamW(model.parameters(),lr=args.learning_rate,weight_decay=.0001)
    criterion=nn.CTCLoss(blank=0,zero_infinity=False)
    state={'status':'bounded_pilot','long_training':False,'exposure_cap':args.samples*args.epochs,
        'parameters':sum(p.numel() for p in model.parameters()),'base':str(args.base),
        'characters':characters,'input':{'height':128,'maximum_width':2048,'channels':'inverted RGB'},
        'validation_source_groups_disjoint':True}
    (args.output/'state.json').write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')
    history=[];started=time.time();best=-1.;step=0;exposures=0;augmentation_fallbacks=0
    def checkpoint(label):
        nonlocal best
        result=evaluate(model,validation,characters)
        history.append({'step':step,'exposures':exposures,**{k:v for k,v in result.items() if k!='predictions'}})
        print(json.dumps(history[-1]),flush=True)
        (args.output/(label+'.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
        if result['exact']>best:
            best=result['exact'];torch.save({'state_dict':model.state_dict(),'characters':characters},args.output/'best.pt')
            (args.output/'best_validation.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
        state.update(step=step,exposures=exposures,history=history,elapsed_seconds=time.time()-started)
        (args.output/'state.json').write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')
    try:
        checkpoint('baseline')
        for epoch in range(args.epochs):
            for images,lengths,labels,label_lengths,fallback_count in loader:
                if time.time()-started>600:raise TimeoutError('Ten-minute pilot limit reached')
                model.train();optimizer.zero_grad(set_to_none=True)
                logits=model(images.cuda(non_blocking=True),lengths)
                loss=criterion(logits.log_softmax(-1),labels.cuda(),lengths,label_lengths)
                if not torch.isfinite(loss):raise FloatingPointError('Invalid CTC alignment or loss')
                loss.backward();nn.utils.clip_grad_norm_(model.parameters(),5.);optimizer.step()
                step+=1;exposures+=len(images)
                augmentation_fallbacks+=fallback_count
                fraction=step/(args.epochs*len(loader))
                for group in optimizer.param_groups:
                    group['lr']=args.learning_rate*(.2+.8*(1+np.cos(np.pi*fraction))/2)
                if step%20==0:print(f'step {step} exposures {exposures} loss {loss.item():.4f} elapsed {time.time()-started:.1f}s',flush=True)
                if step%128==0:checkpoint(f'validation_{step}')
            checkpoint(f'epoch_{epoch+1}')
        state.update(status='pilot_complete')
    except BaseException as error:
        state.update(status='failed',error=repr(error));raise
    finally:
        state.update(history=history,elapsed_seconds=time.time()-started,
            augmentation_fallbacks_for_ctc_frame_budget=augmentation_fallbacks)
        (args.output/'state.json').write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')
        (args.output/'sampled_training_paths.json').write_text(json.dumps([r['path'] for r in sampled],indent=2)+'\n')


if __name__=='__main__':main()
