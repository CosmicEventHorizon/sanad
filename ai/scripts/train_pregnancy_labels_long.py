#!/usr/bin/env python3
"""Unattended Pregnancy label training, deployment-threshold evaluation and ONNX export."""
import argparse,json,math,os,shutil,time
from collections import defaultdict
from pathlib import Path
import cv2
import numpy as np
import torch
import yaml
from ultralytics import YOLO

ROOT=Path(__file__).resolve().parents[2]
INITIAL=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/vision_pipeline/models/all_forms_final/03_current_pregnancy/weights/best.pt')

def evaluate(model,data,split,out):
    paths=sorted((data/'images'/split).glob('*.jpg'));totals=defaultdict(lambda:dict(expected=0,tp=0,fp=0,selected_tp=0,selected_predictions=0));pages=[]
    # A Python list is treated as one in-memory batch by Ultralytics. A directory
    # uses the image loader and honors batch=4, keeping preflight memory bounded.
    predictions=model.predict(source=str(data/'images'/split),imgsz=1280,conf=.25,iou=.45,max_det=600,device=0,batch=4,stream=True,verbose=False,save=False)
    for result in predictions:
        path=Path(result.path);height,width=result.orig_shape;truth=defaultdict(list)
        for line in (data/'labels'/split/(path.stem+'.txt')).read_text().splitlines():
            values=line.split();cls=int(values[0]);truth[cls].append(np.asarray(values[1:],np.float32).reshape(4,2)*[width,height]);totals[cls]['expected']+=1
        found=defaultdict(list)
        if result.obb is not None:
            for cls,points,score in zip(result.obb.cls.cpu().numpy(),result.obb.xyxyxyxy.cpu().numpy(),result.obb.conf.cpu().numpy()):found[int(cls)].append((float(score),points))
        correct=0
        for cls in set(truth)|set(found):
            unused=list(truth[cls]);hits=0
            for rank,(score,points) in enumerate(sorted(found[cls],key=lambda x:-x[0])):
                overlaps=[]
                for target in unused:
                    target=target.astype(np.float32);inter,_=cv2.intersectConvexConvex(points.astype(np.float32),target);union=cv2.contourArea(points)+cv2.contourArea(target)-inter;overlaps.append(inter/max(union,1e-9))
                matched=bool(overlaps and max(overlaps)>=.5)
                if rank==0:
                    totals[cls]['selected_predictions']+=1;totals[cls]['selected_tp']+=int(matched)
                if matched:unused.pop(int(np.argmax(overlaps)));hits+=1
            totals[cls]['tp']+=hits;totals[cls]['fp']+=len(found[cls])-hits;correct+=hits
        pages.append(dict(image=path.name,expected=sum(len(x) for x in truth.values()),correct=correct))
    def metrics(ids):
        expected=sum(totals[i]['expected'] for i in ids);tp=sum(totals[i]['tp'] for i in ids);fp=sum(totals[i]['fp'] for i in ids)
        selected=sum(totals[i]['selected_tp'] for i in ids);selected_predictions=sum(totals[i]['selected_predictions'] for i in ids)
        return dict(expected=expected,correct=tp,false_positives=fp,recall=tp/max(1,expected),precision=tp/max(1,tp+fp),app_selected_recall=selected/max(1,expected),app_selected_precision=selected/max(1,selected_predictions))
    row_ids=[10]+list(range(12,41));column_ids=[11]+list(range(41,49))
    report=dict(split=split,pages=len(paths),confidence_threshold=.25,iou_threshold=.5,all=metrics(range(50)),rows=metrics(row_ids),columns=metrics(column_ids),per_class={str(k):dict(totals[k],name=model.names[k]) for k in range(50)},page_details=pages,scope='Independent generated Pregnancy source groups, original/camera/production-preprocessed variants. No Drive testdata.')
    out.write_text(json.dumps(report,indent=2));return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--epochs',type=int,default=80);a=p.parse_args()
    if os.environ.get('SANAD_ARCH_ONLY')!='1':raise SystemExit('Launch through run_on_arch.py')
    data=a.dataset.resolve();output=a.output.resolve();output.mkdir(parents=True,exist_ok=False)
    provenance=json.loads((data/'provenance.json').read_text());assert provenance['drive_testdata_used'] is False and provenance['source_groups_disjoint']
    expected=yaml.safe_load((data/'dataset.yaml').read_text())['names'];model=YOLO(str(INITIAL));assert model.names==expected
    started=time.time();state=dict(status='baseline_evaluation',pid=os.getpid(),started_at=started,epochs=a.epochs,form='Pregnancy',task='printed_row_column_labels',drive_testdata_used=False,automatic_publication=False,confirmed_training_batches=0)
    def save():
        state['elapsed_seconds']=time.time()-started;temp=output/'state.json.tmp';temp.write_text(json.dumps(state,indent=2));temp.replace(output/'state.json')
    save()
    try:baseline=evaluate(model,data,'val',output/'baseline_val.json')
    except BaseException as error:
        state.update(status='failed',error=repr(error));save();raise
    print('BASELINE',json.dumps(baseline['all']),flush=True)
    batches=[0];window=[None]
    def start(trainer):
        state.update(status='training',training_started_at=time.time(),batches_per_epoch=len(trainer.train_loader),batch_size=trainer.batch_size);save()
    def batch_end(trainer):
        batches[0]+=1
        if batches[0]==10:torch.cuda.synchronize();window[0]=time.time()
        if batches[0]==20:
            torch.cuda.synchronize();seconds=(time.time()-window[0])/10;loss=float(trainer.loss.detach().cpu());assert math.isfinite(loss)
            estimated=seconds*state['batches_per_epoch']*a.epochs*1.20+300
            state.update(confirmed_training_batches=20,finite_loss=loss,steady_seconds_per_batch=seconds,estimated_remaining_seconds=estimated,estimated_finish_at=time.time()+estimated);save();print('TRAINING_CONFIRMED',json.dumps(state),flush=True)
        if batches[0]%20==0 and shutil.disk_usage(ROOT).free<12.15*2**30:raise RuntimeError('Arch free-space reserve reached')
    def epoch_end(trainer):
        state.update(epoch=trainer.epoch+1,confirmed_training_batches=batches[0]);save()
    model.add_callback('on_train_start',start);model.add_callback('on_train_batch_end',batch_end);model.add_callback('on_train_epoch_end',epoch_end)
    try:
        model.train(data=str(data/'dataset.yaml'),epochs=a.epochs,project=str(output),name='train',exist_ok=False,imgsz=1280,batch=4,device=0,workers=2,amp=True,cache=False,optimizer='AdamW',lr0=.0004,lrf=.05,cos_lr=True,warmup_epochs=2,patience=20,close_mosaic=0,mosaic=0.,mixup=0.,degrees=4.,translate=.05,scale=.18,shear=1.,perspective=.0001,fliplr=0.,flipud=0.,hsv_h=.01,hsv_s=.22,hsv_v=.3,erasing=0.,plots=False,save_period=-1,max_det=600,seed=20261223,deterministic=True)
        best=YOLO(str(output/'train/weights/best.pt'));state['status']='automatic_evaluation';save()
        val=evaluate(best,data,'val',output/'candidate_val.json');test=evaluate(best,data,'test',output/'candidate_test.json')
        evaluate(YOLO(str(INITIAL)),data,'test',output/'baseline_test.json')
        exported=Path(best.export(format='onnx',imgsz=1280,opset=17,simplify=True,dynamic=False,batch=1,device=0))
        state.update(status='automatic_pipeline_check',model=str(exported));save()
        # Isolated candidate assets: neither the app nor published release is overwritten.
        source=ROOT/'ai/runs/camera-recovery-v2/trained_candidate_assets';assets=output/'candidate_assets'
        for path in source.rglob('*'):
            if path.is_file():
                dest=assets/path.relative_to(source);dest.parent.mkdir(parents=True,exist_ok=True);dest.hardlink_to(path)
        dest=assets/'forms/Pregnancy/dayone_anchors.onnx';dest.unlink();dest.hardlink_to(exported)
        import subprocess
        for camera in [False,True]:
            command=['python','ai/scripts/camera_recovery_pipeline_check.py','--assets',str(assets),'--output',str(output/('camera_pipeline' if camera else 'reference_pipeline')),'--forms','Pregnancy']
            if camera:command.append('--camera')
            with (output/('camera_pipeline.log' if camera else 'reference_pipeline.log')).open('w') as log:subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
        gate=val['rows']['app_selected_recall']>=.95 and val['columns']['app_selected_recall']>=.95 and val['all']['precision']>=.95 and val['all']['recall']>=baseline['all']['recall']
        state.update(status='complete_awaiting_review',quality_gate_passed=gate,validation=val['all'],validation_rows=val['rows'],validation_columns=val['columns'],test=test['all'],completed_at=time.time());save()
    except BaseException as error:
        state.update(status='failed',error=repr(error));save();raise

if __name__=='__main__':main()
