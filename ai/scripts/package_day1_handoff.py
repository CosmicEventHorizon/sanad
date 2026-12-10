#!/usr/bin/env python3
"""Create a standalone Day1 test ZIP without staging another multi-GB APK copy."""
import argparse
import json
from pathlib import Path
import shutil
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('/home/anon/Sanad-Day1-Test.zip'))
    args=parser.parse_args();target=args.output
    if target.exists():raise FileExistsError(f'Refusing to overwrite {target}')
    apk=ROOT/'app/build/outputs/apk/debug/app-debug.apk'
    assets=ROOT/'app/src/androidTest/assets/dayone'
    examples=json.loads((assets/'examples.json').read_text())
    if len(examples)!=8 or len({e['form_id'] for e in examples})!=8:raise ValueError('Expected all eight distinct forms')
    weights=json.loads((ROOT/'app/src/main/assets/models/dayone/weights_manifest.json').read_text())['files']
    with zipfile.ZipFile(apk) as app:
        for name,metadata in weights.items():
            entry=app.getinfo('assets/models/dayone/'+name)
            if entry.file_size!=metadata['bytes']:raise ValueError('Incomplete bundled model: '+name)
    files=[(apk,'Sanad-Day1-Test/Sanad.apk')]
    for number,example in enumerate(examples,1):
        path=assets/example['image']
        if not path.is_file():raise FileNotFoundError(path)
        files.append((path,f'Sanad-Day1-Test/example-forms/{number:02d}-{example["image"]}'))
    reserve=12*1024**3
    if shutil.disk_usage(ROOT).free-sum(p.stat().st_size for p,_ in files)-64*1024**2<reserve:
        raise RuntimeError('Insufficient Arch space while retaining a 12 GiB reserve')
    temporary=target.with_name(target.name+'.'+uuid.uuid4().hex+'.partial')
    try:
        with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as archive:
            for source,name in files:
                info=zipfile.ZipInfo.from_file(source,arcname=name)
                info.compress_type=zipfile.ZIP_DEFLATED
                info._compresslevel=3
                count=0;next_notice=512*1024**2
                with source.open('rb') as incoming,archive.open(info,'w',force_zip64=source.stat().st_size>=2**31) as outgoing:
                    while data:=incoming.read(1024*1024):
                        outgoing.write(data);count+=len(data)
                        if count>=next_notice:
                            print(f'Packaging {source.name}: {count/1024**3:.1f} GiB read',flush=True)
                            next_notice+=512*1024**2
                print('Added',name,flush=True)
        print('Verifying ZIP contents and CRCs...',flush=True)
        with zipfile.ZipFile(temporary) as archive:
            if len(archive.namelist())!=9:raise ValueError('Unexpected archive contents')
            bad=archive.testzip()
            if bad:raise ValueError('ZIP integrity check failed: '+bad)
        temporary.rename(target)
    finally:temporary.unlink(missing_ok=True)
    metadata=dict(zip=str(target),bytes=target.stat().st_size,apk_bytes=apk.stat().st_size,example_forms=8,all_ocr_models_in_apk=True,zip_integrity_verified=True)
    report=ROOT/'ai/runs/day1_handoff_package.json';report.write_text(json.dumps(metadata,indent=2))
    print(json.dumps(metadata,indent=2),flush=True)

if __name__=='__main__':main()
