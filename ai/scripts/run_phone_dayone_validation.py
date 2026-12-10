#!/usr/bin/env python3
"""Run the real eight-form Android test and sample process memory on the host."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--serial',required=True);args=parser.parse_args()
    adb=['rtk','proxy','adb','-s',args.serial]
    output=ROOT/'ai/runs/phone_dayone_install';output.mkdir(parents=True,exist_ok=True)
    def call(*command):return subprocess.run(adb+list(command),capture_output=True,text=True,timeout=25)
    stay_awake=call('shell','settings','get','global','stay_on_while_plugged_in').stdout.strip()
    call('shell','svc','power','stayon','usb')
    started=time.time();samples=[];last_pages=-1
    log=(output/'instrumentation.log').open('w')
    command=adb+['shell','am','instrument','-w','-r','-e','class','com.sanad.app.infrastructure.ocr.AllFormsPipelineInstrumentedTest','-e','timeout_msec','1800000','com.sanad.app.test/androidx.test.runner.AndroidJUnitRunner']
    process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT)
    try:
        while process.poll() is None:
            pid=call('shell','pidof','com.sanad.app').stdout.strip().split()
            if pid and pid[0].isdigit():
                status=call('shell','run-as','com.sanad.app','cat',f'/proc/{pid[0]}/status')
                sample=dict(seconds=round(time.time()-started,2),pid=int(pid[0]))
                for field in ['VmRSS','VmHWM','VmSwap']:
                    match=re.search(r'^'+field+r':\s+(\d+)',status.stdout,re.M)
                    if match:sample[field+'_kib']=int(match[1])
                memory=call('shell','dumpsys','meminfo','-s','com.sanad.app')
                match=re.search(r'TOTAL PSS:\s*(\d+)',memory.stdout)
                if match:sample['pss_kib']=int(match[1])
                samples.append(sample)
                (output/'memory_samples.json').write_text(json.dumps(samples,indent=2))
            report=call('exec-out','run-as','com.sanad.app','cat','files/dayone_device_validation.json')
            if report.returncode==0:
                try:data=json.loads(report.stdout)
                except json.JSONDecodeError:data=None
                if data is not None:
                    (output/'device_validation.json').write_text(json.dumps(data,indent=2,ensure_ascii=False))
                    pages=len(data['pages'])
                    if pages!=last_pages:
                        last_pages=pages
                        print(json.dumps(dict(completed=pages,elapsed_seconds=round(time.time()-started,1),latest_form=data['pages'][-1]['form_id'] if pages else None)),flush=True)
            if time.time()-started>1800:
                call('shell','am','force-stop','com.sanad.app')
                raise TimeoutError('Android validation exceeded 30 minutes')
            time.sleep(5)
        process.wait();log.close()
    finally:
        if not log.closed:log.close()
        if stay_awake.isdigit():call('shell','settings','put','global','stay_on_while_plugged_in',stay_awake)
    report=call('exec-out','run-as','com.sanad.app','cat','files/dayone_device_validation.json')
    if report.returncode==0:
        (output/'device_validation.json').write_text(report.stdout)
    text=(output/'instrumentation.log').read_text()
    passed='OK (1 test)' in text and 'FAILURES!!!' not in text
    summary=dict(instrumentation_passed=passed,adb_exit_code=process.returncode,elapsed_seconds=time.time()-started,peak_sampled_pss_kib=max((s.get('pss_kib',0) for s in samples),default=0),peak_process_rss_kib=max((s.get('VmHWM_kib',0) for s in samples),default=0),samples=len(samples),device_serial=args.serial)
    (output/'run_summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2),flush=True)
    if not passed:
        print(text[-8000:],flush=True)
        return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
