#!/usr/bin/env python3
"""Short adaptation to true glyph boxes on camera-standardized Form 1 pages."""
import argparse
import json
import time
from pathlib import Path
from ultralytics import YOLO

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=ROOT/'dataset/prepared/camera_form1_v2/handwriting.yaml')
    parser.add_argument('--epochs',type=int,default=3)
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/handwriting_pilot')
    parser.add_argument('--initial',type=Path,default=ROOT/'ai/runs/standardized_pipeline/ultralytics/standardized_handwriting/weights/best.pt')
    parser.add_argument('--augmentation-scale',type=float,default=.1)
    args=parser.parse_args()
    if not 1<=args.epochs<=5: raise SystemExit('Pilot is limited to 1–5 epochs.')
    output=args.output.resolve(); start=time.time()
    model=YOLO(str(args.initial.resolve()))
    before=model.val(data=str(args.dataset.resolve()),imgsz=1280,batch=4,device=0,split='val',plots=False,workers=2)
    before_metrics=dict(before.results_dict)
    model.train(data=str(args.dataset.resolve()),epochs=args.epochs,project=str(output.parent),name=output.name,
                exist_ok=True,imgsz=1280,batch=4,device=0,workers=2,amp=True,cache=False,
                optimizer='AdamW',lr0=.0002,lrf=.1,warmup_epochs=.3,close_mosaic=0,
                mosaic=0.,mixup=0.,degrees=2.,translate=.025,scale=args.augmentation_scale,fliplr=0.,flipud=0.,
                patience=5,seed=20261130,plots=False,save_period=-1)
    best=YOLO(str(output/'weights/best.pt'))
    after=best.val(data=str(args.dataset.resolve()),imgsz=1280,batch=4,device=0,split='val',plots=False,workers=2)
    exported=best.export(format='onnx',imgsz=1280,opset=17,simplify=True,dynamic=False,batch=1,device=0)
    report={'status':'pilot_complete','long_training':False,'epochs':args.epochs,'before':before_metrics,
            'after':dict(after.results_dict),'model':str(exported),'elapsed_seconds':time.time()-start,'production_accepted':False}
    (output/'pilot_report.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
