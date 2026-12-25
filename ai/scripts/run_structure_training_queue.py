#!/usr/bin/env python3
"""Wait for preparation, gate pilots, then run all long jobs without publishing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from prepare_structure_training import ROOT, reserve


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    run=a.run.resolve();state=dict(status='waiting_for_preparation',pid=os.getpid(),started_at=time.time(),automatic_publication=False)
    def save():
        tmp=run/'queue_state.tmp';tmp.write_text(json.dumps(state,indent=2));tmp.replace(run/'queue_state.json')
    save()
    try:
        deadline=time.time()+3600
        while not (run/'data/provenance.json').exists():
            reserve()
            if time.time()>deadline:raise RuntimeError('Preparation did not complete within one hour')
            time.sleep(5)
        state['source_hashes']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'ai/scripts/prepare_structure_training.py',ROOT/'ai/scripts/train_structure_and_labels.py',ROOT/'ai/scripts/document_standardization.py']}
        for phase in ['pilot','long']:
            reserve();state.update(status=phase,phase_started_at=time.time());save()
            with (run/(phase+'.log')).open('w') as log:
                command=['rtk','proxy','python','ai/scripts/train_structure_and_labels.py','--data',str(run/'data'),'--output',str(run/'training'),'--phase',phase]
                if phase=='pilot':command.append('--resume-pilot')
                subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
        state.update(status='complete_awaiting_review',completed_at=time.time());save()
    except BaseException as error:
        state.update(status='failed',error=repr(error));save();raise


if __name__=='__main__':main()
