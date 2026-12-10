#!/usr/bin/env python3
"""Unattended OCR training/export/testing, permitted only by measured pilot gates."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[2]
PYTHON=ROOT/'.venv-paddle/bin/python'
PADDLE=ROOT/'.tools/PaddleOCR'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--qualification',type=Path,default=ROOT/'ai/runs/ocr_recovery/qualification.json')
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/ocr_recovery/qualified_training')
    parser.add_argument('--epochs',type=int,default=40)
    args=parser.parse_args()
    report=json.loads(args.qualification.read_text())
    if report.get('long_training_qualified') is not True:
        reasons='\n'.join('- '+x for x in report.get('long_training_disqualifiers',[]))
        raise SystemExit('Long training has not been qualified. No job started.\n'+reasons)
    dataset=Path(report['ocr_dataset'])
    manifest=dataset/'manifest.jsonl'
    actual=hashlib.sha256(manifest.read_bytes()).hexdigest()
    if actual!=report['ocr_manifest_sha256']:
        raise SystemExit('Dataset changed since qualification; rerun the pilot gates.')
    model_path=Path(report['selected_for_further_experiments']['model'])
    if not model_path.is_absolute(): model_path=ROOT/model_path
    pilot=model_path.parent.parent
    config=yaml.safe_load((pilot/'pilot_config.yml').read_text())
    config['Global']['ocr_preprocessing']=report.get('ocr_preprocessing',config['Global'].get('ocr_preprocessing','raw'))
    output=args.output.resolve()
    if output.exists(): raise SystemExit(f'Refusing to overwrite a training run: {output}')
    output.mkdir(parents=True)
    config['Global'].update(epoch_num=args.epochs,pretrained_model=str(pilot/'best_accuracy'),
                            save_model_dir=str(output),save_epoch_step=args.epochs,eval_batch_step=[0,200])
    config['Optimizer']['lr'].update(learning_rate=.00002,warmup_epoch=1)
    config['Train']['dataset']['label_file_list']=[str(dataset/'train.txt')]
    config['Eval']['dataset']['label_file_list']=[str(dataset/('pilot_val.txt' if (dataset/'pilot_val.txt').exists() else 'val.txt'))]
    config_path=output/'config.yml'; config_path.write_text(yaml.safe_dump(config,sort_keys=False))
    env=dict(os.environ); env['FLAGS_use_legacy_linear']='1'; env['OMP_NUM_THREADS']='2'
    env['FLAGS_conv_workspace_size_limit']='256'
    env['FLAGS_allocator_strategy']='auto_growth'
    started=time.time(); state={'status':'training','started_at':started,'long_training':True,'epochs':args.epochs,
                               'automatic_android_promotion':False,'qualification':str(args.qualification.resolve())}
    def write_state():
        state['elapsed_seconds']=time.time()-started
        (output/'state.json').write_text(json.dumps(state,indent=2)+'\n')
    def run(command,cwd=PADDLE):
        subprocess.run([str(x) for x in command],cwd=cwd,env=env,check=True)
    write_state()
    try:
        with (output/'training.log').open('w') as log:
            subprocess.run([str(PYTHON),'-u',str(ROOT/'ai/scripts/train_paddle_weights_only.py'),'-c',str(config_path)],
                           cwd=PADDLE,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        state['status']='exporting'; write_state()
        inference=output/'inference'
        height=config['Global'].get('d2s_train_image_shape',[3,48,320])[1]
        if config['Global'].get('d2s_train_image_shape',[3,48,320])[1:]==[48,320]:
            run([PYTHON,'tools/export_model.py','-c',config_path,'-o',f'Global.pretrained_model={output/"best_accuracy"}',f'Global.save_inference_dir={inference}'])
        else:
            run([PYTHON,ROOT/'ai/scripts/export_paddle_height.py','--config',config_path,'--checkpoint',output/'best_accuracy.pdparams',
                 '--output',inference,'--height',height])
        run([ROOT/'.venv-paddle/bin/paddle2onnx','--model_dir',inference,'--model_filename','inference.json',
             '--params_filename','inference.pdiparams','--save_file',inference/'recognizer.onnx','--opset_version','17','--enable_onnx_checker','True'])
        (inference/'input_configuration.json').write_text(json.dumps({'height':height,
            'width':config['Global'].get('d2s_train_image_shape',[3,48,320])[2],
            'resize_mode':config['Global'].get('ocr_resize_mode','aspect'),'color':'BGR',
            'preprocessing':config['Global'].get('ocr_preprocessing','raw'),
            'normalization':'x/127.5 - 1'},indent=2)+'\n')
        state['status']='automated_tests'; write_state()
        for split in ['val','test']:
            run([PYTHON,ROOT/'ai/scripts/benchmark_mobile_ocr.py','--manifest',manifest,'--split',split,
                 '--model',inference/'recognizer.onnx','--dictionary',config['Global']['character_dict_path'],
                 '--limit','100000','--modes','raw','--conditions','clean','camera','hard',
                 '--output',output/f'{split}_stress_test.json'],cwd=ROOT)
        if report.get('pipeline_evaluation_dataset') and report.get('handwriting_model'):
            assets=output/'candidate_assets'
            run([ROOT/'.venv/bin/python' if (ROOT/'.venv/bin/python').exists() else 'python',
                 ROOT/'ai/scripts/stage_ocr_candidate.py','--recognizer',inference/'recognizer.onnx',
                 '--handwriting',report['handwriting_model'],'--output',assets,
                 '--padding',str(report.get('handwriting_crop_padding',.75)),
                 '--preprocessing',config['Global'].get('ocr_preprocessing','raw')],cwd=ROOT)
            run(['python',ROOT/'ai/scripts/evaluate_camera_form1_pipeline.py','--assets',assets,
                 '--dataset',report['pipeline_evaluation_dataset'],'--output',output/'full_raw_pipeline_evaluation'],cwd=ROOT)
        state.update(status='complete_candidate_awaiting_release_validation',model=str(inference/'recognizer.onnx'))
        write_state()
    except BaseException as error:
        state.update(status='failed',error=repr(error)); write_state(); raise


if __name__=='__main__': main()
