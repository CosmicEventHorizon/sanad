#!/usr/bin/env python3
"""Replay all eight organizer development forms through the complete updated pipeline."""
import argparse,json,time
from pathlib import Path
import cv2
import numpy as np
from dayone_ocr import session
from form_configured_ocr import FormConfiguredOCR
from diagnose_android_pipeline import process_form,CheckboxLinearClassifier
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2'
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
FORMS=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']

def main():
    p=argparse.ArgumentParser();p.add_argument('--assets',type=Path,default=RUN/'assets');p.add_argument('--output',type=Path,default=RUN/'pipeline');p.add_argument('--camera',action='store_true');p.add_argument('--forms',nargs='+',choices=FORMS);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    truths=[json.loads(x) for x in (SOURCE/'data/processed/organizer_test/labels.jsonl').read_text().splitlines()];rows=[]
    for i,form in enumerate(FORMS,1):
        if a.forms and form not in a.forms:continue
        truth=next(r for r in truths if r['pdf_page']==i);folder=a.assets/'forms'/form;spec=json.loads((folder/'spec.json').read_text());anchors=json.loads((folder/'anchors.json').read_text())['classes'];tick=time.time()
        detector=session(a.assets/spec['pipeline']['anchor_detection']['model']);hand=session(a.assets/spec['pipeline']['handwriting_detection']['model']);reader=FormConfiguredOCR(a.assets,form)
        image=SOURCE/truth['image']
        if a.camera:
            frame=cv2.resize(cv2.imread(str(image)),(1654,2339))
            matrix=cv2.getPerspectiveTransform(np.float32([[0,0],[1653,0],[1653,2338],[0,2338]]),np.float32([[150,115],[1750,60],[1800,2500],[90,2470]]))
            frame=cv2.warpPerspective(frame,matrix,(1900,2600),borderValue=(82,96,108))
            frame=np.clip(frame.astype(np.float32)*np.linspace(.78,1.02,1900)[None,:,None],0,255).astype(np.uint8)
            frame=np.ascontiguousarray(np.rot90(frame,i%4))
            image=a.output/'camera_inputs'/f'{form}.jpg';image.parent.mkdir(exist_ok=True);cv2.imwrite(str(image),frame)
        report=process_form(image,a.output/form,detector,hand,anchors,spec,reader,cv2.imread(str(folder/'registration_template.jpg')),CheckboxLinearClassifier(a.assets/'models/checkbox_linear.json'))
        row=dict(form=form,mode=report['standardization_mode'],fields=len(report['fields']),nonblank=sum(str(f.get('value','')).strip()!='' for f in report['fields']),failures=[f['field_id'] for f in report['fields'] if f.get('failure') and f['failure'] not in ('no_handwriting_match','missing_anchor')],seconds=time.time()-tick)
        rows.append(row);reader.close();del detector,hand,reader;print(json.dumps(row),flush=True)
    result=dict(functional_passed=all(not r['failures'] for r in rows),scope='Organizer development pages only; functional test, not production accuracy or phone timings',results=rows)
    (a.output/'summary.json').write_text(json.dumps(result,indent=2));return 0 if result['functional_passed'] else 2

if __name__=='__main__':raise SystemExit(main())
