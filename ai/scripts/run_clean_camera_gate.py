#!/usr/bin/env python3
"""Audit freshly generated references, with no OCR model or training loaded."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import argparse
from qualify_arch_upstream import qualify

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--assets',type=Path,default=WORK/'upstream_assets');parser.add_argument('--output-prefix',default='clean');args=parser.parse_args()
    state=dict(status='waiting_for_clean_cohorts',started_at=time.time(),ocr_started=False,arch_only=True,jobs={})
    lock=threading.Lock()
    def save(cohort,status):
        with lock:
            state['jobs'][cohort]=status
            (WORK/(args.output_prefix+'_upstream_state.json')).write_text(json.dumps(state,indent=2))
    def audit(cohort):
        dataset=WORK/('clean_'+cohort+'_val')
        save(cohort,'waiting_for_generated_labels')
        deadline=time.time()+2400
        while not (dataset/'report.json').exists():
            if time.time()>deadline:raise TimeoutError('Generator has not finished '+cohort)
            generator=WORK/'clean_regeneration_state.json'
            if generator.exists() and json.loads(generator.read_text())['status']=='failed_no_ocr':
                raise RuntimeError('Clean cohort generation failed')
            time.sleep(5)
        if json.loads((dataset/'report.json').read_text()).get('blank_reference_version')!='paper_restored_fields_v2':
            raise ValueError('Incorrect reference version')
        if shutil.disk_usage(ROOT).free<12*1024**3:
            raise RuntimeError('Arch reserve below 12 GiB; ask user for cleanup')
        save(cohort,'auditing_all_raw_photos_without_ocr')
        with (WORK/(args.output_prefix+'_'+cohort+'_upstream.log')).open('w') as log:
            subprocess.run([sys.executable,str(ROOT/'ai/scripts/audit_raw_camera_upstream.py'),
                '--dataset',str(dataset),'--assets',str(args.assets),
                '--output',str(WORK/(args.output_prefix+'_'+cohort+'_upstream'))],cwd=ROOT,
                stdout=log,stderr=subprocess.STDOUT,check=True,timeout=2400)
        save(cohort,'raw_audit_complete')
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(audit,['grid','real','target']))
        results=qualify(clean=True,output_prefix=args.output_prefix)
        (WORK/(args.output_prefix+'_upstream_qualification.json')).write_text(json.dumps(results,indent=2))
        state['results']=results
        state['status']='upstream_passed' if all(r['passed'] for r in results.values()) else 'upstream_needs_fixes_no_ocr_started'
    except BaseException as error:
        state.update(status='failed_no_ocr_started',error=repr(error))
        raise
    finally:
        state['elapsed_seconds']=time.time()-state['started_at']
        (WORK/(args.output_prefix+'_upstream_state.json')).write_text(json.dumps(state,indent=2))


if __name__=='__main__':main()
