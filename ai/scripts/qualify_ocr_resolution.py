#!/usr/bin/env python3
"""Frozen-weight resolution ablation on independent OCR validation sources."""
import argparse,gc,hashlib,json,os,time
from collections import defaultdict
from pathlib import Path
import cv2,numpy as np,yaml
from benchmark_mobile_ocr import PaddleDynamicRecognizer,distance
from robust_crop_processing import augment_crop
ROOT=Path(__file__).resolve().parents[2]

def main():
    p=argparse.ArgumentParser();p.add_argument('--reader',choices=['latin','numeric'],required=True);a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    pilot=ROOT/'ai/runs/production-completion/ocr_training'/f'{a.reader}_pilot'
    output=pilot/'resolution_evaluation';output.mkdir(exist_ok=False)
    groups=defaultdict(list)
    for r in json.loads((pilot/'evaluation.json').read_text()):groups[r['kind']].append(r)
    rows=[r for group in groups.values() for r in group[:64]];reports=[]
    for height,width in [(48,640),(64,864),(96,1280)]:
        config=yaml.safe_load((pilot/'config.yml').read_text());config['Global']['d2s_train_image_shape']=[3,height,width]
        path=output/f'{height}.yml';path.write_text(yaml.safe_dump(config))
        reader=PaddleDynamicRecognizer(pilot/'best_accuracy.pdparams',path,ROOT/'.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt')
        buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[];started=time.time()
        for row in rows:
            image=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
            for condition in ['raw','camera']:
                pixels=image if condition=='raw' else augment_crop(image,np.random.default_rng(seed),.8)
                text=reader.recognize(pixels);expected=row['text']
                for key in ['overall',row['kind'],condition]:
                    b=buckets[key];b['samples']+=1;b['exact']+=text==expected;b['edits']+=distance(expected,text);b['characters']+=len(expected)
                predictions.append(dict(path=row['path'],expected=expected,predicted=text,condition=condition,kind=row['kind']))
        metrics={k:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
        reports.append(dict(height=height,width=width,metrics=metrics,seconds=time.time()-started))
        (output/f'{height}_predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
        (output/'report.json').write_text(json.dumps(dict(reports=reports,drive_testdata_used=False),indent=2));print(json.dumps(reports[-1]),flush=True)
        del reader;gc.collect()

if __name__=='__main__':main()
