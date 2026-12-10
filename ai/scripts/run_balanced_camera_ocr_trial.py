"""Bounded balanced OCR trial followed by automated complete-pipeline tests.

This never launches long training and never changes Android assets.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parents[2]


def main():
    p=argparse.ArgumentParser()
    for name in ['curriculum','initial','handwriting','grid-pages','broad-pages','grid-crops','broad-crops','real-manifest','output']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--config',type=Path)
    p.add_argument('--dictionary',type=Path)
    p.add_argument('--upstream-audits',type=Path,nargs='+',default=[])
    p.add_argument('--epochs',type=int,default=3)
    p.add_argument('--train-limit',type=int,default=10912)
    p.add_argument('--validation-limit',type=int,default=618)
    p.add_argument('--learning-rate',type=float,default=.00004)
    p.add_argument('--source-mix',type=json.loads,default={'real_handwriting':.25,'production_crop_replay':.65,'other':.1})
    p.add_argument('--extra-crops',type=Path,nargs='*',default=[])
    p.add_argument('--extra-pages',type=Path,nargs='*',default=[])
    p.add_argument('--no-augmentation',action='store_true')
    p.add_argument('--image-width',type=int,choices=[640,960],default=960)
    args=p.parse_args(); output=args.output.resolve(); output.mkdir(parents=True,exist_ok=True)
    if (output/'pilot').exists(): raise SystemExit('Refusing to overwrite an existing pilot')
    data=json.loads((args.curriculum/'report.json').read_text())
    audit_path=args.grid_crops/'upstream_audit.json'
    if not audit_path.exists(): audit_path=args.grid_crops/'detection_audit.json'
    audit=json.loads(audit_path.read_text())
    if not data['source_groups_disjoint'] or data['preprocessing']!='detector_deskew':
        raise SystemExit('Curriculum must have disjoint groups and the audited crop preprocessing')
    if audit['complete_glyph_crop_recall']<.99: raise SystemExit('Upstream full-glyph crop coverage below 99%')
    if args.epochs*args.train_limit>32768:
        raise SystemExit('Bounded trial exposure limit is 32768')
    for path in args.upstream_audits:
        result=json.loads(path.read_text())
        if not result['passed'] or result.get('ocr_run',True):
            raise SystemExit('Raw upstream audit must pass before OCR: '+str(path))
    env=dict(os.environ,FLAGS_use_legacy_linear='1',OMP_NUM_THREADS='2',
             FLAGS_conv_workspace_size_limit='256',FLAGS_allocator_strategy='auto_growth')
    state={'status':'prepared','long_training':False,'automatic_android_promotion':False,
        'maximum_training_exposures':args.epochs*args.train_limit,'maximum_training_subprocess_seconds':600,
        'source_mix':args.source_mix,
        'started_at':time.time(),'commands':[]}
    state_lock=threading.Lock()
    def run(name,command,timeout=1800):
        if shutil.disk_usage(ROOT).free<12*1024**3:
            raise RuntimeError('Stopped at 12 GiB Arch free-space reserve; ask user for cleanup')
        with state_lock:
            state['status']=name; state['commands'].append([str(x) for x in command])
            temporary=output/'state.json.tmp'
            temporary.write_text(json.dumps(state,indent=2));temporary.replace(output/'state.json')
        with (output/(name+'.log')).open('w') as log:
            subprocess.run([str(x) for x in command],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=timeout)
    try:
        pilot=output/'pilot'
        command=[sys.executable,ROOT/'ai/scripts/run_mobile_ocr_pilot.py',
            '--dataset',args.curriculum,'--output',pilot,'--initial',args.initial,
            '--epochs',args.epochs,'--train-limit',args.train_limit,'--exposure-budget',args.epochs*args.train_limit,'--validation-limit',args.validation_limit,
            '--source-mix',json.dumps(state['source_mix']),'--image-height',64,'--image-width',args.image_width,
            '--resize-mode','aspect','--preprocessing','detector_deskew','--learning-rate',args.learning_rate,'--ctc-only']
        if args.config: command+=['--config',args.config]
        if args.dictionary: command+=['--dictionary',args.dictionary]
        if args.no_augmentation: command+=['--no-augmentation']
        run('bounded_training',command,timeout=1200)
        for name,manifest,mode,limit in [('broad_crop_benchmark',args.broad_crops/'evaluation_manifest.jsonl','detector_deskew',1000),
                                        ('grid_crop_benchmark',args.grid_crops/'evaluation_manifest.jsonl','detector_deskew',1000),
                                        ('real_word_benchmark',args.real_manifest,'raw',512)]+[
                                        ('extra_crop_benchmark_'+str(i),path,'detector_deskew',1000) for i,path in enumerate(args.extra_crops)]:
            command=[ROOT/'.venv-paddle/bin/python',ROOT/'ai/scripts/benchmark_mobile_ocr.py',
                '--engine','paddle_dynamic','--model',pilot/'best_accuracy.pdparams',
                '--paddle-config',pilot/'pilot_config.yml','--manifest',manifest,'--modes',mode,
                '--limit',limit,'--output',output/(name+'.json')]
            if args.dictionary: command+=['--dictionary',args.dictionary]
            run(name,command,timeout=600)
        assets=output/'candidate_assets'
        run('stage_candidate',[sys.executable,ROOT/'ai/scripts/stage_ocr_candidate.py',
            '--recognizer',pilot/'inference/recognizer.onnx','--handwriting',args.handwriting,
            '--output',assets,'--preprocessing','detector_deskew','--checkbox-threshold',.75,'--field-refinement','--local-confidence',.3])
        datasets=[('full_grid_pipeline',args.grid_pages),('full_broad_pipeline',args.broad_pages)]+[
            ('extra_full_pipeline_'+str(i),path) for i,path in enumerate(args.extra_pages)]
        seen=set()
        unique=[]
        for name,pages in datasets:
            if str(pages.resolve()) in seen: continue
            seen.add(str(pages.resolve()))
            unique.append((name,pages))
        def evaluate(item):
            name,pages=item
            run(name,[sys.executable,ROOT/'ai/scripts/evaluate_camera_form1_pipeline.py',
                '--assets',assets,'--dataset',pages,'--output',output/name],timeout=2400)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(evaluate,unique))
        state['status']='bounded_trial_and_full_tests_complete_not_production_qualified'
    except BaseException as error:
        state.update(status='failed',error=repr(error)); raise
    finally:
        state['elapsed_seconds']=time.time()-state['started_at']
        (output/'state.json').write_text(json.dumps(state,indent=2))


if __name__=='__main__': main()
