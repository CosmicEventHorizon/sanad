"""Frozen source mobile ONNX readers, including per-crop script routing.

Model sessions are sequential; the Python pipeline uses the same reader.json,
normalization, greedy decoding and byte-BPE vocabulary as the Android adapter.
"""
import gc
import unicodedata
import json
import math
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps


def session(path):
    options=ort.SessionOptions()
    options.intra_op_num_threads=2;options.inter_op_num_threads=1
    options.enable_cpu_mem_arena=False;options.enable_mem_pattern=False
    options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    return ort.InferenceSession(str(path),sess_options=options,providers=['CPUExecutionProvider'])

class Classifier:
    def __init__(self, path, size): self.session=session(path);self.size=size
    def predict(self, crop):
        probability=self.predict_scores(crop)
        index=int(probability.argmax());return index,float(probability[index])
    def predict_scores(self, crop):
        image=Image.fromarray(cv2.cvtColor(crop,cv2.COLOR_BGR2RGB))
        image=ImageOps.pad(image,(self.size,self.size),method=Image.Resampling.BILINEAR,color='white')
        pixels=np.asarray(image,dtype=np.float32)/255
        pixels=(pixels-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
        logits=self.session.run(None,{self.session.get_inputs()[0].name:pixels.transpose(2,0,1)[None]})[0].reshape(-1)
        probability=np.exp(logits-logits.max());probability/=probability.sum()
        return probability

class DayOneOCR:
    def __init__(self, assets, pack=None, script_override='auto'):
        self.assets=Path(assets)
        self.pack=Path(pack) if pack else Path(__file__).resolve().parents[1]/'model_packs/dayone'
        self.route=None;self.encoder=None;self.decoder=None;self.cache={}
        self.script_override=script_override
        base=list(range(33,127))+list(range(161,173))+list(range(174,256))
        characters=base.copy();extra=0
        for byte in range(256):
            if byte not in base:base.append(byte);characters.append(256+extra);extra+=1
        self.byte_decoder={chr(c):b for c,b in zip(characters,base)}

    def close(self):
        self.encoder=None;self.decoder=None;self.route=None;gc.collect()

    def _load(self, route):
        if self.route==route:return
        self.close()
        self.config=json.loads((self.pack/route/'reader.json').read_text())
        self.encoder=session(self.pack/route/self.config['encoder'])
        self.decoder=session(self.pack/route/self.config['decoder'])
        self.route=route

    def recognize(self, crop, directory, deadline=None):
        route=directory.rsplit('/',1)[-1];self._load(route);config=self.config
        image=Image.fromarray(cv2.cvtColor(crop,cv2.COLOR_BGR2RGB))
        width,height=config['width'],config['height'];processor=config['processor']
        if processor['image_processor_type']=='NougatImageProcessor':
            gray=np.asarray(image.convert('L'),np.float32)
            if gray.max()>gray.min():
                mask=(gray-gray.min())/(gray.max()-gray.min())*255<200
                y,x=np.where(mask)
                if len(x):image=image.crop((int(x.min()),int(y.min()),int(x.max())+1,int(y.max())+1))
            image=ImageOps.contain(image,(width,height),Image.Resampling.BILINEAR)
            padded=Image.new('RGB',(width,height),'black');padded.paste(image,((width-image.width)//2,(height-image.height)//2));image=padded
        elif processor.get('sanad_fit'):
            image=ImageOps.pad(image,(width,height),method=Image.Resampling.BILINEAR,color='white')
        else:image=image.resize((width,height),Image.Resampling.BILINEAR)
        # Source reader profiles do not enable edge trimming. Refuse to silently
        # run an incompatible profile if that changes.
        if config.get('strip_edge_rules'):raise ValueError('Edge-rule profile needs explicit parity implementation')
        array=np.asarray(image,dtype=np.float32)/255
        pixels=((array-np.array(processor['image_mean'],np.float32))/np.array(processor['image_std'],np.float32)).transpose(2,0,1)[None]
        hidden=self.encoder.run(None,{'pixels':pixels})[0]
        ids=np.array([[config['start_id']]],np.int64);tokens=[];logp=0.;ended=False
        for _ in range(config['max_new_tokens']):
            if deadline is not None and time.monotonic()>=deadline:break
            logits=self.decoder.run(None,{'ids':ids,'hidden':hidden})[0].reshape(-1)
            token=int(logits.argmax());tokens.append(token)
            logp-=math.log(float(np.exp(logits-logits[token]).sum()))
            if token==config['eos_id']:ended=True;break
            ids=np.concatenate([ids,np.array([[token]],np.int64)],axis=1)
        special=set(config['special_ids']);pieces=[config['pieces'][i] for i in tokens if i not in special]
        raw=bytearray()
        for piece in pieces:
            for character in piece:
                if character in self.byte_decoder:raw.append(self.byte_decoder[character])
                else:raw.extend(character.encode('utf-8'))
        text=raw.decode('utf-8',errors='replace').strip();confidence=math.exp(logp/max(1,len(tokens)))
        if not ended or not any(c.isalnum() for c in text) or any(x in text for x in ['##','[MISSING_PAGE','![','***','\ufffd']):confidence=min(.3,confidence)
        return dict(text=text,confidence=confidence,tokens=tokens,pieces=pieces,route=route,completed=ended,ocr_input=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2BGR))

    def prepare_fields(self, source, anchors, matches, padding):
        from diagnose_android_pipeline import rectify_detection
        fields=[a for a in anchors if a['field_type'] in {'text','numeric','number'} and a['field_id'] in matches]
        routes={}
        marks={}
        for field in fields:
            key=field['field_id'];route=field.get('ocr_route','auto')
            if route=='auto':
                from handwritten_marks import recognize_mark
                crop,_=rectify_detection(source,matches[key],padding)
                mark=recognize_mark(crop)
                if mark is not None:
                    marks[key]=dict(text=mark[0],confidence=mark[1],route='symbol',tokens=[],pieces=[],ocr_input=crop)
                    routes[key]=[];continue
            if route!='auto':routes[key]=[route];continue
            if self.script_override!='auto':routes[key]=[self.script_override];continue
            crop,_=rectify_detection(source,matches[key],padding)
            routes[key]=['latin','arabic']
        gc.collect();self.cache=marks
        self.numerical_script='latin'
        attempted=set();script_scores={}
        for route in ['latin','arabic','numeric','date']:
            if route=='numeric':
                from form_configured_ocr import is_arabic_letter
                readable=[r for r in self.cache.values() if r['confidence']>=.5 and r.get('route')!='symbol' and sum(c.isalpha() for c in r['text'])>=3]
                arabic=sum(sum(is_arabic_letter(c) for c in r['text']) for r in readable)
                latin=sum(sum(c.isalpha() and not is_arabic_letter(c) for c in r['text']) for r in readable)
                self.numerical_script='arabic' if arabic>latin else 'latin'
            for field in fields:
                key=field['field_id']
                if route not in routes[key] or (key,route) in attempted:continue
                attempted.add((key,route))
                crop,_=rectify_detection(source,matches[key],padding)
                from ocr_text_lines import split_text_lines
                lines=split_text_lines(crop) if route in ('latin','arabic') else [crop]
                readings=[self.recognize_for_field(line,route,field) for line in lines]
                result=dict(readings[0],text=' '.join(r['text'] for r in readings).strip(),confidence=min(r['confidence'] for r in readings))
                if self.script_override=='auto' and result['confidence']<=.3 and route in ['latin','arabic']:routes[key]=['latin','arabic']
                letters=[c for c in result['text'] if c.isalpha()]
                if letters and route in ('latin','arabic'):
                    from form_configured_ocr import is_arabic_letter
                    purity=sum((is_arabic_letter(c) if route=='arabic' else 'LATIN' in unicodedata.name(c,'')) for c in letters)/len(letters)
                    result['confidence']*=purity**2
                if route in ('latin','arabic'):script_scores.setdefault(key,[]).append(result['confidence'])
                previous=self.cache.get(key)
                if previous is None or result['confidence']>previous['confidence']:self.cache[key]=result
        for key,result in self.cache.items():
            result['routes_tried']=routes[key]
            scores=sorted(script_scores.get(key,[]),reverse=True)
            if len(scores)>1 and scores[0]-scores[1]<.15:
                result['script_confidence_before_clamp']=result['confidence']
                result['confidence']=min(.5,result['confidence'])
        self.close()

    def recognize_routed(self, crop, anchor):return dict(self.cache[anchor['field_id']])

    def recognize_for_field(self, crop, route, anchor):
        return self.recognize(crop,route)

    def finalize_report(self,report,anchors):
        from dayone_field_parsing import apply_parsing
        return apply_parsing(report,anchors)
