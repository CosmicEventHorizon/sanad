#!/usr/bin/env python3
"""An explicit memorization check, never a held-out qualification benchmark."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--samples',type=int,default=64)
    parser.add_argument('--repeats',type=int,default=64)
    args=parser.parse_args()
    rows=[json.loads(x) for x in (args.source/'manifest.jsonl').read_text().splitlines()]
    training=[r for r in rows if r['split']=='train' and r.get('source_kind')=='production_crop_replay']
    training=sorted(training,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.samples]
    assert len(training)==args.samples
    args.output.mkdir(parents=True,exist_ok=False)
    lines=[f'{r["path"]}\t{r["text"]}\n' for r in training]
    (args.output/'train.txt').write_text(''.join(lines*args.repeats))
    (args.output/'val.txt').write_text(''.join(lines))
    diagnostic=[{**r,'file_name':r['path'],'split':'memorization'} for r in training]
    diagnostic.extend({**r,'file_name':r['path'],'split':'transfer'} for r in rows if r['split']=='val')
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in diagnostic))
    report={'kind':'TRAINING-SET MEMORIZATION DIAGNOSTIC; NOT HELD-OUT ACCURACY',
            'unique_training_crops':len(training),'training_exposures_per_epoch':len(training)*args.repeats,
            'memorization_images_intentionally_reused_for_training_and_evaluation':True,
            'actual_development_validation_images_used_for_training':False,
            'source':str(args.source.resolve())}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
