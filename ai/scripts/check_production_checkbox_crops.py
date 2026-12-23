#!/usr/bin/env python3
"""Score actual pipeline checkbox crops against separate organizer vector labels."""
import json
from collections import Counter
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2'
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
FORMS=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']
def main():
    truths=[json.loads(x) for x in (SOURCE/'data/processed/organizer_test/labels.jsonl').read_text().splitlines()]
    opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
    threshold=json.loads((RUN/'assets/models/checkbox_linear.json').read_text())['threshold']
    model=ort.InferenceSession(str(RUN/'checkbox/checkbox.onnx'),sess_options=opts,providers=['CPUExecutionProvider']);results=[]
    bundles=json.loads((ROOT/'ai/model_packs/dayone_port.json').read_text())['forms']
    for i,form in enumerate(FORMS,1):
        truth=next(r for r in truths if r['pdf_page']==i);expected=[]
        for key,field in truth['fields'].items():
            if field.get('kind')=='checkbox' and field.get('value') is not None:expected.append(dict(bbox=field['bbox'],checked=bool(field['value'])))
            if field.get('kind')=='choice':expected.extend(field.get('components',[]))
        legacy=json.loads((ROOT/f'ai/runs/schema-migration/source-assets/{bundles[i-1]["form_id"]}/anchors.json').read_text())['classes']
        current={a['field_id']:a for a in json.loads((RUN/f'assets/forms/{form}/anchors.json').read_text())['classes']}
        pipeline=json.loads(next((RUN/'pipeline'/form).rglob('pipeline.json')).read_text());folder=RUN/'pipeline'/form
        for f in pipeline['fields']:
            crops=[f] if f['type']=='boolean' else f.get('options',[])
            for crop in crops:
                if not crop.get('crop_path') or 'crop_corners' not in crop:continue
                anchor=current[f['field_id']]
                region=next((o['relative_crop'] for o in anchor.get('options',[]) if o['id']==crop.get('id')),anchor['relative_crop'])
                expected_value=None
                for original in legacy:
                    if original['class_id']!=anchor['class_id']:continue
                    field=truth['fields'].get(original.get('source_key',original['field_id']),{})
                    if not field.get('score_eligible'):continue
                    value=field.get('value')
                    if original['field_type']=='boolean' and np.allclose(region,original['relative_crop'],atol=1e-4):expected_value=bool(value)
                    for option in original.get('options',[]):
                        if option.get('handwriting_presence') or not np.allclose(region,option['relative_crop'],atol=1e-4):continue
                        values=value if isinstance(value,list) else [value]
                        expected_value=option['id'].casefold() in [str(v).casefold() for v in values]
                if expected_value is None:continue
                nearest=dict(checked=expected_value);distance=0.
                image=cv2.imread(str(folder/crop['crop_path']));tensor=(cv2.resize(image,(32,32)).astype(np.float32).transpose(2,0,1)[None]/127.5-1)
                candidate=float(model.run(None,{model.get_inputs()[0].name:tensor})[0].flat[0])>=0
                old=crop.get('checkbox_probability',0)>=threshold
                results.append(dict(form=form,field=f['field_id'],option=crop.get('id'),expected=nearest['checked'],old=old,candidate=candidate,crop=str(folder/crop['crop_path']),distance=distance))
    summary=dict(samples=len(results),old_correct=sum(r['old']==r['expected'] for r in results),candidate_correct=sum(r['candidate']==r['expected'] for r in results),results=results,scope='Actual OCR pipeline checkbox inputs on independent organizer development forms; matched original detector channels and checkbox crops, not Drive testdata')
    (RUN/'checkbox/production_crop_check.json').write_text(json.dumps(summary,indent=2));print(json.dumps({k:v for k,v in summary.items() if k!='results'},indent=2))
if __name__=='__main__':main()
