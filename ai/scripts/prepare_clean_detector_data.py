#!/usr/bin/env python3
"""Combine local clean Form 1 global pages; use symlinks instead of copying pixels."""
import json
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


if __name__=='__main__':
    output=WORK/'clean_detector_global'
    if output.exists():raise SystemExit('Refusing to overwrite detector data')
    output.mkdir()
    lists={}
    for split in ['train','val']:
        records=[]; images=[]
        view=output/split
        for cohort in ['grid','real','target']:
            dataset=WORK/('clean_'+cohort+'_'+split)
            report=json.loads((dataset/'report.json').read_text())
            if report['prepared_pages']!=report['raw_pages'] or report['upstream_failures']:
                raise ValueError('All captures must have labels before detector training')
            for row in [json.loads(x) for x in (dataset/'annotations.jsonl').read_text().splitlines()]:
                for kind in ['images','labels']:
                    suffix='.jpg' if kind=='images' else '.txt'
                    source=dataset/'handwriting'/kind/split/(row['name']+suffix)
                    if source.resolve().stat().st_dev!=ROOT.stat().st_dev:raise ValueError('Non-Arch source')
                    target=view/'handwriting'/kind/split/source.name
                    target.parent.mkdir(parents=True,exist_ok=True);target.symlink_to(source.resolve())
                    if kind=='images':images.append(str(source.resolve()))
                records.append(row)
        (view/'annotations.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        manifest=output/(split+'.txt');manifest.write_text('\n'.join(images)+'\n');lists[split]=str(manifest)
    (output/'dataset.yaml').write_text(yaml.safe_dump(dict(path=str(output),**lists,names={0:'handwriting'})))
    print(json.dumps({'global_train_pages':len((output/'train.txt').read_text().splitlines()),
                      'global_val_pages':len((output/'val.txt').read_text().splitlines()),
                      'pixels_copied':False}),flush=True)
