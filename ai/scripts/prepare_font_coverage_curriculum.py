#!/usr/bin/env python3
"""A clearly labelled within-style probe with independent pages and values."""
import argparse
import collections
import json
from pathlib import Path
import cv2
import numpy as np
from robust_crop_processing import augment_crop,straighten_crop


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--base',type=Path,required=True)
    parser.add_argument('--probe',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    base=[json.loads(x) for x in (args.base/'manifest.jsonl').read_text().splitlines()]
    probe=[json.loads(x) for x in (args.probe/'manifest.jsonl').read_text().splitlines()]
    assert probe and all(r['split']=='train' for r in probe)
    evaluation=[r for r in base if r['split']!='train']
    assert not {r['group'] for r in evaluation}.intersection(r['group'] for r in probe)
    assert not {r['text'] for r in evaluation}.intersection(r['text'] for r in probe)
    args.output=args.output.resolve(); (args.output/'images/train').mkdir(parents=True)
    rows=[]
    for row in base:
        if row['split']=='train' and row.get('source_kind')=='production_crop_replay':
            row={**row,'source_kind':'general_pipeline_replay'}
        rows.append(row)
    cv2.setNumThreads(1)
    for index,row in enumerate(probe):
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        rng=np.random.default_rng(20461130+index)
        for variant in ['clean','augmented']:
            view=augment_crop(image,rng,float(rng.uniform(.4,1.7))) if variant=='augmented' else image
            view=straighten_crop(view)
            path=args.output/'images/train'/f'probe_{index:05d}_{variant}.png'
            if not cv2.imwrite(str(path),view): raise OSError(path)
            rows.append({**row,'raw_source_path':row['path'],'path':str(path),'file_name':str(path),
                         'variant':'clean','training_variant':variant,'source_kind':'production_crop_replay',
                         'font_coverage_probe':True,'preprocessing':'deskew'})
    for split in ['train','val','test']:
        (args.output/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in rows if r['split']==split))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    train_fonts={r['font'] for r in rows if r['split']=='train'}
    assert not train_fonts.intersection({'parisienne','nothingyoucoulddo'})
    report={'kind':'WITHIN-STYLE COVERAGE PROBE, NOT UNSEEN-FONT QUALIFICATION',
            'fine_tuning_fonts_disjoint_from_validation':False,'source_pages_disjoint':True,
            'new_probe_values_disjoint_from_evaluation':True,'validation_and_test_pixels_unchanged':True,
            'untrained_test_font_families':['parisienne','nothingyoucoulddo'],
            'new_training_crop_sources':len(probe),'counts':dict(collections.Counter(r['split'] for r in rows)),
            'base':str(args.base.resolve()),'probe':str(args.probe.resolve())}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
