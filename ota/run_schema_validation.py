#!/usr/bin/env python3
"""Exercise canonical Room, migration, review and classifier on one explicit device."""
from pathlib import Path
import argparse,json,re,subprocess,time
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--serial',required=True);p.add_argument('--fixture',type=Path,required=True);p.add_argument('--output',type=Path,default=ROOT/'ai/runs/schema-migration/android');a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
 adb=['rtk','proxy','adb','-s',a.serial]
 def call(args,timeout=600):
  r=subprocess.run(adb+args,capture_output=True,text=True,timeout=timeout)
  if r.returncode:raise RuntimeError(r.stdout+r.stderr)
  return r.stdout
 print('Installing schema-4 app and tests…',flush=True)
 call(['install','--no-streaming','-r','-t',str(ROOT/'app/build/outputs/apk/debug/app-debug.apk')]);call(['install','--no-streaming','-r','-t',str(ROOT/'app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk')])
 call(['push',str(a.fixture),'/data/local/tmp/sanad-schema-fixture.zip'])
 classes='com.sanad.app.infrastructure.persistence.RelationalDatabaseInstrumentedTest,com.sanad.app.infrastructure.ocr.AllFormsReviewInstrumentedTest,com.sanad.app.infrastructure.ocr.CompactReaderInstrumentedTest,com.sanad.app.infrastructure.persistence.RecordImagesInstrumentedTest'
 print('Testing 342 columns, constraints, legacy migration, eight-form classification and review/save…',flush=True);started=time.time()
 with (a.output/'instrumentation.log').open('w') as log:
  r=subprocess.run(adb+['shell','am','instrument','-w','-r','-e','class',classes,'-e','fixture_zip','/data/local/tmp/sanad-schema-fixture.zip','com.sanad.app.test/com.sanad.app.OtaTestRunner'],stdout=log,stderr=subprocess.STDOUT,timeout=1800)
 text=(a.output/'instrumentation.log').read_text();passed=r.returncode==0 and re.search(r'OK\s*\(9 tests\)',text) is not None and 'FAILURES!!!' not in text
 summary=dict(passed=passed,tests=9,seconds=round(time.time()-started,2),device_model=call(['shell','getprop','ro.product.model']).strip(),emulator=call(['shell','getprop','ro.kernel.qemu']).strip()=='1',ocr_accuracy_benchmark=False,full_specialist_weights=False)
 (a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
 if not passed:print(text[-14000:]);return 1
 return 0
if __name__=='__main__':raise SystemExit(main())
