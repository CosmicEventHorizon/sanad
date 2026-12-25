"""Desktop replay of Android's classifier + shared title detector/OCR fusion.

The native phone benchmark is authoritative for latency and Android resampling.
This module contains no filenames, template coordinates, or evaluation answers.
"""
from dataclasses import replace
import json
import math
from pathlib import Path
import time

import cv2
import numpy as np

from benchmark_document_orientation import DocumentOrientation
from benchmark_mobile_ocr import PaddleRecognizer
from dayone_ocr import Classifier,session
from diagnose_android_pipeline import run_detector
from form_title_evidence import fuse,match_title,title_lines,line_witnesses


def rectify_title(source,box,maximum_side=2048,maximum_pixels=512000):
    width=box.width+max(4.,box.height*.15)*2
    height=box.height+max(3.,box.height*.15)*2
    rw=max(8,int(width));rh=max(8,int(height))
    scale=min(1.,source.shape[1]*2/rw,source.shape[0]*2/rh,
              maximum_side/max(rw,rh),math.sqrt(maximum_pixels/rw/rh))
    ow=max(8,int(rw*scale));oh=max(8,int(rh*scale))
    c,s=math.cos(box.angle),math.sin(box.angle)
    points=np.float32([[box.center_x+x*width*c-y*height*s,box.center_y+x*width*s+y*height*c]
                       for x,y in [(-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5)]])
    matrix=cv2.getPerspectiveTransform(points,np.float32([[0,0],[ow,0],[ow,oh],[0,oh]]))
    return cv2.warpPerspective(source,matrix,(ow,oh),borderValue=(255,255,255))


class TitleFormClassifier:
    def __init__(self,assets,detector_override=None):
        self.assets=Path(assets)
        self.config=json.loads((self.assets/'models/form_title_detector.json').read_text())
        self.fusion=json.loads((self.assets/'models/form_title_fusion.json').read_text())
        self.classes=json.loads((self.assets/'models/dayone/form_routing.json').read_text())['classes']
        self.orientation=DocumentOrientation(self.assets/'models/document_orientation.onnx')
        self.classifier=Classifier(self.assets/'models/dayone/forms.onnx',320)
        self.detector=session(detector_override or self.assets/self.config['model'])
        folder=self.assets/self.config['ocr_directory']
        self.reader=PaddleRecognizer(folder/'recognizer.onnx',folder/'ppocrv6_dict.txt',threads=2)

    def classify(self,image,diagnostic=None,classifier_override=None):
        started=time.monotonic()
        quarter,orientation_confidence=self.orientation.predict(image)
        oriented=np.ascontiguousarray(np.rot90(image,quarter))
        scores=self.classifier.predict_scores(oriented)
        prior=dict(zip(self.classes,map(float,scores)))
        if classifier_override is not None:
            prior=dict(classifier_override)
        title_started=time.monotonic()
        config=dict(input=dict(width=self.config['input_size']),
                    confidence_threshold=self.config['confidence_threshold'],
                    iou_threshold=self.config['iou_threshold'],
                    maximum_detections=self.config['maximum_detections'])
        detections,_,_=run_detector(oriented,self.detector,config,1)
        witnesses=[];readings=[];boxes=[]
        for index,box in enumerate(detections):
            if (time.monotonic()-title_started)*1000>=self.config['budget_ms']:
                break
            if box.height>box.width:box=replace(box,width=box.height,height=box.width,angle=box.angle+math.pi/2)
            while box.angle>math.pi/2:box=replace(box,angle=box.angle-math.pi)
            while box.angle< -math.pi/2:box=replace(box,angle=box.angle+math.pi)
            boxes.append(vars(box))
            crop=rectify_title(oriented,box,self.config['maximum_crop_side'],self.config['maximum_crop_pixels'])
            options=[]
            for turn in (0,180):
                if (time.monotonic()-title_started)*1000>=self.config['budget_ms']:
                    break
                view=crop if turn==0 else cv2.rotate(crop,cv2.ROTATE_180)
                result=[]
                for line_index,line in enumerate(title_lines(view,self.config['maximum_ocr_lines'])):
                    if diagnostic is not None:
                        diagnostic.mkdir(parents=True,exist_ok=True)
                        cv2.imwrite(str(diagnostic/f'title_{index}_{turn}_line_{line_index}.png'),line)
                    probabilities=self.reader.probabilities(line)
                    ids=probabilities.argmax(1)
                    selected=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
                    text=self.reader.decode(probabilities)
                    confidence=float(np.mean(probabilities[selected,ids[selected]])) if selected and text else 0.
                    result.append((text,confidence))
                text=' '.join(t for t,_ in result).strip()
                confidence=min((c for t,c in result if t),default=0.)
                witness=dict(text=text,detector_confidence=box.confidence,ocr_confidence=confidence)
                match=match_title(text,self.fusion)
                candidates=line_witnesses(result,box.confidence)
                options.extend(candidates)
                readings.append(dict(witness,candidate=index,rotation_degrees=turn,
                                     supported_forms=match['supported_forms'] if match else [],
                                     lines=[dict(text=t,confidence=c) for t,c in result]))
                if any((match_title(w['text'],self.fusion) or {}).get('quality',0)>=.9 and w['ocr_confidence']>=.8 for w in candidates):
                    break
            if options:
                witnesses.extend(options)
        decision=fuse(prior,witnesses,self.fusion)
        decision.update(classifier_form=max(prior,key=prior.get),classifier_scores=prior,
                        orientation_quarter_ccw=quarter,orientation_confidence=orientation_confidence,
                        title=dict(detected_titles=boxes,ocr_readings=readings,
                                   seconds=time.monotonic()-title_started,
                                   budget_exhausted=(time.monotonic()-title_started)*1000>=self.config['budget_ms']),
                        desktop_seconds=time.monotonic()-started)
        return decision
