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
    parser=argparse.ArgumentParser();parser.add_argument('--serial',required=True)
    parser.add_argument('--cohort',choices=['latin','arabic','both'],default='both')
    parser.add_argument('--output',type=Path,default=ROOT/'ai/runs/form_ocr_routing/phone')
    parser.add_argument('--fixture-zip',type=Path,help='Full OTA test fixture generated with ota/make_device_fixture.py --full')
    args=parser.parse_args()
    adb=['rtk','proxy','adb','-s',args.serial]
    if args.fixture_zip:
        subprocess.run(adb+['push',str(args.fixture_zip),'/data/local/tmp/sanad-full-fixture.zip'],check=True,timeout=600)
    output=args.output;output.mkdir(parents=True,exist_ok=True)
    reports={'latin':'dayone_device_validation.json','arabic':'dayone_arabic_device_validation.json'}
    if args.cohort!='both':reports={args.cohort:reports[args.cohort]}
    def call(*command):return subprocess.run(adb+list(command),capture_output=True,text=True,timeout=25)
    stay_awake=call('shell','settings','get','global','stay_on_while_plugged_in').stdout.strip()
    call('shell','svc','power','stayon','usb')
    started=time.time();samples=[];last_pages={name:-1 for name in reports}
    log=(output/'instrumentation.log').open('w')
    target='com.sanad.app.infrastructure.ocr.AllFormsPipelineInstrumentedTest'
    if args.cohort!='both':target+='#'+('allEightFormsUseProductionServices' if args.cohort=='latin' else 'allEightArabicFormsUseProductionServices')
    command=adb+['shell','am','instrument','-w','-r','-e','class',target,'-e','timeout_msec','1800000',*(['-e','fixture_zip','/data/local/tmp/sanad-full-fixture.zip'] if args.fixture_zip else []),'com.sanad.app.test/com.sanad.app.OtaTestRunner']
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
            for cohort,filename in reports.items():
                report=call('exec-out','run-as','com.sanad.app','cat','files/'+filename)
                if report.returncode==0:
                    try:data=json.loads(report.stdout)
                    except json.JSONDecodeError:data=None
                    if data is not None:
                        (output/(cohort+'_device_validation.json')).write_text(json.dumps(data,indent=2,ensure_ascii=False))
                        pages=len(data['pages'])
                        if pages!=last_pages[cohort]:
                            last_pages[cohort]=pages
                            print(json.dumps(dict(cohort=cohort,completed=pages,elapsed_seconds=round(time.time()-started,1),latest_form=data['pages'][-1]['form_id'] if pages else None)),flush=True)
            if time.time()-started>1800:
                call('shell','am','force-stop','com.sanad.app')
                raise TimeoutError('Android validation exceeded 30 minutes')
            time.sleep(5)
        process.wait();log.close()
    finally:
        if not log.closed:log.close()
        if stay_awake.isdigit():call('shell','settings','put','global','stay_on_while_plugged_in',stay_awake)
    target_met={}
    for cohort,filename in reports.items():
        report=call('exec-out','run-as','com.sanad.app','cat','files/'+filename)
        if report.returncode==0:
            (output/(cohort+'_device_validation.json')).write_text(report.stdout)
            data=json.loads(report.stdout)
            target_met[cohort]=bool(data.get('complete')) and len(data['pages'])==8 and all(p['elapsed_ms']<40_000 for p in data['pages'])
    text=(output/'instrumentation.log').read_text()
    passed=bool(re.search(r'OK\s*\(\d+\s+tests?\)',text)) and 'FAILURES!!!' not in text
    summary=dict(instrumentation_passed=passed,adb_exit_code=process.returncode,elapsed_seconds=time.time()-started,peak_sampled_pss_kib=max((s.get('pss_kib',0) for s in samples),default=0),peak_process_rss_kib=max((s.get('VmHWM_kib',0) for s in samples),default=0),samples=len(samples),device_serial=args.serial)
    summary.update(cohort=args.cohort,under_40_seconds_each=target_met,device_model=call('shell','getprop','ro.product.model').stdout.strip(),emulator=call('shell','getprop','ro.kernel.qemu').stdout.strip()=='1')
    (output/'run_summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2),flush=True)
    if not passed:
        print(text[-8000:],flush=True)
        return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
