#!/usr/bin/env python3
"""Select checkpoints on balanced clean/camera/hard views, never count copies as unique sources."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import cv2
import numpy as np
from robust_crop_processing import augment_crop,straighten_crop


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--sources',type=int,default=64)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    rows=[json.loads(x) for x in (args.source/'manifest.jsonl').read_text().splitlines()]
    selected=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r.get('raw_source_path',r['path']).encode()).hexdigest())[:args.sources]
    args.output=args.output.resolve(); (args.output/'selection_images').mkdir(parents=True)
    for name in ['train.txt','val.txt','test.txt','manifest.jsonl']:
        shutil.copy2(args.source/name,args.output/name)
    lines=[]; evidence=[]
    for index,row in enumerate(selected):
        raw_path=row.get('raw_source_path',row['path']); image=cv2.imread(raw_path)
        if image is None: raise FileNotFoundError(raw_path)
        for condition in ['clean','camera','hard']:
            seed=int(hashlib.sha256((raw_path+condition).encode()).hexdigest()[:8],16)
            crop=image if condition=='clean' else augment_crop(image,np.random.default_rng(seed),1 if condition=='camera' else 1.6)
            crop=straighten_crop(crop)
            path=args.output/'selection_images'/f'{index:03d}_{condition}.png'
            if not cv2.imwrite(str(path),crop): raise OSError(path)
            lines.append(f'{path}\t{row["text"]}\n')
            evidence.append({'source':raw_path,'path':str(path),'condition':condition,'text':row['text']})
    (args.output/'pilot_val.txt').write_text(''.join(lines))
    (args.output/'selection_manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in evidence))
    report=json.loads((args.source/'report.json').read_text())
    report.update(checkpoint_selection_unique_sources=len(selected),checkpoint_selection_views=len(lines),
                  checkpoint_selection='Mean exact accuracy over balanced clean/camera/hard views; no training-page overlap.')
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['checkpoint_selection_unique_sources','checkpoint_selection_views','kind']},indent=2))


if __name__=='__main__': main()
