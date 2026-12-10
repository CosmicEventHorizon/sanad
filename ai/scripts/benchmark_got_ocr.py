#!/usr/bin/env python3
"""Bounded GOT-OCR2 crop baseline; no answer-bearing prompts or dictionaries."""
import argparse
import hashlib
import json
import os
import resource
import time
import unicodedata
from pathlib import Path
os.environ.setdefault('USE_TF','0')
import cv2
import numpy as np
import torch
from PIL import Image
from transformers import AutoProcessor,AutoModelForImageTextToText
from benchmark_mobile_ocr import distance
from robust_crop_processing import augment_crop,preprocess_crop


def load_recognizer(path,dtype,device):
    architecture=json.loads((path/'config.json').read_text()).get('architectures',[])
    if any('LightOnOCR' in name or 'LightOnOcr' in name for name in architecture):
        from transformers import LightOnOcrForConditionalGeneration,LightOnOcrProcessor
        model_class,processor_class=LightOnOcrForConditionalGeneration,LightOnOcrProcessor
    else:
        model_class,processor_class=AutoModelForImageTextToText,AutoProcessor
    processor=processor_class.from_pretrained(str(path),local_files_only=True)
    model,info=model_class.from_pretrained(str(path),torch_dtype=dtype,local_files_only=True,
        attn_implementation='sdpa',output_loading_info=True)
    problems={k:v for k,v in info.items() if k in ['missing_keys','unexpected_keys','mismatched_keys'] and v}
    if problems: raise RuntimeError(f'Checkpoint architecture mismatch; refusing invalid evaluation: {problems}')
    return model.to(device).eval(),processor


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--backend',choices=['got','lighton'],default='got')
    parser.add_argument('--adapter',type=Path)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--split',default='val')
    parser.add_argument('--limit',type=int,default=32)
    parser.add_argument('--conditions',nargs='+',default=['clean'])
    parser.add_argument('--mode',default='deskew')
    parser.add_argument('--letterbox',action='store_true')
    parser.add_argument('--longest-edge',type=int,default=0)
    parser.add_argument('--temperature',type=float,default=0.)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    torch.set_num_threads(4)
    torch.manual_seed(20261130)
    device='cuda' if torch.cuda.is_available() else 'cpu'
    dtype=torch.bfloat16 if device=='cuda' else torch.float32
    model,processor=load_recognizer(args.model,dtype,device)
    if args.adapter:
        from train_lighton_crop_pilot import load_adapters
        load_adapters(model,args.adapter)
        model.eval()
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']==args.split],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    predictions=[]
    for index,row in enumerate(rows):
        source=cv2.imread(row['path'])
        if source is None: raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            seed=int(hashlib.sha256((row['path']+condition).encode()).hexdigest()[:8],16)
            image=source if condition=='clean' else augment_crop(source,np.random.default_rng(seed),1 if condition=='camera' else 1.6)
            image=preprocess_crop(image,args.mode)
            pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
            if args.longest_edge:
                scale=args.longest_edge/max(pil.size)
                pil=pil.resize((max(1,round(pil.width*scale)),max(1,round(pil.height*scale))),Image.Resampling.LANCZOS)
            if args.letterbox:
                side=max(pil.size); square=Image.new('RGB',(side,side),'white')
                square.paste(pil,((side-pil.width)//2,(side-pil.height)//2)); pil=square
            if args.backend=='lighton':
                messages=[{'role':'user','content':[{'type':'image','image':pil}]}]
                inputs=processor.apply_chat_template(messages,add_generation_prompt=True,tokenize=True,return_dict=True,
                                                     return_tensors='pt',enable_thinking=False)
            else:
                inputs=processor(images=pil,return_tensors='pt')
            inputs={k:v.to(device=device,dtype=dtype) if v.is_floating_point() else v.to(device) for k,v in inputs.items()}
            started=time.perf_counter()
            with torch.inference_mode():
                generation={'do_sample':args.temperature>0,'max_new_tokens':64,'use_cache':True}
                if args.temperature>0: generation.update(temperature=args.temperature,top_p=1.)
                if args.backend=='got': generation.update(tokenizer=processor.tokenizer,stop_strings='<|im_end|>')
                tokens=model.generate(**inputs,**generation)
            raw_text=processor.decode(tokens[0,inputs['input_ids'].shape[1]:],skip_special_tokens=True).strip()
            text=' '.join(unicodedata.normalize('NFC',raw_text).split())
            predictions.append({'path':row['path'],'expected':row['text'],'predicted':text,'condition':condition,
                                'generated_text':raw_text,'literal_exact':raw_text==row['text'],
                                'mode':args.mode,'exact':text==row['text'],'distance':distance(row['text'],text),'seconds':time.perf_counter()-started})
        print(f'{index+1}/{len(rows)} {row["text"]!r} -> {text!r}',flush=True)
    scores={}
    for condition in args.conditions:
        group=[r for r in predictions if r['condition']==condition]
        scores[condition]={'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                           'literal_exact':sum(r['literal_exact'] for r in group)/len(group),
                           'cer':sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group)}
    report={'model':str(args.model),'parameters':sum(p.numel() for p in model.parameters()),'letterbox':args.letterbox,
            'backend':args.backend,'longest_edge':args.longest_edge,'temperature':args.temperature,
            'adapter':str(args.adapter) if args.adapter else None,
            'normalization':'Unicode NFC and whitespace folding only; literal generated text also reported.',
            'stop_strings':'<|im_end|>','dtype':str(dtype),
            'scores':scores,'runtime_device':device,'peak_process_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
            'peak_gpu_allocated_mib':torch.cuda.max_memory_allocated()/2**20 if device=='cuda' else None,
            'production_qualified':False,'predictions':predictions}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2))


if __name__=='__main__': main()
