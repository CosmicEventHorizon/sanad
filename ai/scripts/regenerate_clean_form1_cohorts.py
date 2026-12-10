#!/usr/bin/env python3
"""Rebuild camera training/validation forms after removing specimen ink ghosts."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'
BACKUP=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')


def main():
    grid=json.loads((BACKUP/'camera-grid-validation-pages-sift/report.json').read_text())['font_families']
    jobs=[('clean_grid_val',74,70000,'val',1.,grid,False),
          ('clean_real_val',66,180000,'val',.3,['allura'],True),
          ('clean_target_val',16,200000,'val',.5,['parisienne','nothingyoucoulddo'],False),
          ('clean_grid_train',148,60000,'train',.8,grid,False),
          ('clean_real_train',120,170000,'train',.3,['allura'],True),
          ('clean_target_train',24,160000,'train',.5,['parisienne','nothingyoucoulddo'],False)]
    state=dict(status='regenerating_clean_references_no_ocr',started_at=time.time(),
               arch_only=True,blank_reference_version='paper_restored_fields_v2',jobs={})
    lock=threading.Lock()
    def record(name,status):
        with lock:
            state['jobs'][name]=status
            (WORK/'clean_regeneration_state.json').write_text(json.dumps(state,indent=2))
    def generate(job):
        name,count,index,split,noise,fonts,real=job
        if shutil.disk_usage(ROOT).free<12*1024**3:
            raise RuntimeError('Arch free space below reserve; ask user for cleanup')
        existing=WORK/name/'report.json'
        if existing.exists():
            report=json.loads(existing.read_text())
            if report.get('blank_reference_version')!='paper_restored_fields_v2' or report['prepared_pages']!=count*2 or report['upstream_failures']:
                raise RuntimeError('Existing cohort needs explicit repair: '+name)
            record(name,'generated_and_relabelled')
            return
        record(name,'generating')
        command=[sys.executable,ROOT/'ai/scripts/prepare_camera_form1_v2.py','--pages',count,
            '--start-index',index,'--split-override',split,'--camera-grid-probability',noise,
            '--font-families',*fonts,'--novel-text','--complete-evaluation','--output',WORK/name]
        if real:
            command+=['--real-handwriting-manifests',
                WORK/'real-handwriting-isolated-words-v5/real_handwriting_manifest.jsonl',
                WORK/'real-handwriting-isolated-lines-v5/real_handwriting_manifest.jsonl',
                '--real-handwriting-fraction',.95]
        with (WORK/(name+'.log')).open('w') as log:
            subprocess.run([str(v) for v in command],cwd=ROOT,stdout=log,
                           stderr=subprocess.STDOUT,check=True,timeout=1800)
        report=json.loads((WORK/name/'report.json').read_text())
        if report['prepared_pages']!=count*2 or report['upstream_failures']:
            raise RuntimeError('Incomplete camera cohort '+name)
        record(name,'generated_and_relabelled')
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(generate,jobs))
        state['status']='clean_cohorts_generated_upstream_audit_required_before_ocr'
    except BaseException as error:
        state.update(status='failed_no_ocr',error=repr(error))
        raise
    finally:
        state['elapsed_seconds']=time.time()-state['started_at']
        (WORK/'clean_regeneration_state.json').write_text(json.dumps(state,indent=2))


if __name__=='__main__': main()
