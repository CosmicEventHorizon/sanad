#!/usr/bin/env python3
"""Unattended bounded trial plus complete pipeline tests; never starts long training."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data-root',type=Path,required=True)
    p.add_argument('--name',default='pipeline-real-trial-v1')
    p.add_argument('--initial',type=Path,required=True)
    p.add_argument('--base-real',default='real-handwriting-lines-v1')
    p.add_argument('--extra-real',nargs='*',default=[])
    p.add_argument('--crop-suffix',default='')
    p.add_argument('--preprocessing',choices=['deskew','protected_deskew'],default='protected_deskew')
    p.add_argument('--checkbox-threshold',type=float,default=.75)
    args=p.parse_args(); data=args.data_root.resolve(); output=data/args.name
    if output.exists(): raise SystemExit(f'Refusing to overwrite {output}')
    output.mkdir(); started=time.time()
    state={'status':'waiting_for_detector_crops','long_training':False,'started_at':started,
           'maximum_training_exposures':32768,'maximum_training_subprocess_seconds':600,
           'automatic_android_promotion':False}
    def status(value):
        state.update(status=value,elapsed_seconds=time.time()-started)
        (output/'state.json').write_text(json.dumps(state,indent=2)+'\n')
    def run(command,name):
        with (output/(name+'.log')).open('w') as log:
            subprocess.run([str(x) for x in command],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
    try:
        status('waiting_for_detector_crops')
        folders=[data/(name+args.crop_suffix) for name in ['broad-camera-training-crops','probe-camera-training-crops','broad-camera-complete-validation-crops']]
        inputs=[folder/'detection_audit.json' for folder in folders]
        prerequisites=inputs+[data/args.base_real/'report.json']+[data/name/'report.json' for name in args.extra_real]
        while not all(path.exists() for path in prerequisites):
            if time.time()-started>1800: raise TimeoutError('Detector crop preparation did not finish within 30 minutes.')
            time.sleep(2)
        audit=json.loads(inputs[-1].read_text())
        if audit['expected_fields']<500 or audit['complete_glyph_crop_recall']<.99:
            raise RuntimeError('Upstream crop qualification failed; no OCR training started.')
        status('aligning_ocr_curriculum')
        curriculum=output/'curriculum'
        run(['python',ROOT/'ai/scripts/prepare_pipeline_real_curriculum.py',
             '--base',data/args.base_real,'--training-crops',folders[0],folders[1],
             '--evaluation-crops',folders[2],'--output',curriculum,'--preprocessing',args.preprocessing,
             '--extra-real',*[data/name/'real_handwriting_manifest.jsonl' for name in args.extra_real]],'prepare')
        status('bounded_ocr_pilot')
        pilot=output/'pilot'
        run(['python',ROOT/'ai/scripts/run_mobile_ocr_pilot.py','--dataset',curriculum,'--output',pilot,
             '--epochs','2','--train-limit','16384','--exposure-budget','32768',
             '--validation-limit','512','--source-mix',json.dumps({'production_crop_replay':.5,'real_handwriting':.3,'other':.2}),
             '--ctc-only','--resize-mode','aspect','--preprocessing',args.preprocessing,
             '--learning-rate','.00006','--initial',args.initial.resolve()],'pilot')
        if json.loads((pilot/'state.json').read_text())['status']!='pilot_complete': raise RuntimeError('Pilot did not complete/export.')
        status('ocr_comparisons')
        paddle=ROOT/'.venv-paddle/bin/python'
        for name,model,config in [('baseline',Path('/tmp/sanad-font-coverage-ctc-pilot/best_accuracy.pdparams'),Path('/tmp/sanad-font-coverage-ctc-pilot/pilot_config.yml')),
                                  ('candidate',pilot/'best_accuracy.pdparams',pilot/'pilot_config.yml')]:
            run([paddle,ROOT/'ai/scripts/benchmark_mobile_ocr.py','--manifest',folders[2]/'evaluation_manifest.jsonl',
                 '--limit','100000','--modes',args.preprocessing,'--conditions','clean','camera','hard',
                 '--engine','paddle_dynamic','--paddle-config',config,'--model',model,
                 '--output',output/(name+'_form1.json')],name+'_form1')
        run([paddle,ROOT/'ai/scripts/benchmark_mobile_ocr.py','--manifest',data/args.base_real/'real_handwriting_manifest.jsonl',
             '--limit','512','--modes','raw','--conditions','clean','camera','hard',
             '--engine','paddle_dynamic','--paddle-config',pilot/'pilot_config.yml','--model',pilot/'best_accuracy.pdparams',
             '--output',output/'candidate_real_handwriting.json'],'real_handwriting')
        status('complete_raw_pipeline_test')
        assets=output/'candidate_assets'
        run(['python',ROOT/'ai/scripts/stage_ocr_candidate.py','--recognizer',pilot/'inference/recognizer.onnx',
             '--handwriting',data/'broad-handwriting-pilot/weights/best.onnx','--output',assets,
             '--preprocessing',args.preprocessing,'--checkbox-threshold',args.checkbox_threshold],'stage')
        run(['python',ROOT/'ai/scripts/evaluate_camera_form1_pipeline.py','--assets',assets,
             '--dataset',data/'broad-camera-complete-validation-pages','--output',output/'full_pipeline'],'full_pipeline')
        status('bounded_trial_and_tests_complete_not_production_qualified')
    except BaseException as error:
        state['error']=repr(error); status('failed'); raise


if __name__=='__main__': main()
