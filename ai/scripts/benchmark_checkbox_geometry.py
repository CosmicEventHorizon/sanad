#!/usr/bin/env python3
"""Isolate checkbox crop geometry on already registered validation pages."""
import argparse
import collections
import json
from dataclasses import replace
from pathlib import Path
import cv2
from diagnose_android_pipeline import CheckboxLinearClassifier,Detection,canonical_anchor_geometry,rectify,local_corners,load_image
from checkbox_alignment import checkbox_translation


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--pages',type=Path,required=True)
    p.add_argument('--baseline',type=Path,required=True)
    p.add_argument('--assets',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--raw',action='store_true')
    p.add_argument('--align',action='store_true')
    p.add_argument('--source-cache',type=Path)
    p.add_argument('--refine-registration',action='store_true')
    args=p.parse_args(); cv2.setNumThreads(1); args.output.mkdir(parents=True,exist_ok=True)
    spec=json.loads((args.assets/'forms/pregnancy_monitoring/spec.json').read_text())
    anchors=json.loads((args.assets/spec['anchors']).read_text())['classes']
    classifier=CheckboxLinearClassifier(args.assets/spec['pipeline']['checkbox_recognition']['model'])
    template=cv2.imread(str(args.assets/spec['registration_template']))
    if args.raw:
        import numpy as np
        from benchmark_document_orientation import DocumentOrientation
        from document_standardization import register_from_template
        orientation=DocumentOrientation(args.assets/'models/document_orientation.onnx')
    records=[json.loads(x) for x in (args.pages/'annotations.jsonl').read_text().splitlines()]
    rows=[]
    for record in records:
        report=json.loads((args.baseline/record['name']/'pipeline.json').read_text())
        observed={item['class_id']:Detection(**item) for item in report['anchors']}
        if report['standardization_mode']=='template_homography':
            for anchor in anchors:
                if anchor['class_id'] not in observed:
                    x1,y1,x2,y2=anchor['canonical_anchor']
                    observed[anchor['class_id']]=Detection((x1+x2)*1654/2,(y1+y2)*2339/2,(x2-x1)*1654,(y2-y1)*2339,0.,.5,anchor['class_id'])
        canonical=canonical_anchor_geometry(observed,anchors)
        source=cv2.imread(str(args.pages/'handwriting/images'/record['split']/(record['name']+'.jpg')))
        if args.raw:
            cached=args.source_cache/(record['name']+'.png') if args.source_cache else None
            if cached and cached.exists(): source=cv2.imread(str(cached))
            else:
                original=load_image(Path(record['raw']))
                quarter,_=orientation.predict(original)
                registered=register_from_template(np.ascontiguousarray(np.rot90(original,quarter)),template)
                if registered is None: raise RuntimeError('Raw template registration failed: '+record['name'])
                source=registered[0]
                if cached:
                    cached.parent.mkdir(parents=True,exist_ok=True); cv2.imwrite(str(cached),source)
        if args.refine_registration:
            from document_standardization import register_from_template
            refined=register_from_template(source,template,refine=False)
            if refined is not None: source=refined[0]
        shifts={}
        def crop_checkbox(detection,relative,key):
            if args.align:
                shift,confidence=checkbox_translation(source,template,local_corners(detection,relative))
                shifts[key]={'shift':shift,'alignment_confidence':confidence}
                detection=replace(detection,center_x=detection.center_x+shift[0],center_y=detection.center_y+shift[1])
            crop,_=rectify(source,detection,relative)
            target=args.output/'inputs'/record['name']/(key+'.png')
            target.parent.mkdir(parents=True,exist_ok=True); cv2.imwrite(str(target),crop)
            return crop
        for anchor in anchors:
            field=anchor['field_id']; truth_id='coverage_mode' if field=='facility_mobility' else field
            truth=record['expectations'].get(truth_id)
            if truth is None or truth['kind']=='text': continue
            probabilities={}; value=''
            if anchor['class_id'] in canonical:
                detection=canonical[anchor['class_id']]
                if anchor['field_type']=='boolean':
                    crop=crop_checkbox(detection,anchor['relative_crop'],field); probability=classifier.probability(crop)
                    value=str(probability>=classifier.threshold).lower(); probabilities['checked']=probability
                else:
                    presence=next((option for option in anchor.get('options',[]) if option.get('handwriting_presence')),None)
                    if presence and field in report['assignments'] and anchor['field_type']=='single_choice': value=presence['id']
                    else:
                        for option in anchor.get('options',[]):
                            if option.get('handwriting_presence'): continue
                            crop=crop_checkbox(detection,option['relative_crop'],field+'__'+option['id'])
                            probabilities[option['id']]=classifier.probability(crop)
                        if anchor['field_type']=='single_choice':
                            best=max(probabilities,key=probabilities.get)
                            value=best if probabilities[best]>=classifier.threshold else ''
                        else: value=','.join(key for key,probability in probabilities.items() if probability>=classifier.threshold)
            expected=truth['value']
            if truth['kind']=='checkbox_group':
                expected=','.join(sorted(filter(None,expected.split(',')))); value=','.join(sorted(filter(None,value.split(','))))
            rows.append({'page':record['name'],'field':field,'expected':expected,'predicted':value,'exact':expected==value,
                         'probabilities':probabilities,'kind':truth['kind'],'shifts':dict(shifts)})
    groups=collections.defaultdict(list)
    for row in rows: groups[row['field']].append(row)
    scores={key:{'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group)} for key,group in groups.items()}
    result={'kind':'Registered-page checkbox geometry isolation, not complete raw pipeline acceptance',
            'uses_ground_truth_for_crop_geometry':False,'scores':scores,'predictions':rows}
    (args.output/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='predictions'},indent=2),flush=True)


if __name__=='__main__': main()
