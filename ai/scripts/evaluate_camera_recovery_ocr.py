#!/usr/bin/env python3
"""Compare candidate and released CTC readers on independent clean/camera validation."""
import argparse,json,time
from collections import defaultdict
from pathlib import Path
import cv2
from benchmark_mobile_ocr import PaddleRecognizer

ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2'

def edits(a,b):
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=current
    return previous[-1]

def main():
    p=argparse.ArgumentParser();p.add_argument('--language',choices=['latin','arabic'],required=True);p.add_argument('--phase',choices=['pilot','long'],default='pilot');p.add_argument('--split',choices=['validation','test'],default='validation');a=p.parse_args()
    output=RUN/f'{a.language}_{a.phase}';candidate=output/'inference';data=RUN/'data'/a.language
    records={r['path']:r for r in (json.loads(x) for x in (data/'manifest.jsonl').read_text().splitlines())}
    # Only validation is used for model qualification; the original test split remains sealed.
    selected=[records[x.split('\t')[0]] for x in (output/'val.txt').read_text().splitlines()] if a.split=='validation' else [r for r in records.values() if r['split']=='test']
    baseline=RUN/'assets/models'/('ppocrv5_latin' if a.language=='latin' else 'ppocrv5_arabic_handwriting')
    reports=[]
    for label,directory in [('released',baseline),('candidate',candidate)]:
        start=time.time();reader=PaddleRecognizer(directory/'recognizer.onnx',directory/'ppocrv6_dict.txt',threads=2)
        buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[]
        for row in selected:
            image=cv2.imread(row['path']);text=reader.decode(reader.session.run(None,{reader.session.get_inputs()[0].name:reader.prepare(image)})[0][0]);expected=row['training_text']
            for key in ['overall',row['split'],row['task']]:
                bucket=buckets[key];bucket['samples']+=1;bucket['exact']+=text==expected;bucket['edits']+=edits(expected,text);bucket['characters']+=len(expected)
            predictions.append(dict(path=row['path'],expected=expected,predicted=text,task=row['task'],split=row['split']))
        metrics={key:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for key,b in buckets.items()}
        reports.append(dict(model=label,metrics=metrics,seconds=time.time()-start));(output/f'{label}_predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
        del reader
    old,new=[r['metrics'] for r in reports]
    passed=new['overall']['cer']<old['overall']['cer']
    if a.split=='validation':passed=passed and new['camera_val']['cer']<=old['camera_val']['cer']+.005 and new['val']['cer']<=old['val']['cer']+.01
    report=dict(passed=passed,scope='Source-group-disjoint generated handwriting validation, clean plus fixed camera degradation; not real-camera production accuracy',reports=reports)
    (output/('qualification.json' if a.split=='validation' else 'test_report.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
    return 0 if passed else 2

if __name__=='__main__':raise SystemExit(main())
