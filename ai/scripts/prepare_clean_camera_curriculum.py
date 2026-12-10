#!/usr/bin/env python3
"""Build supervision from actual detector crops on the corrected clean forms."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'
BACKUP=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')


def main():
    state=dict(status='waiting_for_clean_training_forms',started_at=time.time(),ocr_started=False,arch_only=True)
    def run(name,command):
        if shutil.disk_usage(ROOT).free<12*1024**3:
            raise RuntimeError('Arch reserve below 12 GiB; ask user for cleanup')
        with (WORK/(name+'.log')).open('w') as log:
            subprocess.run([str(v) for v in command],cwd=ROOT,stdout=log,
                           stderr=subprocess.STDOUT,check=True,timeout=2400)
    def crops(cohort):
        dataset=WORK/('clean_'+cohort+'_train')
        deadline=time.time()+2400
        while not (dataset/'report.json').exists():
            if time.time()>deadline:raise TimeoutError('Training forms not generated: '+cohort)
            generator=WORK/'clean_regeneration_state.json'
            if generator.exists() and json.loads(generator.read_text())['status']=='failed_no_ocr':
                raise RuntimeError('Clean cohort generation failed')
            time.sleep(5)
        if json.loads((dataset/'report.json').read_text()).get('blank_reference_version')!='paper_restored_fields_v2':
            raise ValueError('Unqualified synthesis reference')
        run('adapted_'+cohort+'_train_crops',[sys.executable,ROOT/'ai/scripts/prepare_camera_pipeline_crops.py',
            '--dataset',dataset,'--handwriting',WORK/'clean_detector_trial/weights/best.onnx',
            '--output',WORK/('adapted_'+cohort+'_train_crops'),'--splits','train','--padding',.75,
            '--assets',WORK/'clean_detector_assets','--field-refinement','--registered-template-geometry'])
    try:
        (WORK/'clean_curriculum_state.json').write_text(json.dumps(state,indent=2))
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(crops,['grid','real','target']))
        deadline=time.time()+2400
        while True:
            path=WORK/'adapted_upstream_state.json'
            qualification=json.loads(path.read_text()) if path.exists() else {}
            status=qualification.get('status','')
            if status=='upstream_passed':break
            if status in {'failed_no_ocr_started','upstream_needs_fixes_no_ocr_started'}:
                raise RuntimeError('Upstream needs fixes; no OCR curriculum/training accepted')
            if time.time()>deadline:raise TimeoutError('Upstream qualification not complete')
            time.sleep(5)
        # The raw audit rows preserve every consumed crop, including bad ones.
        # Curriculum construction will filter training labels, never evaluation.
        for cohort in ['grid','real','target']:
            target=WORK/('adapted_'+cohort+'_upstream/manifest.jsonl')
            target.write_text((target.parent/'evaluation_manifest.jsonl').read_text())
        state['status']='assembling_corrected_curriculum'
        (WORK/'clean_curriculum_state.json').write_text(json.dumps(state,indent=2))
        run('clean_curriculum_assembly',[sys.executable,ROOT/'ai/scripts/prepare_pipeline_real_curriculum.py',
            '--base',WORK/'aligned-real-camera-ocr-curriculum',
            '--training-crops',*[WORK/('adapted_'+c+'_train_crops') for c in ['grid','real','target']],
            '--evaluation-crops',WORK/'adapted_grid_upstream',
            '--additional-evaluation-crops',WORK/'adapted_real_upstream',WORK/'adapted_target_upstream',
            '--output',WORK/'clean_camera_ocr_curriculum','--preprocessing','detector_deskew',
            '--include-all-target-fonts','--reuse-preprocessed-base'])
        state['status']='clean_curriculum_ready_after_upstream_passed'
    except BaseException as error:
        state.update(status='failed_no_ocr_started',error=repr(error))
        raise
    finally:
        state['elapsed_seconds']=time.time()-state['started_at']
        (WORK/'clean_curriculum_state.json').write_text(json.dumps(state,indent=2))


if __name__=='__main__':main()
