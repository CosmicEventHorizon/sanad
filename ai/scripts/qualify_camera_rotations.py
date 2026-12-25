#!/usr/bin/env python3
"""Evaluation-only orientation/upstream equivalence on all four camera rotations."""
import argparse,gc,json,os,time
from pathlib import Path
import cv2,numpy as np
from camera_audit_trace import android_load
from benchmark_document_orientation import DocumentOrientation
from dayone_ocr import Classifier,session
from form_configured_ocr import FormConfiguredOCR
import diagnose_android_pipeline as pipeline
ROOT=Path(__file__).resolve().parents[2]

class CropOnly(FormConfiguredOCR):
    def recognize_for_field(self,crop,route,anchor):
        return dict(text='',confidence=0.,route='upstream_only',tokens=[],pieces=[],ocr_input=crop.copy())

def family(form):
    if form in ['MotherEarlyPP','MotherLatePP']:return 'MotherPP'
    if form in ['NeonateEarlyPN','NeonateLatePN']:return 'NeonatePN'
    return form

def main():
    p=argparse.ArgumentParser();p.add_argument('--assets',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1';cv2.setNumThreads(2);a.output.mkdir(parents=True,exist_ok=False)
    classes=json.loads((a.assets/'models/dayone/form_routing.json').read_text())['classes']
    source=ROOT/'ai/runs/real-camera-diagnosis';inputs=json.loads((source/'input-manifest.json').read_text());routes=json.loads((source/'routing.json').read_text())
    orientation=DocumentOrientation(a.assets/'models/document_orientation.onnx');classifier=Classifier(a.assets/'models/dayone/forms.onnx',320)
    rows=[];started=time.time()
    for item,expected in zip(inputs,routes):
        image=android_load(ROOT/item['local'])
        for turn in range(4):
            rotated=np.ascontiguousarray(np.rot90(image,turn));quarter,score=orientation.predict(rotated)
            index,confidence=classifier.predict(np.ascontiguousarray(np.rot90(rotated,quarter)));form=classes[index]
            folder=a.output/expected['expected']/str(turn);folder.mkdir(parents=True)
            input_path=folder/'input.png';cv2.imwrite(str(input_path),rotated,[cv2.IMWRITE_PNG_COMPRESSION,1])
            spec=json.loads((a.assets/f'forms/{form}/spec.json').read_text());anchors=json.loads((a.assets/spec['anchors']).read_text())['classes']
            detector=session(a.assets/spec['pipeline']['anchor_detection']['model']);hand=session(a.assets/spec['pipeline']['handwriting_detection']['model']);ocr=CropOnly(a.assets,form)
            try:
                report=pipeline.process_form(input_path,folder,detector,hand,anchors,spec,ocr,cv2.imread(str(a.assets/spec['registration_template'])),pipeline.CheckboxLinearClassifier(a.assets/spec['pipeline']['checkbox_recognition']['model']))
            finally:ocr.close();del detector,hand,ocr;gc.collect()
            row=dict(form=expected['expected'],turn_ccw=turn,orientation_ccw=quarter,orientation_correct=(turn+quarter)%4==0,
                     routed_form=form,classification_family_correct=family(form)==family(expected['expected']),labels=report['accepted_anchor_count'],
                     matched_text=report['matched_text_field_count'],standardization=report['standardization_mode'])
            input_path.unlink();rows.append(row);print(json.dumps(row),flush=True)
            (a.output/'progress.json').write_text(json.dumps(rows,indent=2))
    passed=all(r['orientation_correct'] and r['classification_family_correct'] and r['standardization'] in ['anchor_homography','template_homography'] for r in rows)
    for form in {r['form'] for r in rows}:
        group=[r for r in rows if r['form']==form]
        passed=passed and max(r['labels'] for r in group)-min(r['labels'] for r in group)<=2
        passed=passed and max(r['matched_text'] for r in group)-min(r['matched_text'] for r in group)<=2
    result=dict(passed=passed,rows=rows,seconds=time.time()-started,scope='Evaluation-only rotation and upstream equivalence; neural OCR disabled; never training data')
    (a.output/'qualification.json').write_text(json.dumps(result,indent=2));print(json.dumps(dict(passed=passed,samples=len(rows))),flush=True)
    return 0 if passed else 2

if __name__=='__main__':raise SystemExit(main())
