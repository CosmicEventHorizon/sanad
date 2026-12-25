#!/usr/bin/env python3
"""Independent validation of CTC path decoding, with an optional open text prior."""
import hashlib,json,os,time
from collections import defaultdict
from pathlib import Path
import cv2,numpy as np
from benchmark_mobile_ocr import PaddleRecognizer,distance
from robust_crop_processing import augment_crop
from ctc_prefix_decode import prefix_beam_decode
from character_language_model import CharacterLanguageModel
ROOT=Path(__file__).resolve().parents[2]

def main():
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    run=ROOT/'ai/runs/production-completion/ocr_training';pilot=run/'latin_pilot';output=run/'ctc_decoding';output.mkdir(exist_ok=False)
    lm=CharacterLanguageModel(json.loads((run/'latin_language_model.json').read_text()))
    model=pilot/'inference';reader=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=2)
    groups=defaultdict(list)
    for row in json.loads((pilot/'evaluation.json').read_text()):groups[row['kind']].append(row)
    rows=[row for group in groups.values() for row in group[:96]];buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[];started=time.time()
    scorers={weight:lm.prefix_scorer(reader.characters,weight) for weight in [.05,.1,.2]}
    for i,row in enumerate(rows):
        image=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
        for condition in ['raw','camera']:
            pixels=image if condition=='raw' else augment_crop(image,np.random.default_rng(seed),.8)
            probabilities=reader.probabilities(pixels)
            candidates={'greedy':reader.decode(probabilities)}
            for weight in [0,.05,.1,.2]:
                ids,_=prefix_beam_decode(probabilities,beam_width=8,token_candidates=8,prefix_score=scorers.get(weight))
                candidates[str(weight)]=''.join(reader.characters[t] for t in ids).strip()
            for label,text in candidates.items():
                expected=row['text']
                for key in [label,label+'/'+row['kind'],label+'/'+condition]:
                    b=buckets[key];b['samples']+=1;b['exact']+=text==expected;b['edits']+=distance(expected,text);b['characters']+=len(expected)
            predictions.append(dict(path=row['path'],expected=row['text'],candidates=candidates,condition=condition,kind=row['kind']))
        if i%32==0:print('decoding',i,len(rows),flush=True)
    metrics={k:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
    (output/'predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
    (output/'report.json').write_text(json.dumps(dict(metrics=metrics,seconds=time.time()-started,drive_testdata_used=False),indent=2));print(json.dumps(metrics),flush=True)

if __name__=='__main__':main()
