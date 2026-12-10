#!/usr/bin/env python3
"""Bounded PP-OCRv6 pilot; export a candidate without touching Android assets."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import subprocess
import signal
import shutil
import collections
import time
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[2]
PADDLE=ROOT/'.tools/PaddleOCR'
PYTHON=ROOT/'.venv-paddle/bin/python'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=ROOT/'dataset/prepared/robust_form1_v2')
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/paddle_pilot')
    parser.add_argument('--epochs',type=int,default=2)
    parser.add_argument('--train-limit',type=int,default=1536)
    parser.add_argument('--validation-limit',type=int,default=256)
    parser.add_argument('--config',type=Path,default=ROOT/'ai/config/ppocrv6_shared_handwriting.yml')
    parser.add_argument('--dictionary',type=Path,default=PADDLE/'ppocr/utils/dict/ppocrv6_dict.txt')
    parser.add_argument('--replay-fraction',type=float,default=0.)
    parser.add_argument('--focus-source-kind',default='production_crop_replay')
    parser.add_argument('--source-mix',type=json.loads,help='Explicit fractions by source_kind plus other; balanced by font or real source document.')
    parser.add_argument('--image-height',type=int,choices=[48,64,96],default=48)
    parser.add_argument('--image-width',type=int,choices=[320,480,640,960])
    parser.add_argument('--batch-size',type=int,default=16)
    parser.add_argument('--exposure-budget',type=int,default=8192)
    parser.add_argument('--learning-rate',type=float,default=.00004)
    parser.add_argument('--ctc-only',action='store_true')
    parser.add_argument('--no-augmentation',action='store_true',help='Disable online RecAug; use for controlled diagnostics or already-augmented audited datasets.')
    parser.add_argument('--resize-mode',choices=['aspect','stretch'],default='aspect')
    parser.add_argument('--pipeline-augmentation',action='store_true')
    parser.add_argument('--preprocessing',choices=['raw','deskew','protected_deskew','detector_deskew'],default='raw',help='Production stage already applied to dataset images.')
    parser.add_argument('--initial',type=Path,default=ROOT/'ai/runs/standardized_pipeline/ppocrv6_corrected/best_accuracy')
    args=parser.parse_args()
    if not 1<=args.epochs<=3:
        raise SystemExit('Pilot is deliberately limited to 1–3 epochs; use the gated training workflow for long runs.')
    if not 1<=args.exposure_budget<=32768 or args.train_limit*args.epochs>args.exposure_budget:
        raise SystemExit('Pilot exceeds its explicit exposure budget (maximum 32768).')
    args.dataset=args.dataset.resolve(); args.output=args.output.resolve()
    args.output.mkdir(parents=True,exist_ok=True)
    config=yaml.safe_load(args.config.read_text())
    training_lines=(args.dataset/'train.txt').read_text().splitlines()
    stable_key=lambda line:hashlib.sha256(line.encode()).hexdigest()
    if args.source_mix:
        if args.replay_fraction: raise SystemExit('--source-mix and --replay-fraction are mutually exclusive.')
        if any(value<0 for value in args.source_mix.values()) or abs(sum(args.source_mix.values())-1)>1e-6:
            raise SystemExit('--source-mix fractions must be nonnegative and sum to one.')
        metadata=[json.loads(line) for line in (args.dataset/'manifest.jsonl').read_text().splitlines()]
        by_path={str(r['path']):r for r in metadata if r['split']=='train'}
        by_path.update({str(r['file_name']):r for r in metadata if r['split']=='train'})
        buckets=collections.defaultdict(lambda:collections.defaultdict(list))
        for line in training_lines:
            row=by_path[line.split('\t',1)[0]]
            kind=row.get('source_kind','other')
            bucket=kind if kind in args.source_mix else 'other'
            group=row['group'] if kind=='real_handwriting' else row['font']
            buckets[bucket][group].append(line)
        selected=[]
        for index,(kind,fraction) in enumerate(args.source_mix.items()):
            count=args.train_limit-len(selected) if index==len(args.source_mix)-1 else round(args.train_limit*fraction)
            groups={key:sorted(values,key=stable_key) for key,values in sorted(buckets[kind].items())}
            if count and not groups: raise SystemExit(f'No training examples in source bucket {kind}')
            keys=list(groups)
            for j in range(count):
                group=groups[keys[j%len(keys)]]
                selected.append(group[(j//len(keys))%len(group)])
        training_lines=selected
    elif args.replay_fraction:
        if not 0<=args.replay_fraction<=1: raise SystemExit('Replay fraction must be between 0 and 1.')
        metadata=[json.loads(line) for line in (args.dataset/'manifest.jsonl').read_text().splitlines()]
        replay_paths={r['file_name'] for r in metadata if r.get('source_kind')==args.focus_source_kind and r['split']=='train'}
        replay=sorted([line for line in training_lines if line.split('\t',1)[0] in replay_paths],key=stable_key)
        other=sorted([line for line in training_lines if line.split('\t',1)[0] not in replay_paths],key=stable_key)
        replay_count=int(args.train_limit*args.replay_fraction)
        selected_replay=[replay[index%len(replay)] for index in range(replay_count)] if replay else []
        training_lines=selected_replay+other[:args.train_limit-len(selected_replay)]
    else:
        training_lines=sorted(training_lines,key=stable_key)[:args.train_limit]
    train_manifest=args.output/'pilot_train.txt'
    train_manifest.write_text('\n'.join(training_lines)+'\n')
    config['Global'].update({'epoch_num':args.epochs,'pretrained_model':str(args.initial.resolve()),
        'checkpoints':None,'save_model_dir':str(args.output),'save_epoch_step':args.epochs,
        'eval_batch_step':[0,96],'print_batch_step':20,'cal_metric_during_train':True,
        'character_dict_path':str(args.dictionary.resolve()),'distributed':False,'max_text_length':40})
    for head in config['Architecture']['Head'].get('head_list',[]):
        if 'NRTRHead' in head:
            head['NRTRHead']['max_text_length']=40
    config['Optimizer']['lr'].update({'learning_rate':args.learning_rate,'warmup_epoch':0})
    config['Global']['ctc_only_pilot']=args.ctc_only
    config['Global']['ocr_resize_mode']=args.resize_mode
    config['Global']['pipeline_crop_augmentation']=args.pipeline_augmentation
    config['Global']['ocr_preprocessing']=args.preprocessing
    # Paddle's model construction still needs the auxiliary head dictionary.
    # The training wrapper disables its loss and gradients for CTC-only trials.
    config['Metric'].update(ignore_space=False,is_filter=False)
    image_width=args.image_width or round((320*args.image_height/48)/32)*32
    config['Global']['d2s_train_image_shape']=[3,args.image_height,image_width]
    validation_manifest=args.output/'pilot_val.txt'
    validation_source=args.dataset/('pilot_val.txt' if (args.dataset/'pilot_val.txt').exists() else 'val.txt')
    validation_lines=validation_source.read_text().splitlines()
    validation_manifest.write_text('\n'.join(sorted(validation_lines,key=lambda line:hashlib.sha256(line.encode()).hexdigest())[:args.validation_limit])+'\n')
    for split,filename in [('Train','pilot_train.txt'),('Eval','pilot_val.txt')]:
        config[split]['dataset']['data_dir']=str(args.dataset)
        config[split]['dataset']['label_file_list']=[str(train_manifest if split=='Train' else validation_manifest)]
        config[split]['loader']['num_workers']=2
    if args.no_augmentation:
        config['Train']['dataset']['transforms']=[t for t in config['Train']['dataset']['transforms'] if not any(name in t for name in ['RecConAug','RecAug'])]
    for transform in config['Train']['dataset']['transforms']:
        if 'RecConAug' in transform:
            transform['RecConAug']['prob']=0
            transform['RecConAug']['ext_data_num']=0
            transform['RecConAug']['max_text_length']=40
            transform['RecConAug']['image_shape']=[args.image_height,image_width,3]
        if 'RecAug' in transform:
            transform['RecAug']={'crop_prob':0,'reverse_prob':0,'tia_prob':.1,'blur_prob':.1,'noise_prob':.1,'jitter_prob':.1,'hsv_aug_prob':.1}
        if 'MultiLabelEncode' in transform:
            transform['MultiLabelEncode']['max_text_length']=40
    for transform in config['Eval']['dataset']['transforms']:
        if 'RecResizeImg' in transform:
            transform['RecResizeImg']['image_shape']=[3,args.image_height,image_width]
            transform['RecResizeImg']['padding']=args.resize_mode!='stretch'
    config['Train']['sampler']['scales']=[[image_width,args.image_height]]
    config['Train']['sampler']['first_bs']=args.batch_size
    config['Train']['loader']['batch_size_per_card']=args.batch_size
    path=args.output/'pilot_config.yml'; path.write_text(yaml.safe_dump(config,sort_keys=False))
    env=dict(os.environ); env['FLAGS_use_legacy_linear']='1'; env['OMP_NUM_THREADS']='2'
    env['FLAGS_conv_workspace_size_limit']='256'
    env['FLAGS_allocator_strategy']='auto_growth'
    start=time.time()
    state={'status':'pilot_training','epochs':args.epochs,'train_samples':len(training_lines),'started_at':start,'long_training':False,
           'exposure_budget':args.exposure_budget,'image_height':args.image_height,'ctc_only':args.ctc_only,
           'augmentation_disabled':args.no_augmentation}
    state['resize_mode']=args.resize_mode
    state['image_width']=image_width
    state['pipeline_augmentation']=args.pipeline_augmentation
    state['focus_source_kind']=args.focus_source_kind
    state['source_mix']=args.source_mix
    state['preprocessing']=args.preprocessing
    state_path=args.output/'state.json'
    state_path.write_text(json.dumps(state,indent=2)+'\n')
    def run(command):
        # Data-loader workers inherit the training process group. Kill the
        # whole group on timeout instead of leaving GPU/CPU workers orphaned.
        process=subprocess.Popen([str(x) for x in command],cwd=PADDLE,env=env,start_new_session=True)
        try:
            code=process.wait(timeout=600)
            if code: raise subprocess.CalledProcessError(code,command)
        finally:
            try: os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            if process.poll() is None:
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try: os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    process.wait()
    try:
        run([PYTHON,'-u',ROOT/'ai/scripts/train_paddle_weights_only.py','-c',path])
        inference=args.output/'inference'
        if args.image_height==48 and image_width==320:
            run([PYTHON,'tools/export_model.py','-c',path,'-o',f'Global.pretrained_model={args.output/"best_accuracy"}',f'Global.save_inference_dir={inference}'])
        else:
            run([PYTHON,ROOT/'ai/scripts/export_paddle_height.py','--config',path,'--checkpoint',args.output/'best_accuracy.pdparams',
                 '--output',inference,'--height',args.image_height])
        run([ROOT/'.venv-paddle/bin/paddle2onnx','--model_dir',inference,'--model_filename','inference.json',
             '--params_filename','inference.pdiparams','--save_file',inference/'recognizer.onnx','--opset_version','17','--enable_onnx_checker','True'])
        (inference/'input_configuration.json').write_text(json.dumps({'height':args.image_height,'width':image_width,
            'resize_mode':args.resize_mode,'preprocessing':args.preprocessing,
            'color':'BGR','normalization':'x/127.5 - 1',
            'ctc_classes':len(args.dictionary.read_text().splitlines())+2,
            'dictionary_sha256':hashlib.sha256(args.dictionary.read_bytes()).hexdigest()},indent=2)+'\n')
        shutil.copyfile(args.dictionary,inference/'ppocrv6_dict.txt')
        # Keep best weights and deployment artifacts. Discard only optimizer
        # states and redundant snapshots created by this completed pilot.
        for name in ['best_accuracy.pdopt','best_model/model.pdopt','best_model/model.pdparams',
                     'latest.pdopt','latest.pdparams',f'iter_epoch_{args.epochs}.pdopt',f'iter_epoch_{args.epochs}.pdparams']:
            (args.output/name).unlink(missing_ok=True)
        state.update(status='pilot_complete',elapsed_seconds=time.time()-start,model=str(inference/'recognizer.onnx'))
        state_path.write_text(json.dumps(state,indent=2)+'\n')
        print(json.dumps(state,indent=2),flush=True)
    except BaseException as error:
        state.update(status='failed',error=repr(error),elapsed_seconds=time.time()-start)
        state_path.write_text(json.dumps(state,indent=2)+'\n')
        raise


if __name__=='__main__':
    main()
