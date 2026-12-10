#!/usr/bin/env python3
"""Check whether the trained attention decoder improves on greedy CTC."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
import cv2
import numpy as np
import paddle
import yaml

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'.tools/PaddleOCR'))
from ppocr.modeling.architectures import build_model
from ppocr.postprocess import build_post_process
from benchmark_mobile_ocr import distance


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,default=ROOT/'dataset/prepared/camera_pipeline_crops_v2/manifest.jsonl')
    parser.add_argument('--limit',type=int,default=64)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    cv2.setNumThreads(1); paddle.set_device('gpu:0')
    config=yaml.safe_load((args.run/'pilot_config.yml').read_text())
    ctc=build_post_process({'name':'CTCLabelDecode'},config['Global'])
    nrtr=build_post_process({'name':'NRTRLabelDecode'},config['Global'])
    count=len(ctc.character)
    config['Architecture']['Head']['out_channels_list']={'CTCLabelDecode':count,'SARLabelDecode':count+2,'NRTRLabelDecode':count+3}
    model=build_model(config['Architecture'])
    model.set_state_dict(paddle.load(str(args.run/'best_accuracy.pdparams'))); model.eval()
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    rows=sorted([r for r in rows if r['split']=='val'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:args.limit]
    results=[]
    with paddle.no_grad():
        for row in rows:
            image=cv2.imread(row['path']); h,w=image.shape[:2]
            width=max(1,min(320,int(np.ceil(48*w/h))))
            resized=cv2.resize(image,(width,48)); array=np.zeros((1,3,48,320),np.float32)
            array[0,:,:,:width]=resized.transpose(2,0,1)/127.5-1
            tensor=paddle.to_tensor(array)
            start=time.perf_counter(); features=model.backbone(tensor)
            if model.use_neck: features=model.neck(features)
            for head,decoder in [('ctc',ctc),('nrtr',nrtr)]:
                if head=='ctc': output=model.head.ctc_head(model.head.ctc_encoder(features))
                else: output=model.head.gtc_head(model.head.before_gtc(features))
                text,confidence=decoder(output)[0]
                text=text.strip()
                results.append({'head':head,'expected':row['text'],'predicted':text,'path':row['path'],
                                'exact':text==row['text'],'distance':distance(row['text'],text),
                                'confidence':float(confidence),'seconds':time.perf_counter()-start})
    scores={}
    for head in ['ctc','nrtr']:
        group=[r for r in results if r['head']==head]
        scores[head]={'samples':len(group),'exact':sum(r['exact'] for r in group)/len(group),
                      'cer':sum(r['distance'] for r in group)/sum(len(r['expected']) for r in group)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'run':str(args.run),'scores':scores,'predictions':results},indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(scores,indent=2),flush=True)


if __name__=='__main__': main()
