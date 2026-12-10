#!/usr/bin/env python3
"""Score raw camera captures through production preprocessing and every model.

Capture matrices/labels are never passed to inference. Missing handwriting,
labels, bad crops, and page failures stay in the exact-field denominator.
"""
import argparse
import collections
import json
import time
import hashlib
from pathlib import Path

import cv2
import onnxruntime as ort
from benchmark_mobile_ocr import distance
from diagnose_android_pipeline import CheckboxLinearClassifier,PpOcrV6,process_form,write_html
from prepare_camera_pipeline_crops import FIELD_MAP


def session(path):
    options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
    return ort.InferenceSession(str(path),sess_options=options,providers=['CPUExecutionProvider'])


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--assets',type=Path,required=True)
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--split',default='val')
    p.add_argument('--limit',type=int)
    p.add_argument('--pages',nargs='+',help='Named regression cases; results are scoped to this subset.')
    p.add_argument('--resume',action='store_true')
    args=p.parse_args(); cv2.setNumThreads(2)
    if args.output.exists() and not args.resume: raise SystemExit(f'Refusing to overwrite {args.output}')
    args.output.mkdir(parents=True,exist_ok=True)
    spec=json.loads((args.assets/'forms/pregnancy_monitoring/spec.json').read_text())
    evidence_paths=[args.dataset/'annotations.jsonl',args.assets/'forms/pregnancy_monitoring/spec.json',
                    args.assets/spec['anchors'],args.assets/spec['pipeline']['anchor_detection']['model'],
                    args.assets/spec['pipeline']['handwriting_detection']['model'],
                    Path(__file__).with_name('robust_crop_processing.py'),Path(__file__).with_name('diagnose_android_pipeline.py'),
                    Path(__file__).with_name('document_standardization.py'),Path(__file__).with_name('checkbox_alignment.py'),Path(__file__),
                    args.assets/spec['pipeline']['checkbox_recognition']['model'],args.assets/spec['registration_template']]
    for kind in ['handwriting_recognition','numeric_recognition']:
        directory=args.assets/spec['pipeline'][kind]['model_directory']
        evidence_paths.extend([directory/'recognizer.onnx',directory/'input_configuration.json',directory/'ppocrv6_dict.txt'])
    provenance={str(path.resolve()):hashlib.sha256(path.read_bytes()).hexdigest() for path in evidence_paths}
    provenance_path=args.output/'input_provenance.json'
    if args.resume:
        if not provenance_path.exists() or json.loads(provenance_path.read_text())!=provenance:
            raise SystemExit('Cannot resume: inference code, data, or candidate assets changed.')
    else: provenance_path.write_text(json.dumps(provenance,indent=2)+'\n')
    anchors=json.loads((args.assets/spec['anchors']).read_text())['classes']
    anchor_model=session(args.assets/spec['pipeline']['anchor_detection']['model'])
    handwriting_model=session(args.assets/spec['pipeline']['handwriting_detection']['model'])
    recognizer=PpOcrV6(args.assets)
    template=cv2.imread(str(args.assets/spec['registration_template']))
    if template is None: raise FileNotFoundError(spec['registration_template'])
    classifier=CheckboxLinearClassifier(args.assets/spec['pipeline']['checkbox_recognition']['model'])
    records=[json.loads(x) for x in (args.dataset/'annotations.jsonl').read_text().splitlines()]
    records=[x for x in records if x['split']==args.split]
    if args.pages:records=[x for x in records if x['name'] in set(args.pages)]
    if args.limit: records=records[:args.limit]
    reports=[]; fields=[]; pages=[]; started=time.time()
    for index,record in enumerate(records):
        raw=Path(record['raw']); before=time.time(); failure=None
        try:
            saved=args.output/raw.stem/'pipeline.json'
            if args.resume and saved.exists():
                report=json.loads(saved.read_text())
            else:
                report=process_form(raw,args.output,anchor_model,handwriting_model,anchors,spec,recognizer,template,classifier)
            reports.append(report)
        except Exception as error:
            failure=repr(error); report={'fields':[]}
        predicted={r['field_id']:r for r in report['fields']}
        page_fields=[]
        labels=([{'field':key,'text':value['value'],'kind':value['kind']} for key,value in record['expectations'].items()]
                if record.get('expectations') is not None else
                [{**label,'text':label.get('semantic_value',label['text']),'kind':'presence' if label.get('consumption')=='presence_only' else 'text'} for label in record['handwriting']])
        for label in labels:
            field=FIELD_MAP.get(label['field'],label['field'])
            if field=='coverage_mode': field='facility_mobility'
            item=predicted.get(field,{})
            value=str(item.get('value','')); expected=label['text']
            if label.get('kind')=='checkbox_group':
                value=','.join(sorted(filter(None,value.split(',')))); expected=','.join(sorted(filter(None,expected.split(','))))
            item={'page':record['name'],'field':field,'expected':expected,'predicted':value,
                  'exact':value==expected,'distance':distance(expected,value),'font':record['font'],
                  'kind':label.get('kind','text'),
                  'partial':record['partial'],'failure':failure or item.get('failure'),
                  'crop_path':item.get('crop_path')}
            fields.append(item); page_fields.append(item)
        pages.append({'page':record['name'],'partial':record['partial'],'exact':all(r['exact'] for r in page_fields),
                      'fields':len(page_fields),'seconds':time.time()-before,'failure':failure})
        (args.output/'progress.json').write_text(json.dumps({'completed_pages':len(pages),'total_pages':len(records),
            'exact_fields':sum(r['exact'] for r in fields),'expected_fields':len(fields),
            'complete':len(pages)==len(records)},indent=2)+'\n')
        if (index+1)%10==0: print(f'{index+1}/{len(records)} raw camera pages',flush=True)
    scores={}
    for name,selected in [('all',fields),('full',[r for r in fields if not r['partial']]),('partial',[r for r in fields if r['partial']])]:
        ps=[r for r in pages if name=='all' or r['partial']==(name=='partial')]
        scores[name]={'fields':len(selected),'exact_fields':sum(r['exact'] for r in selected),
                      'field_accuracy':sum(r['exact'] for r in selected)/max(1,len(selected)),
                      'cer':sum(r['distance'] for r in selected)/max(1,sum(len(r['expected']) for r in selected)),
                      'pages':len(ps),'exact_pages':sum(r['exact'] for r in ps),
                      'page_accuracy':sum(r['exact'] for r in ps)/max(1,len(ps)),
                      'page_failures':sum(r['failure'] is not None for r in ps)}
    categories={}
    for kind in sorted({r['kind'] for r in fields}):
        group=[r for r in fields if r['kind']==kind]
        categories[kind]={'fields':len(group),'exact_fields':sum(r['exact'] for r in group),
                          'exact':sum(r['exact'] for r in group)/max(1,len(group)),
                          'character_errors':sum(r['distance'] for r in group),
                          'expected_characters':sum(len(r['expected']) for r in group),
                          'cer':sum(r['distance'] for r in group)/max(1,sum(len(r['expected']) for r in group))}
    result={'kind':'Synthetic raw Form 1 camera photos through the full inference pipeline',
            'selected_regression_pages':args.pages,
            'expected_field_categories':categories,
            'real_camera_acceptance':False,'inference_receives_ground_truth':False,
            'missing_fields_stay_in_denominator':True,'assets':str(args.assets.resolve()),
            'scores':scores,'fields':fields,'pages':pages,'elapsed_seconds':time.time()-started}
    (args.output/'evaluation.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    write_html(args.output,reports)
    print(json.dumps({k:v for k,v in result.items() if k not in {'fields','pages'}},indent=2),flush=True)


if __name__=='__main__': main()
