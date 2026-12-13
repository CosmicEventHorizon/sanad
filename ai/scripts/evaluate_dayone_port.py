#!/usr/bin/env python3
"""Exercise the migrated production stages on organizer development pages.

References are source PDF-vector annotations, not independently adjudicated.
Only real OCR and checkbox inputs appear in the HTML crop report.
"""
import argparse
from collections import Counter
import datetime
import html
import json
from pathlib import Path
import re
import shutil
import time
import unicodedata

import cv2
import numpy as np
from dayone_ocr import Classifier, DayOneOCR, session
from diagnose_android_pipeline import CheckboxLinearClassifier, load_image, process_form, write_html
from dayone_field_parsing import apply_parsing

ROOT=Path(__file__).resolve().parents[2]

def normalized(value):
    if value is None:return ''
    text=unicodedata.normalize('NFKD',str(value)).casefold()
    return ''.join(c for c in text if c.isalnum() and not unicodedata.combining(c))

def canonical(value, kind, schema_type):
    if kind=='checkbox':return str(value).lower() in ['true','1']
    if kind=='choice':return sorted(normalized(v) for v in (value if isinstance(value,list) else str(value or '').split(',')) if str(v))
    if value is None or str(value).strip()=='':return ''
    if schema_type in ['integer','double']:
        try:return float(str(value).strip().replace(',','.'))
        except ValueError:return normalized(value)
    if schema_type=='date':
        for format in ['%Y-%m-%d','%d/%m/%Y','%d-%m-%Y','%d.%m.%Y']:
            try:return datetime.datetime.strptime(str(value).strip(),format).date().isoformat()
            except ValueError:pass
    return normalized(value)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon'))
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/dayone_port')
    parser.add_argument('--limit-per-form',type=int,default=1)
    parser.add_argument('--forms',type=int,nargs='+',default=list(range(1,9)))
    parser.add_argument('--reuse',action='store_true')
    parser.add_argument('--cohort',choices=['organizer','synthetic_arabic','camera'],default='organizer')
    parser.add_argument('--script',choices=['auto','latin','arabic'],default='auto')
    parser.add_argument('--pages',type=int,nargs='+')
    parser.add_argument('--configured-ocr',action='store_true',help='Use the per-form Android FormOcrConfig readers.')
    args=parser.parse_args();output=args.output;output.mkdir(parents=True,exist_ok=True)
    assets=ROOT/'app/src/main/assets';port=json.loads((ROOT/'ai/model_packs/dayone_port.json').read_text())
    truths=[json.loads(line) for line in (args.source/'data/processed/organizer_test/labels.jsonl').read_text().splitlines()]
    if args.cohort=='synthetic_arabic':
        truths=[]
        for bundle in port['forms']:
            records=[json.loads(line) for line in (args.source/f'data/forms/{bundle["source_form"]}/annotations.jsonl').read_text().splitlines()]
            selected=[r for r in records if r['language']=='ar' and r['split']=='synthetic_test' and r['profile']=='clean'][:args.limit_per_form]
            for i,record in enumerate(selected):
                truths.append(dict(image=f'data/forms/{bundle["source_form"]}/images/{record["image_filename"]}',form_id=bundle['source_form'],pdf_page=bundle['number']+i*8,fields={k:dict(v,value=v.get('canonical_value'),raw_text=v['rendered_text'],score_eligible=True) for k,v in record['fields'].items()}))
    reports=[];results=[];seen=Counter();started=time.time()
    for truth in sorted(truths,key=lambda t:t['pdf_page']):
        if args.pages and truth['pdf_page'] not in args.pages:continue
        bundle=next(b for b in port['forms'] if b['source_form']==truth['form_id'])
        if bundle['number'] not in args.forms or seen[truth['form_id']]>=args.limit_per_form:continue
        seen[truth['form_id']]+=1;form_id=bundle['form_id'];folder=assets/'forms'/form_id
        spec=json.loads((folder/'spec.json').read_text());anchors=json.loads((folder/'anchors.json').read_text())['classes']
        image=args.source/truth['image'];source_image=load_image(image)
        if args.cohort=='camera':
            image=output/'camera_inputs'/image.name;image.parent.mkdir(exist_ok=True)
            frame=cv2.resize(source_image,(1654,2339),interpolation=cv2.INTER_AREA)
            number=bundle['number']
            if number%2==0:
                # All writing remains visible, while page borders are clipped.
                frame=frame[65:-60,45:-40]
            else:
                start=cv2.UMat(np.float32([[0,0],[1653,0],[1653,2338],[0,2338]])).get()
                destination=np.float32([[150,115],[1750,60],[1800,2500],[90,2470]])
                frame=cv2.warpPerspective(frame,cv2.getPerspectiveTransform(start,destination),(1900,2600),borderValue=(82,96,108))
            gradient=np.linspace(.78,1.02,frame.shape[1],dtype=np.float32)[None,:,None]
            frame=np.clip(frame.astype(np.float32)*gradient,0,255).astype(np.uint8)
            frame=np.ascontiguousarray(np.rot90(frame,number%4))
            cv2.imwrite(str(image),frame)
            source_image=load_image(image)
        tick=time.time()
        from benchmark_document_orientation import DocumentOrientation
        orientation=DocumentOrientation(assets/'models/document_orientation.onnx')
        quarter,_=orientation.predict(source_image);del orientation
        classifier_image=np.ascontiguousarray(np.rot90(source_image,quarter))
        classifier=Classifier(assets/'models/dayone/forms.onnx',320)
        prediction,pconfidence=classifier.predict(classifier_image);del classifier
        predicted_form=port['forms'][prediction]['form_id']
        page_output=output/form_id;page_output.mkdir(exist_ok=True)
        existing=page_output/image.stem/'pipeline.json'
        if args.reuse and existing.exists():report=json.loads(existing.read_text())
        else:
            anchor_session=session(assets/spec['pipeline']['anchor_detection']['model'])
            handwriting_session=session(assets/spec['pipeline']['handwriting_detection']['model'])
            if args.configured_ocr:
                from form_configured_ocr import FormConfiguredOCR
                recognizer=FormConfiguredOCR(assets,form_id,script_override=args.script)
            else:recognizer=DayOneOCR(assets,script_override=args.script)
            report=process_form(image,page_output,anchor_session,handwriting_session,anchors,spec,recognizer,cv2.imread(str(folder/'registration_template.jpg')),CheckboxLinearClassifier(assets/'models/checkbox_linear.json'))
            report['measured_pipeline_seconds']=time.time()-tick
            recognizer.close();del anchor_session,handwriting_session,recognizer
        report=apply_parsing(report,anchors)
        existing.write_text(json.dumps(report,indent=2,ensure_ascii=False))
        report['form_id']=form_id;reports.append(report)
        # Bundle inference is explicit here to measure every form even when the
        # automatic classifier is wrong. Wrong routing is reported separately.
        by_id={f['field_id']:f for f in report['fields']};items=[]
        original=json.loads((args.source/f'vision_pipeline/mobile_install_all_forms/forms_config/{truth["form_id"]}/spec.json').read_text())
        for anchor in anchors:
            key=anchor.get('source_key')
            if key is None:continue
            expected=truth['fields'].get(key,{})
            if not expected.get('score_eligible') or expected['kind']=='printed':continue
            result=by_id.get(anchor['field_id'],{});value=result.get('value','');wanted=expected.get('value')
            if bundle['number']==1 and expected['kind']=='choice':
                alias={'HEART_DISEASE':'cardiopathy'}
                if isinstance(wanted,list):wanted=[alias.get(str(x),str(x).lower()) for x in wanted]
                elif wanted is not None:wanted=alias.get(str(wanted),str(wanted).lower())
            kind=expected['kind'];schema_type=original['bindings'][key]['schema']['type']
            exact=canonical(value,kind,schema_type)==canonical(wanted,kind,schema_type)
            raw_exact=(str(result.get('raw_text',value) or '')==str(expected.get('raw_text',wanted) or '')) if kind=='text' else exact
            items.append(dict(field_id=anchor['field_id'],expected=wanted,predicted=value,raw_text=result.get('raw_text',value),raw_exact=raw_exact,normalized_correct=exact,kind=kind,nonblank=wanted is not None and wanted not in ['',[]],ocr_route=result.get('ocr_route'),routes_tried=result.get('routes_tried'),failure=result.get('failure')))
        row=dict(form_id=form_id,pdf_page=truth['pdf_page'],image=str(image),predicted_form=predicted_form,classification_correct=predicted_form==form_id,classification_confidence=pconfidence,seconds=report.get('measured_pipeline_seconds'),cache_reused=args.reuse,standardization_mode=report['standardization_mode'],fields=len(items),correct=sum(i['normalized_correct'] for i in items),raw_exact=sum(i['raw_exact'] for i in items),nonblank_text=sum(i['kind']=='text' and i['nonblank'] for i in items),nonblank_text_correct=sum(i['normalized_correct'] and i['kind']=='text' and i['nonblank'] for i in items),details=items)
        results.append(row)
        shutil.copyfile(image,page_output/('example'+image.suffix))
        (page_output/'evaluation.json').write_text(json.dumps(row,indent=2,ensure_ascii=False))
        summary=dict(scope='Migrated desktop ONNX pipeline; organizer development pages, not phone runtime or a sealed test. Per-form templates supplied; automatic classification reported separately.',pages=len(results),fields=sum(r['fields'] for r in results),correct=sum(r['correct'] for r in results),classification_correct=sum(r['classification_correct'] for r in results),elapsed_seconds=time.time()-started,results=results)
        (output/'evaluation.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False))
        print(json.dumps({k:v for k,v in row.items() if k!='details'}),flush=True)
    cards=[]
    for row in results:
        errors=[d for d in row['details'] if not d['normalized_correct']]
        cards.append(f'<h2>{html.escape(row["form_id"])}</h2><p>{row["correct"]}/{row["fields"]} normalized fields correct; {row["nonblank_text_correct"]}/{row["nonblank_text"]} nonblank text. Classifier: {html.escape(row["predicted_form"])}</p><ul>'+''.join(f'<li>{html.escape(d["field_id"])}: expected {html.escape(str(d["expected"]))}; read {html.escape(str(d["predicted"]))}</li>' for d in errors)+'</ul>')
        # Link the existing pipeline report; its gallery contains model input crops.
        page_output=output/row['form_id']
        report=json.loads((page_output/Path(row['image']).stem/'pipeline.json').read_text())
        write_html(page_output,[report])
        cards.append(f'<p><a href="{row["form_id"]}/index.html">Actual OCR and checkbox input crops</a></p>')
    (output/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Sanad eight-form migration</title><style>body{font:16px sans-serif;max-width:1100px;margin:30px auto}</style><h1>Eight-form migration validation</h1><p>Case/accent/spacing normalization, numeric parsing and DMY date parsing are counted separately from raw exact strings. No expected-answer corrections. These are organizer development examples, not a production accuracy claim.</p>'+''.join(cards))

if __name__=='__main__':main()
