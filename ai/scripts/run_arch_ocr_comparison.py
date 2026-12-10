#!/usr/bin/env python3
"""Compare a bounded mobile OCR candidate only after raw upstream qualification."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import argparse
from qualify_arch_upstream import qualify

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT/'ai/runs/arch_recovery'
BACKUP = Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--wait-for-upstream',action='store_true');args=parser.parse_args()
    if args.wait_for_upstream:
        deadline=time.time()+2400
        while True:
            path=WORK/'adapted_upstream_state.json'
            stage=json.loads(path.read_text()).get('status','') if path.exists() else ''
            if stage=='upstream_passed':break
            if stage in {'failed_no_ocr_started','upstream_needs_fixes_no_ocr_started'}:
                raise SystemExit('Upstream failed; no OCR started')
            if time.time()>deadline:raise TimeoutError('Upstream qualification still pending')
            time.sleep(5)
    qualification=qualify(clean=True,output_prefix='adapted')
    if not all(r['passed'] for r in qualification.values()):
        raise SystemExit('Upstream crop, checkbox, or blank-field qualification failed; no OCR started')
    upstream=json.loads((WORK/'adapted_upstream_state.json').read_text())
    if upstream['status']!='upstream_passed':
        raise SystemExit('Raw-photo upstream has not passed; no OCR is allowed to start')
    state=dict(status='baseline_crop_benchmarks', long_training=False, arch_only=True, started_at=time.time())
    def run(name,command,timeout=1200):
        if shutil.disk_usage(ROOT).free<12*1024**3:
            raise RuntimeError('Stopped: Arch reserve below 12 GiB; ask user for cleanup')
        state['status']=name
        (WORK/'ocr_comparison_state.json').write_text(json.dumps(state,indent=2))
        with (WORK/(name+'.log')).open('w') as log:
            subprocess.run([str(v) for v in command],cwd=ROOT,stdout=log,
                           stderr=subprocess.STDOUT,check=True,timeout=timeout)
    try:
        baselines={'balanced64':BACKUP/'grid-balanced-ocr-trial/pilot/best_accuracy.pdparams',
                   'existing_app':ROOT/'app/src/main/assets/models/ppocrv6/recognizer.onnx'}
        for model_name,baseline in baselines.items():
            for cohort in ['grid','real','target']:
                name='baseline_'+model_name+'_'+cohort
                command=[ROOT/'.venv-paddle/bin/python' if model_name=='balanced64' else sys.executable,ROOT/'ai/scripts/benchmark_mobile_ocr.py',
                    '--engine','paddle_dynamic' if model_name=='balanced64' else 'paddle','--model',baseline,
                    '--manifest',WORK/('adapted_'+cohort+'_upstream/evaluation_manifest.jsonl'),
                    '--modes','detector_deskew','--limit',128 if model_name=='existing_app' else 1000,
                    '--output',WORK/(name+'.json')]
                if model_name=='balanced64':command+=['--paddle-config',BACKUP/'grid-balanced-ocr-trial/pilot/pilot_config.yml']
                else:command+=['--conditions','clean']
                run(name,command)
        for cohort in ['grid','real','target']:
            name='baseline_font64_latin_'+cohort
            run(name,[ROOT/'.venv-paddle/bin/python',ROOT/'ai/scripts/benchmark_mobile_ocr.py',
                '--engine','paddle_dynamic','--model',BACKUP/'latin-font64-checkpoint/initial.pdparams',
                '--paddle-config',BACKUP/'latin-font64-checkpoint/input_config.yml',
                '--dictionary',BACKUP/'latin-font64-checkpoint/ppocrv6_dict.txt',
                '--manifest',WORK/('adapted_'+cohort+'_upstream/evaluation_manifest.jsonl'),
                '--modes','detector_deskew','--limit',1000,'--output',WORK/(name+'.json')])
        output=WORK/'latin_corrected_camera_trial'
        deadline=time.time()+2400
        while True:
            path=WORK/'clean_curriculum_state.json'
            stage=json.loads(path.read_text()).get('status','') if path.exists() else ''
            if stage=='clean_curriculum_ready_after_upstream_passed':break
            if stage=='failed_no_ocr_started':raise RuntimeError('Curriculum preparation failed; no OCR training started')
            if time.time()>deadline:raise TimeoutError('Corrected training curriculum not ready')
            time.sleep(5)
        run('bounded_latin_trial',[sys.executable,ROOT/'ai/scripts/run_balanced_camera_ocr_trial.py',
            '--curriculum',WORK/'clean_camera_ocr_curriculum',
            '--initial',BACKUP/'latin-font64-checkpoint/initial.pdparams',
            '--config',BACKUP/'latin-font64-checkpoint/input_config.yml',
            '--dictionary',BACKUP/'latin-font64-checkpoint/ppocrv6_dict.txt',
            '--handwriting',WORK/'clean_detector_trial/weights/best.onnx',
            '--grid-pages',WORK/'clean_grid_val',
            '--broad-pages',WORK/'clean_real_val',
            '--extra-pages',WORK/'clean_target_val',
            '--grid-crops',WORK/'adapted_grid_upstream',
            '--broad-crops',WORK/'adapted_real_upstream',
            '--extra-crops',WORK/'adapted_target_upstream/evaluation_manifest.jsonl',
            '--real-manifest',WORK/'paired-corrected-real-word-validation512.jsonl',
            '--upstream-audits',*[WORK/('adapted_'+c+'_upstream/upstream_audit.json') for c in ['grid','real','target']],
            '--epochs',2,'--train-limit',12288,'--image-width',960,
            '--no-augmentation','--output',output],timeout=7200)
        state['status']='bounded_trial_and_automated_tests_complete_no_promotion'
    except BaseException as error:
        state.update(status='failed',error=repr(error))
        raise
    finally:
        state['elapsed_seconds']=time.time()-state['started_at']
        (WORK/'ocr_comparison_state.json').write_text(json.dumps(state,indent=2))


if __name__=='__main__':
    main()
