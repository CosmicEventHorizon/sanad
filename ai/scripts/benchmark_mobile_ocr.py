#!/usr/bin/env python3
"""Raw crop benchmark: no dictionary substitutions, no field-value correction."""
from __future__ import annotations
import argparse
import collections
import csv
import hashlib
import json
import os
import resource
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from robust_crop_processing import augment_crop, preprocess_crop

ROOT=Path(__file__).resolve().parents[2]


def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):
            nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]


def augmentation_seed(row, condition):
    """Keep a sample's stress image stable across model and crop directories."""
    identity=row.get('sample_id',Path(row['path']).stem)
    return int(hashlib.sha256((identity+'|'+condition+'|crop-stress-v2').encode()).hexdigest()[:8],16)


class PaddleRecognizer:
    def __init__(self,model,dictionary,threads=4,max_width=None):
        options=ort.SessionOptions()
        options.intra_op_num_threads=threads
        options.inter_op_num_threads=1
        options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        self.session=ort.InferenceSession(str(model),sess_options=options,providers=['CPUExecutionProvider'])
        self.characters=['']+dictionary.read_text().splitlines()+[' ']
        self.model=model
        metadata=model.parent/'input_configuration.json'
        profile=json.loads(metadata.read_text()) if metadata.exists() else {}
        self.resize_mode=profile.get('resize_mode','aspect')
        self.preprocessing=profile.get('preprocessing','none')
        self.dynamic_width=profile.get('dynamic_width',False)
        self.minimum_width=int(profile.get('minimum_width',8))
        self.padding_value=float(profile.get('padding_value',0.))
        shape=self.session.get_inputs()[0].shape
        self.height=int(shape[2]) if isinstance(shape[2],int) else 48
        self.base_width=int(profile.get('width',round(320*self.height/48/32)*32))
        self.max_width=round(max_width*self.height/48) if max_width is not None else self.base_width

    def prepare(self,image):
        if getattr(self,'preprocessing','none')=='pylaia_ink':
            from pylaia_crop_processing import prepare_pylaia_crop
            image=prepare_pylaia_crop(image)
        h,w=image.shape[:2]
        width=self.max_width if getattr(self,'resize_mode','aspect')=='stretch' else min(self.max_width,max(1,int(np.ceil(self.height*w/h))))
        input_width=int(np.ceil(max(width,getattr(self,'minimum_width',8))/32))*32 if getattr(self,'dynamic_width',False) else max(self.base_width,int(np.ceil(width/32))*32) if self.max_width>self.base_width else self.base_width
        resized=cv2.resize(image,(width,self.height),interpolation=cv2.INTER_LINEAR)
        tensor=np.full((1,3,self.height,input_width),getattr(self,'padding_value',0.),np.float32)
        tensor[0,:,:,:width]=resized.transpose(2,0,1)/127.5-1
        return tensor

    def decode(self,probs):
        ids=probs.argmax(1)
        selected=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
        return ''.join(self.characters[ids[i]] for i in selected).strip()

    def decode_scored(self,probs):
        text,confidence,_=self.decode_detailed(probs)
        return text,confidence

    def decode_detailed(self,probs):
        ids=probs.argmax(1)
        selected=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
        chars=[]; scores=[]
        for i in selected:
            piece=self.characters[ids[i]]
            chars.extend(piece); scores.extend([float(probs[i,ids[i]])]*len(piece))
        while chars and chars[0].isspace(): chars.pop(0); scores.pop(0)
        while chars and chars[-1].isspace(): chars.pop(); scores.pop()
        text=''.join(chars)
        confidence=float(np.exp(np.mean(np.log(np.maximum(probs[selected,ids[selected]],1e-8))))) if selected else 0.
        return text,confidence,scores

    def recognize_scored(self,image):
        tensor=self.prepare(image)
        probs=self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0][0]
        return self.decode_scored(probs)

    def recognize_detailed(self,image):
        tensor=self.prepare(image)
        probs=self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0][0]
        return self.decode_detailed(probs)

    def recognize(self,image):
        tensor=self.prepare(image)
        probs=self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0][0]
        return self.decode(probs)

    def probabilities(self,image):
        tensor=self.prepare(image)
        return self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0][0]

class PaddleDynamicRecognizer(PaddleRecognizer):
    """Fast development evaluation; input preprocessing matches ONNX exactly.

    GPU timings from this backend are explicitly not Android measurements.
    """
    def __init__(self,checkpoint,config_path,dictionary,max_width=None):
        import copy
        import sys
        os.environ.setdefault('FLAGS_conv_workspace_size_limit','256')
        os.environ.setdefault('FLAGS_allocator_strategy','auto_growth')
        os.environ.setdefault('FLAGS_use_legacy_linear','1')
        import paddle
        import yaml
        sys.path.insert(0,str(ROOT/'.tools/PaddleOCR'))
        from ppocr.modeling.architectures import build_model
        self.paddle=paddle
        self.device='gpu:0' if paddle.is_compiled_with_cuda() else 'cpu'
        paddle.set_device(self.device)
        config=yaml.safe_load(config_path.read_text())
        self.resize_mode=config['Global'].get('ocr_resize_mode','aspect')
        self.characters=['']+dictionary.read_text().splitlines()+[' ']
        self.height=config['Global'].get('d2s_train_image_shape',[3,48,320])[1]
        self.base_width=config['Global'].get('d2s_train_image_shape',[3,48,320])[2]
        self.max_width=round(max_width*self.height/48) if max_width is not None else self.base_width
        if [self.height,self.base_width]!=[48,320]:
            from paddle_resolution_adapter import install_height_pooling
            install_height_pooling()
        architecture=copy.deepcopy(config['Architecture'])
        architecture['return_all_feats']=False
        n=len(self.characters)
        architecture['Head']['out_channels_list']={'CTCLabelDecode':n,'SARLabelDecode':n+2,'NRTRLabelDecode':n+3}
        self.model=build_model(architecture)
        self.model.set_state_dict(paddle.load(str(checkpoint)))
        self.model.eval()

    def recognize(self,image):
        with self.paddle.no_grad():
            probs=self.model(self.paddle.to_tensor(self.prepare(image))).numpy()[0]
        return self.decode(probs)

    def probabilities(self,image):
        with self.paddle.no_grad():
            return self.model(self.paddle.to_tensor(self.prepare(image))).numpy()[0]

    def recognize_scored(self,image):
        with self.paddle.no_grad():
            probs=self.model(self.paddle.to_tensor(self.prepare(image))).numpy()[0]
        return self.decode_scored(probs)

    def recognize_detailed(self,image):
        with self.paddle.no_grad():
            probs=self.model(self.paddle.to_tensor(self.prepare(image))).numpy()[0]
        return self.decode_detailed(probs)


class TrocrRecognizer:
    def __init__(self,model):
        os.environ['USE_TF']='0'
        import torch
        from transformers import TrOCRProcessor,VisionEncoderDecoderModel
        from transformers.utils import logging
        logging.set_verbosity_error()
        torch.set_num_threads(4)
        self.torch=torch
        self.processor=TrOCRProcessor.from_pretrained(model,local_files_only=True)
        self.device='cuda' if torch.cuda.is_available() else 'cpu'
        self.model=VisionEncoderDecoderModel.from_pretrained(model,local_files_only=True,attn_implementation='eager').to(self.device).eval()
        # Respect the upstream TrOCR-small checkpoint's decoder setting.
        self.model.generation_config.use_cache=False

    def recognize(self,image):
        from PIL import Image
        pixels=self.processor(images=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)),return_tensors='pt').pixel_values.to(self.device)
        with self.torch.inference_mode():
            ids=self.model.generate(pixels,max_new_tokens=48,num_beams=1,use_cache=False)
        return self.processor.batch_decode(ids,skip_special_tokens=True)[0].strip()


class QwenRecognizer:
    """Bounded crop transcription baseline; no field lexicon or corrections."""
    def __init__(self,model,native_prompt=False,crop_prompt=False):
        os.environ['USE_TF']='0'
        import torch
        from transformers import AutoProcessor,AutoModelForImageTextToText
        torch.set_num_threads(4)
        self.torch=torch; self.device='cuda' if torch.cuda.is_available() else 'cpu'
        self.processor=AutoProcessor.from_pretrained(model,local_files_only=True)
        self.processor.image_processor.size={'shortest_edge':65536,'longest_edge':131072}
        self.native_prompt=native_prompt
        if native_prompt:
            self.system_prompt=(Path(model)/'system_prompt.txt').read_text()
            self.user_prompt=(Path(model)/'user_prompt.txt').read_text()
            if crop_prompt:
                self.system_prompt='You are an OCR system reading one isolated text line. Transcribe every visible character exactly, including cursive handwriting. Preserve spelling, case, accents, digits and punctuation. Treat handwriting as text, never as a signature. Return one <block label="text" box="0 0 1000 1000">transcription</block> and nothing else.'
                self.user_prompt='Read this text crop exactly.'
        self.model=AutoModelForImageTextToText.from_pretrained(model,local_files_only=True,
            dtype=torch.bfloat16 if self.device=='cuda' else torch.float32,attn_implementation='sdpa').to(self.device).eval()

    def recognize(self,image):
        from PIL import Image
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
        messages=[{'role':'user','content':[{'type':'image','image':pil},
            {'type':'text','text':'Transcribe the handwritten text in this image exactly. Preserve capitalization, accents, digits and punctuation. Output only the transcription.'}]}]
        if self.native_prompt:
            messages=[{'role':'system','content':self.system_prompt},
                {'role':'user','content':[{'type':'image','image':pil},{'type':'text','text':self.user_prompt}]}]
        inputs=self.processor.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,
            enable_thinking=False,return_dict=True,return_tensors='pt').to(self.device)
        with self.torch.inference_mode():
            ids=self.model.generate(**inputs,max_new_tokens=256 if self.native_prompt else 64,do_sample=False)
        generated=ids[:,inputs['input_ids'].shape[1]:]
        result=self.processor.batch_decode(generated,skip_special_tokens=True,clean_up_tokenization_spaces=False)[0].strip()
        if self.native_prompt:
            from html.parser import HTMLParser
            class Content(HTMLParser):
                def __init__(self): super().__init__(); self.pieces=[]
                def handle_data(self,data): self.pieces.append(data)
            parser=Content(); parser.feed(result); result=' '.join(''.join(parser.pieces).split())
        return result


class GlmOcrRecognizer:
    """Upstream region-recognition task, without field names or expected text."""
    def __init__(self,model,min_height=0):
        os.environ['USE_TF']='0'
        import torch
        from transformers import AutoProcessor,GlmOcrForConditionalGeneration
        torch.set_num_threads(4)
        self.torch=torch
        self.device='cuda' if torch.cuda.is_available() else 'cpu'
        self.min_height=min_height
        self.processor=AutoProcessor.from_pretrained(model,local_files_only=True)
        self.model=GlmOcrForConditionalGeneration.from_pretrained(model,local_files_only=True,
            dtype=torch.bfloat16 if self.device=='cuda' else torch.float32,
            attn_implementation='sdpa').to(self.device).eval()

    def recognize(self,image):
        from PIL import Image
        if self.min_height and image.shape[0]<self.min_height:
            ratio=min(self.min_height/image.shape[0],2048/image.shape[1])
            if ratio>1:
                image=cv2.resize(image,None,fx=ratio,fy=ratio,interpolation=cv2.INTER_CUBIC)
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
        messages=[{'role':'user','content':[{'type':'image','image':pil},
            {'type':'text','text':'Text Recognition:'}]}]
        inputs=self.processor.apply_chat_template(messages,tokenize=True,
            add_generation_prompt=True,return_dict=True,return_tensors='pt').to(self.device)
        with self.torch.inference_mode():
            ids=self.model.generate(**inputs,max_new_tokens=128,do_sample=False)
        generated=ids[:,inputs['input_ids'].shape[1]:]
        return self.processor.batch_decode(generated,skip_special_tokens=True,
            clean_up_tokenization_spaces=False)[0].strip()


class PaddleVlmRecognizer:
    """Official OCR region task, with native resolution preprocessing."""
    def __init__(self,model):
        os.environ['USE_TF']='0'
        import torch
        from transformers import AutoProcessor,AutoModelForImageTextToText
        torch.set_num_threads(4)
        self.torch=torch;self.device='cuda' if torch.cuda.is_available() else 'cpu'
        self.processor=AutoProcessor.from_pretrained(model,local_files_only=True)
        self.model=AutoModelForImageTextToText.from_pretrained(model,local_files_only=True,
            dtype=torch.bfloat16 if self.device=='cuda' else torch.float32,
            attn_implementation='sdpa').to(self.device).eval()

    def recognize(self,image):
        from PIL import Image
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
        messages=[{'role':'user','content':[{'type':'image','image':pil},{'type':'text','text':'OCR:'}]}]
        inputs=self.processor.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,
            return_dict=True,return_tensors='pt').to(self.device)
        with self.torch.inference_mode():ids=self.model.generate(**inputs,max_new_tokens=128,do_sample=False)
        return self.processor.batch_decode(ids[:,inputs['input_ids'].shape[1]:],skip_special_tokens=True,
            clean_up_tokenization_spaces=False)[0].strip()


class ParseqRecognizer:
    def __init__(self,model):
        import sys
        sys.path.insert(0,str(ROOT/'.tools/parseq'))
        import torch
        from strhub.models.utils import create_model
        torch.set_num_threads(4)
        self.torch=torch
        self.device='cuda' if torch.cuda.is_available() else 'cpu'
        if Path(model).is_file():
            from train_parseq_mobile_pilot import load_candidate
            self.model=load_candidate(model).to(self.device).eval()
        else:
            self.model=create_model(model,pretrained=True).to(self.device).eval()

    def recognize(self,image):
        h,w=self.model.hparams.img_size
        rgb=cv2.cvtColor(cv2.resize(image,(w,h)),cv2.COLOR_BGR2RGB)
        tensor=self.torch.from_numpy(rgb.copy()).permute(2,0,1).float()[None].to(self.device)/127.5-1
        with self.torch.inference_mode():
            probs=self.model(tensor).softmax(-1)
        labels,_=self.model.tokenizer.decode(probs)
        return labels[0].strip()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path)
    parser.add_argument('--split',default='val')
    parser.add_argument('--dataset',type=Path,default=ROOT/'dataset/prepared/ppocrv6_standardized')
    parser.add_argument('--model',default=str(ROOT/'app/src/main/assets/models/ppocrv6/recognizer.onnx'))
    parser.add_argument('--engine',choices=['paddle','paddle_dynamic','trocr','parseq','qwen','qwen_native','soma_crop','glm_ocr','pylaia','paddle_vlm'],default='paddle')
    parser.add_argument('--paddle-config',type=Path)
    parser.add_argument('--dictionary',type=Path,default=ROOT/'app/src/main/assets/models/ppocrv6/ppocrv6_dict.txt')
    parser.add_argument('--modes',nargs='+',default=['raw','tight','normalized_tight'])
    parser.add_argument('--conditions',nargs='+',default=['clean','camera','hard'])
    parser.add_argument('--limit',type=int,default=100)
    parser.add_argument('--max-width',type=int)
    parser.add_argument('--resize-mode',choices=['aspect','stretch'])
    parser.add_argument('--wordwise',action='store_true')
    parser.add_argument('--vlm-min-height',type=int,default=0)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    cv2.setNumThreads(2)
    if args.manifest:
        rows=[json.loads(x) for x in args.manifest.read_text().splitlines() if x.strip()]
        rows=[x for x in rows if x['split']==args.split and x.get('variant','clean')=='clean']
    else:
        rows=list(csv.DictReader((args.dataset/f'shared_{args.split}.csv').open()))
        for row in rows:
            row['path']=str(args.dataset/row['file_name'])
    # Stable subsampling independent of label or model result.
    rows=sorted(rows,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    if args.engine=='paddle_dynamic' and args.paddle_config is None:
        parser.error('--paddle-config is required for paddle_dynamic')
    if args.engine=='pylaia':
        from pylaia_crop_recognizer import PylaiaRecognizer
    recognizer=(PaddleDynamicRecognizer(Path(args.model),args.paddle_config,args.dictionary,max_width=args.max_width) if args.engine=='paddle_dynamic' else
                TrocrRecognizer(args.model) if args.engine=='trocr' else
                QwenRecognizer(args.model) if args.engine=='qwen' else
                QwenRecognizer(args.model,native_prompt=True) if args.engine=='qwen_native' else
                QwenRecognizer(args.model,native_prompt=True,crop_prompt=True) if args.engine=='soma_crop' else
                GlmOcrRecognizer(args.model,min_height=args.vlm_min_height) if args.engine=='glm_ocr' else
                PylaiaRecognizer(args.model) if args.engine=='pylaia' else
                PaddleVlmRecognizer(args.model) if args.engine=='paddle_vlm' else
                ParseqRecognizer(args.model) if args.engine=='parseq' else PaddleRecognizer(Path(args.model),args.dictionary,max_width=args.max_width))
    if args.resize_mode is not None: recognizer.resize_mode=args.resize_mode
    args.output.parent.mkdir(parents=True,exist_ok=True)
    predictions=[]
    for idx,row in enumerate(rows):
        image=cv2.imread(row['path'])
        if image is None:
            raise FileNotFoundError(row['path'])
        for condition in args.conditions:
            seed=augmentation_seed(row,condition)
            crop=image if condition=='clean' else augment_crop(image,np.random.default_rng(seed),1 if condition=='camera' else 1.6)
            for mode in args.modes:
                prepared=preprocess_crop(crop,mode)
                started=time.perf_counter()
                if args.wordwise:
                    from word_crop_processing import word_crops
                    predicted=' '.join(recognizer.recognize(part) for _,part in word_crops(prepared))
                else:
                    predicted=recognizer.recognize(prepared)
                elapsed=time.perf_counter()-started
                expected=row['text']
                predictions.append({'path':row['path'],'sample_id':row.get('sample_id',Path(row['path']).stem),'expected':expected,'predicted':predicted,'mode':mode,'condition':condition,
                                    'font':row.get('font','unknown'),'field':row.get('field','unknown'),
                                    'benchmark_domain':row.get('benchmark_domain'),
                                    'distance':distance(expected,predicted),'exact':expected==predicted,'seconds':elapsed})
        if (idx+1)%10==0:
            print(f'{idx+1}/{len(rows)} crops',flush=True)
    grouped=collections.defaultdict(list)
    for row in predictions:
        grouped[row['condition']+'/'+row['mode']].append(row)
    scores={}
    for name,group in grouped.items():
        scores[name]={'samples':len(group),'exact':sum(x['exact'] for x in group)/len(group),
                      'cer':sum(x['distance'] for x in group)/max(1,sum(len(x['expected']) for x in group)),
                      'mean_seconds':float(np.mean([x['seconds'] for x in group])),
                      'p95_seconds':float(np.percentile([x['seconds'] for x in group],95))}
    slices=collections.defaultdict(list)
    for row in predictions:
        scope=row.get('benchmark_domain') or ('real_handwriting' if row['font']=='real_handwriting' else 'synthetic_form1')
        slices[scope+'/'+row['condition']+'/'+row['mode']].append(row)
    slice_scores={key:{'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                      'cer':sum(r['distance'] for r in group)/max(1,sum(len(r['expected']) for r in group))}
                  for key,group in slices.items()}
    real_count=sum(r.get('font')=='real_handwriting' for r in rows)
    evaluation_kind=('Real handwritten camera-image annotation crops; NOT Form 1 end-to-end acceptance' if real_count==len(rows) and rows else
                     'Mixed real handwriting and synthetic Form 1 crops; use slice_scores, not pooled acceptance' if real_count else
                     'Synthetic crop stress test; NOT real camera or production acceptance')
    report={'engine':args.engine,'model':args.model,'max_width':args.max_width,'vlm_min_height':args.vlm_min_height,'wordwise':args.wordwise,'resize_mode':getattr(recognizer,'resize_mode',None),'input_height':getattr(recognizer,'height',None),'normalization':'exact Unicode text; no field corrections',
            'augmentation_seed_scheme':'crop-stress-v2: sample identity, independent of output directory',
            'evaluation_kind':evaluation_kind,
            'peak_process_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
            'runtime_device':'desktop CPU' if args.engine=='paddle' else recognizer.device,
            'scores':scores,'slice_scores':slice_scores,'predictions':predictions}
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__':
    main()
