#!/usr/bin/env python3
"""Replace training replay with current production crops; freeze evaluation."""
import argparse
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--curriculum',type=Path,required=True)
    parser.add_argument('--pipeline-train',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    old=[json.loads(x) for x in (args.curriculum/'manifest.jsonl').read_text().splitlines()]
    replay=[json.loads(x) for x in (args.pipeline_train/'manifest.jsonl').read_text().splitlines()]
    assert replay and all(x['split']=='train' for x in replay)
    evaluation_groups={x['group'] for x in old if x['split']!='train'}
    assert not evaluation_groups.intersection(x['group'] for x in replay), 'Source-page leakage'
    rows=[x for x in old if x.get('source_kind')!='production_crop_replay']
    for row in replay:
        rows.append({**row,'file_name':row['path'],'source_kind':'production_crop_replay'})
    args.output.mkdir(parents=True)
    for split in ['train','val','test']:
        text=''.join(f'{x["file_name"]}\t{x["text"]}\n' for x in rows if x['split']==split)
        if split!='train': assert text==(args.curriculum/f'{split}.txt').read_text()
        (args.output/f'{split}.txt').write_text(text)
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))
    report={'parent_curriculum':str(args.curriculum.resolve()),'pipeline_training_crops':str(args.pipeline_train.resolve()),
            'counts':{split:sum(x['split']==split for x in rows) for split in ['train','val','test']},
            'new_replay_crops':len(replay),'evaluation_unchanged':True,'source_groups_disjoint':True,
            'pipeline_training_audit':json.loads((args.pipeline_train/'detection_audit.json').read_text())['counts']}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
