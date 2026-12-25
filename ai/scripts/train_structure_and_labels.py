#!/usr/bin/env python3
"""Gated, sequential GPU training; exports candidates without changing deployed assets.

Run --phase pilot first, inspect its overlays/metrics, then --phase long. Each
finished model receives independent holdout evaluation and ONNX export. The
final replay exercises the whole existing OCR pipeline with candidate labels.
The shared outline detector is evaluated separately until production fusion is
implemented; this script does not silently change the app architecture.
"""
import argparse
from collections import defaultdict
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import torch
from ultralytics import YOLO
import yaml

from prepare_structure_training import FORMS, ROOT, SOURCE, reserve, link


def atomic(path, value):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(path)


def initial(form):
    if form=='Pregnancy':
        return ROOT/'ai/runs/pregnancy-label-recovery/long_training/train/weights/best.pt'
    dirs=sorted((SOURCE/'vision_pipeline/models/all_forms_final').glob('[0-9][0-9]_*/weights/best.pt'))
    return dirs[FORMS.index(form)]


def sample_paths(dataset,split,count):
    # Round robin across forms, with deterministic mixture of camera/tiles/pages.
    groups=defaultdict(list)
    for p in (dataset/'images'/split).glob('*.jpg'):
        groups[p.name[:2]].append(p)
    for paths in groups.values():
        paths.sort(key=lambda p:hashlib.sha256(p.name.encode()).hexdigest())
    output=[]
    for index in range(max(map(len,groups.values()))):
        for paths in groups.values():
            if index<len(paths):output.append(paths[index])
            if len(output)==count:return output
    return output


def subset(dataset,output,train_count=384,val_count=64):
    output.mkdir(parents=True,exist_ok=True)
    config=yaml.safe_load((dataset/'dataset.yaml').read_text())
    for split,count in [('train',train_count),('val',val_count),('test',val_count)]:
        for path in sample_paths(dataset,split,count):
            link(path,output/'images'/split/path.name)
            link(dataset/'labels'/split/(path.stem+'.txt'),output/'labels'/split/(path.stem+'.txt'))
    config['path']=str(output)
    (output/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
    return output


def evaluate(model,dataset,split,output,limit=0):
    paths=sample_paths(dataset,split,limit or 1000000)
    totals=defaultdict(lambda:dict(expected=0,tp=0,fp=0))
    by_form=defaultdict(lambda:dict(expected=0,tp=0,fp=0))
    details=[]
    for start in range(0,len(paths),4):
        predictions=model.predict(source=[str(x) for x in paths[start:start+4]],imgsz=1600 if len(model.names)==2 else 1280,
                                  conf=.25,iou=.45,max_det=600,device=0,verbose=False)
        for result in predictions:
            path=Path(result.path);h,w=result.orig_shape;truth=defaultdict(list)
            for line in (dataset/'labels'/split/(path.stem+'.txt')).read_text().splitlines():
                values=line.split();truth[int(values[0])].append(np.float32(values[1:]).reshape(4,2)*[w,h])
            found=defaultdict(list)
            if result.obb is not None:
                for cls,points,score in zip(result.obb.cls.cpu().numpy(),result.obb.xyxyxyxy.cpu().numpy(),result.obb.conf.cpu().numpy()):
                    found[int(cls)].append((float(score),points))
            page=dict(image=path.name,expected=sum(map(len,truth.values())),tp=0,fp=0)
            for cls in set(truth)|set(found):
                targets=np.array(truth[cls],np.float32).reshape(-1,4,2)
                used=set();hits=0
                for score,points in sorted(found[cls],reverse=True,key=lambda x:x[0]):
                    overlaps=[]
                    if len(targets):
                        lo=np.maximum(targets.min(1),points.min(0));hi=np.minimum(targets.max(1),points.max(0))
                        candidates=np.where(np.all(hi>lo,axis=1))[0]
                        for i in candidates:
                            if int(i) in used:continue
                            area,_=cv2.intersectConvexConvex(points.astype(np.float32),targets[i])
                            union=cv2.contourArea(points)+cv2.contourArea(targets[i])-area
                            overlaps.append((area/max(union,1e-6),int(i)))
                    if overlaps and max(overlaps)[0]>=.5:
                        used.add(max(overlaps)[1]);hits+=1
                false=len(found[cls])-hits
                for target in [totals[cls],by_form[path.name[:2]]]:
                    target['expected']+=len(targets);target['tp']+=hits;target['fp']+=false
                page['tp']+=hits;page['fp']+=false
            details.append(page)
            if len(details)<=8:
                preview=output.parent/(output.stem+'_previews');preview.mkdir(exist_ok=True)
                result.save(filename=str(preview/path.name))
    def metrics(rows):
        counts={k:sum(r[k] for r in rows) for k in ['expected','tp','fp']}
        return dict(**counts,recall=counts['tp']/max(1,counts['expected']),precision=counts['tp']/max(1,counts['tp']+counts['fp']))
    report=dict(pages=len(paths),all=metrics(totals.values()),per_class={str(c):dict(name=model.names[c],**metrics([r])) for c,r in totals.items()},per_form={f:metrics([r]) for f,r in by_form.items()},page_details=details,confidence_threshold=.25,iou_threshold=.5,drive_testdata_used=False,scope='Held-out generated documents; not real-camera accuracy')
    atomic(output,report);return report


def stage_assets(output):
    sys.path.insert(0,str(ROOT/'ota'))
    from build_release import asset_sources
    for relative,source in asset_sources().items():
        target=output/relative
        if source.suffix=='.onnx':link(source,target)
        else:
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)


def train_job(model,data,output,epochs,shared,state,save,phase):
    count=[0];window=[0.];initial_time=time.time()
    def start(trainer):
        state.update(status='training',phase=phase,batches_per_epoch=len(trainer.train_loader),epoch=0,confirmed_training_batches=0,training_started_at=time.time());save()
    def batch_end(trainer):
        count[0]+=1
        loss=float(trainer.loss.detach().cpu())
        if not math.isfinite(loss):raise RuntimeError('Non-finite training loss')
        if count[0]==10:
            torch.cuda.synchronize();window[0]=time.time()
        if count[0]==30:
            torch.cuda.synchronize();seconds=(time.time()-window[0])/20
            state.update(steady_seconds_per_batch=seconds,finite_loss=loss,confirmed_training_batches=count[0],estimated_job_seconds=seconds*state['batches_per_epoch']*epochs*1.3+180);save()
            print('TRAINING_CONFIRMED',json.dumps(state),flush=True)
        if count[0]%40==0:reserve()
    def epoch_end(trainer):
        state.update(epoch=trainer.epoch+1,confirmed_training_batches=count[0],elapsed_training_seconds=time.time()-initial_time);save()
    model.add_callback('on_train_start',start);model.add_callback('on_train_batch_end',batch_end);model.add_callback('on_train_epoch_end',epoch_end)
    rate=.001 if shared and phase=='pilot' else .0001 if phase=='pilot' else .0004
    model.train(data=str(data/'dataset.yaml'),epochs=epochs,project=str(output.parent),name=output.name,
                imgsz=1600 if shared else 1280,batch=4,device=0,workers=4,amp=True,cache=False,
                optimizer='AdamW',lr0=rate,lrf=.05,warmup_bias_lr=rate,
                cos_lr=True,warmup_epochs=1 if phase=='pilot' else 2,patience=25,
                mosaic=0.,mixup=0.,close_mosaic=0,degrees=6.,translate=.06,scale=.2,
                shear=1.5,perspective=.00015,fliplr=0.,flipud=0.,hsv_h=.012,hsv_s=.25,
                hsv_v=.35,erasing=0.,plots=False,save_period=-1,max_det=600,
                seed=20261224,deterministic=True)
    return output/'weights/best.pt'


def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=['pilot','long'],required=True);p.add_argument('--resume-pilot',action='store_true');a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1','Launch with run_on_arch.py'
    cv2.setNumThreads(1);torch.set_num_threads(4);reserve()
    data=a.data.resolve();out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    provenance=json.loads((data/'provenance.json').read_text())
    assert provenance['drive_testdata_used'] is False and provenance['source_groups_disjoint']
    previous={}
    if a.phase=='pilot' and a.resume_pilot and (out/'pilot_state.json').exists():
        previous=json.loads((out/'pilot_state.json').read_text())['jobs']
    state=dict(status='starting',phase=a.phase,pid=os.getpid(),started_at=time.time(),automatic_publication=False,drive_testdata_used=False,jobs={k:v for k,v in previous.items() if v['quality_gate_passed']},source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    def save():atomic(out/(a.phase+'_state.json'),state)
    save()
    try:
        if a.phase=='pilot':
            assets=out/'candidate_assets';stage_assets(assets)
            state['status']='upstream_geometry_gate';save()
            gate_path=out/'upstream/gate.json'
            if not gate_path.exists():
                with (out/'upstream.log').open('w') as log:
                    subprocess.run(['rtk','proxy','python','ai/scripts/camera_recovery_geometry_gate.py','--assets',str(assets),'--output',str(out/'upstream')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
            upstream=json.loads(gate_path.read_text())
            assert upstream['passed'] and len(upstream['results'])==24
            assert {r['form'] for r in upstream['results']}==set(FORMS)
        else:
            pilot=json.loads((out/'pilot_state.json').read_text())
            assert pilot['status']=='complete' and pilot['quality_gate_passed'],'Pilot gates must pass before long training'
            estimates={name:item['long_training_estimate_seconds'] for name,item in pilot['jobs'].items()}
            state.update(estimated_total_seconds=sum(estimates.values())+900,
                         estimated_finish_at=time.time()+sum(estimates.values())+900)
            save()
        jobs=['shared']+['MotherHistory','Pregnancy','RecordDetails','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']
        for name in jobs:
            if a.phase=='pilot' and name in state['jobs']:
                print('REUSE_PASSED_PILOT',name,flush=True)
                continue
            reserve();shared=name=='shared';job_data=data/'shared' if shared else data/'labels'/name
            state.update(job=name,status='preparing_job');save()
            job=out/name;job.mkdir(exist_ok=True)
            if a.phase=='pilot':
                job_data=subset(job_data,job/'pilot_data',384 if shared else 256,64 if shared else 32)
                checkpoint=initial('MotherHistory' if shared else name)
                epochs=20 if shared else 8
                if (job/'pilot').exists():
                    stamp=str(int(time.time()))
                    (job/'pilot').rename(job/('pilot_rejected_'+stamp))
                    for filename in ['pilot_baseline.json','pilot_validation.json']:
                        if (job/filename).exists():
                            shutil.copy2(job/filename,job/(stamp+'_'+filename))
            else:
                checkpoint=job/'pilot/weights/best.pt';epochs=120 if shared else 100
            model=YOLO(str(checkpoint))
            expected=yaml.safe_load((job_data/'dataset.yaml').read_text())['names']
            if not shared:assert model.names==expected,(name,'Class-channel mismatch')
            baseline=None
            if a.phase=='pilot' and not shared:
                baseline=evaluate(model,job_data,'val',job/'pilot_baseline.json')
            trained=train_job(model,job_data,job/a.phase,epochs,shared,state,save,a.phase)
            del model;gc.collect();torch.cuda.empty_cache()
            model=YOLO(str(trained));assert model.names==expected
            state['status']='evaluating';save()
            validation=evaluate(model,job_data,'val',job/(a.phase+'_validation.json'))
            test=None
            if a.phase=='pilot':
                if shared:
                    gate=all(validation['per_class'].get(str(c),{}).get('recall',0)>=.70 and validation['per_class'].get(str(c),{}).get('precision',0)>=.80 for c in (0,1))
                else:
                    gate=validation['all']['recall']>=max(.75,baseline['all']['recall']-.08) and validation['all']['precision']>=.9
            else:
                test=evaluate(model,job_data,'test',job/'long_test.json')
                gate=all(r['recall']>=.95 and r['precision']>=.95 for r in validation['per_class'].values())
                exported=Path(model.export(format='onnx',imgsz=1600 if shared else 1280,opset=17,simplify=True,dynamic=False,batch=1,device=0))
                # Verify executable ONNX output before staging the candidate.
                import onnxruntime as ort
                options=ort.SessionOptions();options.intra_op_num_threads=4;options.inter_op_num_threads=1
                session=ort.InferenceSession(str(exported),sess_options=options,providers=['CPUExecutionProvider'])
                input_=session.get_inputs()[0];result=session.run(None,{input_.name:np.zeros(input_.shape,np.float32)})
                assert all(np.isfinite(x).all() for x in result)
                target=out/'candidate_assets'/('models/structure_outline.onnx' if shared else 'forms/'+name+'/dayone_anchors.onnx')
                if target.exists():target.unlink()
                link(exported,target)
                atomic(job/'export.json',dict(path=str(exported),bytes=exported.stat().st_size,sha256=hashlib.sha256(exported.read_bytes()).hexdigest(),onnx_output_shapes=[list(x.shape) for x in result],classes=expected,quality_gate_passed=gate))
                del session,result
            full_data=data/'shared' if shared else data/'labels'/name
            batches=math.ceil(len(list((full_data/'images/train').glob('*.jpg')))/4)
            long_estimate=state['steady_seconds_per_batch']*batches*(120 if shared else 100)*1.30+180
            state['jobs'][name]=dict(status='complete',checkpoint=str(trained),quality_gate_passed=gate,
                                    validation=validation['all'],test=test['all'] if test else None,epochs=epochs,
                                    seconds_per_batch=state['steady_seconds_per_batch'],
                                    long_training_estimate_seconds=long_estimate)
            save();del model;gc.collect();torch.cuda.empty_cache()
            if a.phase=='pilot' and not gate:
                raise RuntimeError('Pilot quality gate failed for '+name+'; long training blocked')
        if a.phase=='long':
            state['status']='automatic_pipeline_replay';save()
            for camera_ in (False,True):
                command=['rtk','proxy','python','ai/scripts/camera_recovery_pipeline_check.py','--assets',str(out/'candidate_assets'),'--output',str(out/('camera_pipeline' if camera_ else 'reference_pipeline'))]
                if camera_:command.append('--camera')
                with (out/('camera_pipeline.log' if camera_ else 'reference_pipeline.log')).open('w') as log:
                    result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
                state['camera_pipeline_passed' if camera_ else 'reference_pipeline_passed']=result.returncode==0
            state['shared_outline_in_production_fusion']=False
        all_passed=all(j['quality_gate_passed'] for j in state['jobs'].values())
        if a.phase=='long':all_passed=all_passed and state['camera_pipeline_passed'] and state['reference_pipeline_passed']
        state.update(status='complete' if a.phase=='pilot' else 'complete_awaiting_review',quality_gate_passed=all_passed,completed_at=time.time());save()
    except BaseException as error:
        state.update(status='failed',error=repr(error));save();raise


if __name__=='__main__':main()
