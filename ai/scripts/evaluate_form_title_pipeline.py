#!/usr/bin/env python3
"""Source-disjoint generated validation of title evidence and combined routing."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path

import cv2

from camera_audit_trace import android_load
from form_title_classifier import TitleFormClassifier

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--assets',type=Path,default=ROOT/'app/src/main/assets')
    parser.add_argument('--detector',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--split',choices=['val','test'],default='val')
    parser.add_argument('--groups-per-form',type=int,default=0)
    args=parser.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    cv2.setNumThreads(1)
    args.output.mkdir(parents=True,exist_ok=False)
    metadata=json.loads((args.data/'provenance.json').read_text())
    assert not metadata['drive_testdata_used'] and metadata['source_groups_disjoint']
    rows=[json.loads(line) for line in (args.data/'manifest.jsonl').read_text().splitlines()]
    rows=[r for r in rows if r['split']==args.split]
    if args.groups_per_form:
        grouped=defaultdict(set)
        for row in rows:grouped[row['form']].add(row['group'])
        chosen=set()
        for groups in grouped.values():
            chosen.update(sorted(groups,key=lambda s:hashlib.sha256(s.encode()).hexdigest())[:args.groups_per_form])
        rows=[r for r in rows if r['group'] in chosen]
    classifier=TitleFormClassifier(args.assets,args.detector)
    sources=[ROOT/'ai/scripts'/name for name in ('form_title_evidence.py','form_title_classifier.py','benchmark_mobile_ocr.py','dayone_ocr.py','benchmark_document_orientation.py')]
    source_hashes={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}
    counters=defaultdict(lambda:defaultdict(int))
    results=[]
    for index,row in enumerate(rows,1):
        image=android_load(args.data/row['image'],2048)
        result=classifier.classify(image,args.output/'crops'/row['form']/Path(row['image']).stem)
        accepted=result.get('effective_supported_forms',[])
        result.update(expected=row['form'],image=row['image'],source_group=row['group'],variant=row['variant'],
                      annotated_title_present=row['title_present'],correct=result['form']==row['form'],
                      classifier_correct=result['classifier_form']==row['form'],
                      valid_title_confirmation=bool(accepted) and row['form'] in accepted)
        for name in ('all',row['form'],row['variant']):
            c=counters[name];c['pages']+=1;c['correct']+=result['correct'];c['classifier_correct']+=result['classifier_correct']
            c['title_evidence']+=bool(accepted);c['correct_title_evidence']+=result['valid_title_confirmation']
            c['wrong_without_review']+=not result['correct'] and not result['needs_review']
            c['changed_routing']+=result['form']!=result['classifier_form']
            c['harmful_changes']+=result['classifier_correct'] and not result['correct']
            c['negative_pages']+=not row['title_present']
            c['body_negative_pages']+=row['variant']=='body_negative'
            c['negative_false_confirmation']+=row['variant']=='body_negative' and bool(accepted)
            # A heavily clipped, unannotated remainder can still contain enough
            # genuine title words. Do not call correct partial evidence a false title.
            c['unannotated_title_confirmation']+=not row['title_present'] and bool(accepted)
        results.append(result)
        if index%16==0:
            print('EVALUATED',index,'/',len(rows),dict(counters['all']),flush=True)
    report=dict(scope='Generated held-out source instances; never Drive testdata; Android-equivalent sampled input pixels, desktop runtime',
                drive_testdata_used=False,split=args.split,model=str(args.detector or args.assets/classifier.config['model']),
                fusion_config_sha256=hashlib.sha256((args.assets/'models/form_title_fusion.json').read_bytes()).hexdigest(),
                python_sources=source_hashes,source_unchanged=all(hashlib.sha256(path.read_bytes()).hexdigest()==source_hashes[str(path.relative_to(ROOT))] for path in sources),
                counts={k:dict(v) for k,v in counters.items()},results=results)
    (args.output/'evaluation.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print(json.dumps(report['counts'],indent=2),flush=True)


if __name__=='__main__':main()
