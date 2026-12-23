#!/usr/bin/env python3
"""Unattended sequential OCR training and automatic post-training checks, Arch only."""
import hashlib,json,os,shutil,subprocess,time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/camera-recovery-v2';OUTPUT=RUN/'long'

def main():
    if os.environ.get('SANAD_ARCH_ONLY')!='1':raise SystemExit('Launch through ai/scripts/run_on_arch.py')
    for name in ['upstream/gate.json','latin_pilot/qualification.json','arabic_pilot/qualification.json','checkbox/qualification.json']:
        if not json.loads((RUN/name).read_text())['passed']:raise SystemExit('Qualification failed: '+name)
    if not json.loads((RUN/'candidate_pipeline/summary.json').read_text())['functional_passed']:raise SystemExit('Full pipeline check failed')
    if not json.loads((RUN/'candidate_camera_pipeline/summary.json').read_text())['functional_passed']:raise SystemExit('Full camera pipeline check failed')
    if 'BUILD SUCCESSFUL' not in (RUN/'android-build.log').read_text():raise SystemExit('Android validation did not pass')
    OUTPUT.mkdir(exist_ok=False);started=time.time();state=dict(status='starting',started_at=started,pid=os.getpid(),epochs_per_reader=25,estimated_hours=3.5,automatic_publication=False,drive_testdata_used=False,components={})
    def save():
        state['elapsed_seconds']=time.time()-started;(OUTPUT/'state.json').write_text(json.dumps(state,indent=2))
    def run(command,log,quality=False):
        with (OUTPUT/log).open('w') as f:
            result=subprocess.run([str(x) for x in command],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
        if result.returncode and not (quality and result.returncode==2):raise RuntimeError(f'{log}: exit {result.returncode}')
        return result.returncode==0
    state['data_provenance']=json.loads((RUN/'data/provenance.json').read_text());save()
    for language in ['latin','arabic']:
        state['status']=language+'_training';state['components'][language]=dict(status='training');save()
        try:
            if shutil.disk_usage(ROOT).free<12*2**30:raise RuntimeError('Arch free-space reserve reached')
            run(['python','-u','ai/scripts/camera_recovery_training.py','--phase','long','--language',language,'--epochs','25'],language+'_training.log')
            state['status']=language+'_automatic_evaluation';save()
            validation=run(['python','ai/scripts/evaluate_camera_recovery_ocr.py','--phase','long','--language',language],language+'_validation.log',quality=True)
            test=run(['python','ai/scripts/evaluate_camera_recovery_ocr.py','--phase','long','--language',language,'--split','test'],language+'_test.log',quality=True)
            state['components'][language]=dict(status='evaluated',validation_improved=validation,test_improved=test,model=str(RUN/f'{language}_long/inference/recognizer.onnx'))
        except Exception as error:state['components'][language]=dict(status='failed',error=repr(error))
        save()
    state['status']='automatic_pipeline_tests';save()
    # Stage candidates only in an isolated tree. Published app/Drive assets are never overwritten.
    candidate=RUN/'trained_candidate_assets'
    for source in (RUN/'candidate_assets').rglob('*'):
        if source.is_file():
            destination=candidate/source.relative_to(RUN/'candidate_assets');destination.parent.mkdir(parents=True,exist_ok=True)
            if not destination.exists():destination.hardlink_to(source)
    for language in ['latin','arabic']:
        result=state['components'][language]
        if result.get('validation_improved') and result.get('test_improved'):
            directories=['ppocrv5_latin'] if language=='latin' else ['ppocrv5_arabic','ppocrv5_arabic_handwriting']
            for name in directories:
                for source in (RUN/f'{language}_long/inference').iterdir():
                    if source.name not in ['recognizer.onnx','input_configuration.json','ppocrv6_dict.txt']:continue
                    destination=candidate/'models'/name/source.name
                    if destination.exists():destination.unlink()
                    destination.hardlink_to(source)
    try:
        run(['python','ai/scripts/camera_recovery_pipeline_check.py','--assets',candidate,'--output',RUN/'trained_candidate_pipeline'],'full_pipeline.log')
        run(['python','ai/scripts/camera_recovery_pipeline_check.py','--assets',candidate,'--output',RUN/'trained_candidate_camera_pipeline','--camera'],'full_camera_pipeline.log')
        state['status']='complete_awaiting_review'
    except Exception as error:state.update(status='complete_with_test_failure',test_error=repr(error))
    state['completed_at']=time.time();save()

if __name__=='__main__':main()
