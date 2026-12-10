#!/usr/bin/env python3
"""Compare full teacher-forced prefixes with truncated autoregressive prefixes."""
import argparse
import json
import sys
from pathlib import Path
import cv2
import numpy as np
import paddle
import yaml
from benchmark_mobile_ocr import PaddleDynamicRecognizer

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    cfg=args.run/'pilot_config.yml'
    dictionary=ROOT/'.tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt'
    reader=PaddleDynamicRecognizer(args.run/'best_accuracy.pdparams',cfg,dictionary)
    from ppocr.data.imaug.label_ops import NRTRLabelEncode
    encoder=NRTRLabelEncode(40,character_dict_path=str(dictionary),use_space_char=True)
    path=ROOT/'dataset/prepared/camera_pipeline_crops_v2/images/val/camera_00083_full__health_facility_name.jpg'
    text='Health Centre Figuig'
    labels=encoder({'label':text})['label']
    tgt=paddle.to_tensor(labels[None],dtype='int64')
    with paddle.no_grad():
        features=reader.model.backbone(paddle.to_tensor(reader.prepare(cv2.imread(str(path)))))
        src=reader.model.head.before_gtc(features)
        head=reader.model.head.gtc_head
        full=head.forward_train(src,tgt).numpy()[0]
        rows=[]
        for k in range(1,min(len(text)+1,12)):
            prefix=head.forward_train(src,tgt[:,:k+1]).numpy()[0,-1]
            rows.append({'prefix_length':k,'max_logit_difference':float(np.max(np.abs(prefix-full[k-1]))),
                         'full_prediction':encoder.character[int(full[k-1].argmax())],
                         'prefix_prediction':encoder.character[int(prefix.argmax())],
                         'expected_next':encoder.character[int(labels[k])]})
    args.output.write_text(json.dumps({'text':text,'prefix_checks':rows},indent=2)+'\n')
    print(json.dumps(rows,indent=2))


if __name__=='__main__': main()
