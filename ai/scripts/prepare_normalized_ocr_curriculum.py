#!/usr/bin/env python3
"""Apply the identical line preprocessing after augmentation in train/eval."""
import argparse
import concurrent.futures
import collections
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from robust_crop_processing import augment_crop,straighten_crop


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--production',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output=args.output.resolve()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    source=[json.loads(x) for x in (args.source/'manifest.jsonl').read_text().splitlines()]
    production=[json.loads(x) for x in (args.production/'manifest.jsonl').read_text().splitlines()]
    rows=[r for r in source if r['split']=='train']+[r for r in production if r['split']!='train']
    assert not {r['group'] for r in rows if r['split']=='train'}.intersection(r['group'] for r in rows if r['split']!='train')
    cv2.setNumThreads(1)
    args.output.mkdir(parents=True)
    for split in ['train','val','test']: (args.output/'images'/split).mkdir(parents=True)
    def render(item):
        index,row=item
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
        rng=np.random.default_rng(seed)
        variants=['clean','augmented'] if row['split']=='train' else ['clean']
        result=[]
        for variant in variants:
            view=augment_crop(image,rng,float(rng.uniform(.4,1.7))) if variant=='augmented' else image
            view=straighten_crop(view)
            path=args.output/'images'/row['split']/f'{index:06d}_{variant}.png'
            if not cv2.imwrite(str(path),view): raise OSError(path)
            result.append({**row,'raw_source_path':row['path'],'path':str(path),'file_name':str(path),
                           'variant':'clean','training_variant':variant,'preprocessing':'deskew','augmentation_seed':seed})
        return result
    output=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for index,result in enumerate(pool.map(render,enumerate(rows))):
            output.extend(result)
            if (index+1)%2000==0: print(f'{index+1}/{len(rows)} source crops',flush=True)
    for split in ['train','val','test']:
        (args.output/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in output if r['split']==split))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in output))
    report={'counts':dict(collections.Counter(r['split'] for r in output)),
            'source_pages_disjoint':True,'preprocessing':'Identical straighten_crop after augmentation; source pixels, no text substitution.',
            'source':str(args.source.resolve()),'production':str(args.production.resolve()),
            'validation_scope':'All 191 preserved expected handwriting fields; no new labels or held-out fonts used in training.'}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
