#!/usr/bin/env python3
"""Show exactly the OCR input pixels for deterministic held-out stress errors."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import cv2
import numpy as np
from robust_crop_processing import augment_crop,preprocess_crop


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=json.loads(args.report.read_text())
    args.output.mkdir(parents=True,exist_ok=True)
    cards=[]
    for condition in ['clean','camera','hard']:
        failures=[r for r in report['predictions'] if r['condition']==condition and not r['exact']][:8]
        for index,row in enumerate(failures):
            image=cv2.imread(row['path'])
            if image is None: raise FileNotFoundError(row['path'])
            if condition!='clean':
                seed=int(hashlib.sha256((row['path']+condition).encode()).hexdigest()[:8],16)
                image=augment_crop(image,np.random.default_rng(seed),1 if condition=='camera' else 1.6)
            image=preprocess_crop(image,row['mode'])
            name=f'{condition}_{index:02d}.png'
            if not cv2.imwrite(str(args.output/name),image): raise OSError(name)
            cards.append(f'<article><p>{html.escape(condition)} / {html.escape(row["mode"])}</p><img src="{name}"><p>Expected: {html.escape(row["expected"])}<br>Read: {html.escape(row["predicted"])}</p></article>')
    (args.output/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Held-out OCR failures</title><style>body{font:18px system-ui;max-width:1100px;margin:auto;padding:24px}article{border-bottom:1px solid #aaa;padding:16px}img{max-width:100%;image-rendering:auto;background:#eee}</style><h1>Actual OCR input crops</h1><p>Deterministic held-out failures. No page overlays or answer corrections. Each image is the exact input to recognizer preprocessing and resizing.</p>'+''.join(cards))
    print(args.output/'index.html')


if __name__=='__main__': main()
