#!/usr/bin/env python3
"""Durable, space-limited upstream qualification before any new OCR trial."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'ai/runs/arch_recovery'


def main():
    state = dict(status='starting', started_at=time.time(), ocr_started=False, arch_only=True)
    def save():
        (WORK/'upstream_state.json').write_text(json.dumps(state, indent=2))
    def run(name, command):
        if shutil.disk_usage(ROOT).free < 12*1024**3:
            raise RuntimeError('Below 12 GiB Arch reserve: ask user for cleanup')
        state['status'] = name
        save()
        with (WORK/(name+'.log')).open('w') as log:
            subprocess.run([str(v) for v in command], cwd=ROOT, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=2400)
    try:
        for cohort, dataset in [('grid','camera-grid-validation-pages-guarded'),
                ('real','corrected-human-form-val-pages'),
                ('target','all-target-additional-style-validation-pages')]:
            refreshed = WORK/(cohort+'_fresh_standardization')
            run(cohort+'_raw_replay', [sys.executable, ROOT/'ai/scripts/refresh_camera_standardization.py',
                '--dataset',WORK/dataset,'--output',refreshed,'--assets',WORK/'upstream_assets'])
            output = WORK/(cohort+'_raw_upstream')
            run(cohort+'_upstream_audit', [sys.executable, ROOT/'ai/scripts/audit_raw_camera_upstream.py',
                '--dataset',refreshed,'--output',output,'--assets',WORK/'upstream_assets'])
            result = json.loads((output/'upstream_audit.json').read_text())
            state[cohort] = {k:v for k,v in result.items() if k not in {'audit','checkbox_predictions'}}
            save()
        state['status'] = 'upstream_passed' if all(state[c]['passed'] for c in ['grid','real','target']) else 'upstream_needs_fixes_no_ocr_started'
    except BaseException as error:
        state.update(status='failed_no_ocr_started', error=repr(error))
        raise
    finally:
        state['elapsed_seconds'] = time.time()-state['started_at']
        save()


if __name__ == '__main__':
    main()
