#!/usr/bin/env python3
"""Embed immutable OCR weights into one aligned APK without multi-GB Gradle copies.

APK files use ZIP32. Python's conservative 2 GiB ZIP64 threshold is raised to
ZIP32's actual unsigned 4 GiB limit; every model entry remains below 512 MiB.
Signing and alignment are verified before atomically replacing the base APK.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[2]
ZIP32_LIMIT=(1<<32)-1
zipfile.ZIP64_LIMIT=ZIP32_LIMIT

def signer():
    sdk=os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not sdk:raise RuntimeError('ANDROID_HOME must identify the installed Android SDK')
    candidates=list((Path(sdk)/'build-tools').glob('*/apksigner'))
    if not candidates:raise FileNotFoundError('Android SDK apksigner')
    return max(candidates,key=lambda p:tuple(int(v) for v in p.parent.name.split('.') if v.isdigit()))

def signature_entry(name):
    upper=name.upper()
    return upper=='META-INF/MANIFEST.MF' or upper.startswith('META-INF/') and upper.endswith(('.SF','.RSA','.DSA','.EC'))

def entry(name,source=None,size=0):
    info=copy.copy(source) if source else zipfile.ZipInfo(name,(2026,1,1,0,0,0))
    info.filename=name;info.extra=b'';info.comment=b'';info.file_size=size
    info.flag_bits=0
    if source is None:info.compress_type=zipfile.ZIP_STORED
    return info

def align(archive,info):
    if info.compress_type!=zipfile.ZIP_STORED:return
    boundary=16384 if info.filename.startswith('lib/') and info.filename.endswith('.so') else 4096 if info.filename.endswith('.onnx') else 4
    start=archive.fp.tell()+30+len(info.filename.encode('utf-8'))
    padding=(-start)%boundary
    if padding:
        if padding<4:padding+=boundary
        info.extra=struct.pack('<HH',0xCAFE,padding-4)+bytes(padding-4)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apk',type=Path,required=True);parser.add_argument('--unsigned',action='store_true');parser.add_argument('--keystore',type=Path);args=parser.parse_args()
    apk=args.apk.resolve(strict=True)
    weights=ROOT/'ai/model_packs/dayone'
    manifest=json.loads((ROOT/'app/src/main/assets/models/dayone/weights_manifest.json').read_text())
    paths={f'assets/models/dayone/{relative}':(weights/relative,metadata) for relative,metadata in manifest['files'].items()}
    with zipfile.ZipFile(apk) as base:
        existing={info.filename:info for info in base.infolist()}
        if all(name in existing and existing[name].file_size==meta['bytes'] for name,(_,meta) in paths.items()):
            print('OCR models already bundled:',apk);return
        retained=[info for info in base.infolist() if info.filename not in paths and not signature_entry(info.filename)]
        estimate=sum(info.compress_size+len(info.extra)+32768 for info in retained)+sum(meta['bytes']+32768 for _,meta in paths.values())
    if estimate>=ZIP32_LIMIT:raise RuntimeError('APK exceeds ZIP32 capacity')
    reserve=12*1024**3
    required=estimate*(1 if args.unsigned else 2)+64*1024**2
    if shutil.disk_usage(ROOT).free-required<reserve:
        raise RuntimeError('Bundling needs more Arch space while preserving the 12 GiB reserve')
    temporary=apk.with_name(apk.stem+'.bundling.apk')
    tool=signer()
    keystore=args.keystore or Path.home()/'.android/debug.keystore'
    if not args.unsigned and not keystore.is_file():raise FileNotFoundError(keystore)
    try:
        with zipfile.ZipFile(apk) as base, zipfile.ZipFile(temporary,'w',allowZip64=False) as output:
            for original in retained:
                info=entry(original.filename,original,original.file_size);align(output,info)
                with base.open(original) as source,output.open(info,'w') as target:shutil.copyfileobj(source,target,1024*1024)
            for name,(path,metadata) in paths.items():
                if path.stat().st_dev!=ROOT.stat().st_dev:raise RuntimeError('Model source must be on Arch')
                if path.stat().st_size!=metadata['bytes']:raise ValueError('Model size differs: '+name)
                info=entry(name,size=metadata['bytes']);align(output,info);digest=hashlib.sha256()
                with path.open('rb') as source,output.open(info,'w') as target:
                    while data:=source.read(1024*1024):digest.update(data);target.write(data)
                if digest.hexdigest()!=metadata['sha256']:raise ValueError('Model checksum differs: '+name)
                print('Bundled',name,metadata['bytes'],flush=True)
        subprocess.run(['rtk','proxy',str(tool.with_name('zipalign')),'-c','-P','16','4',str(temporary)],check=True)
        if not args.unsigned:
            subprocess.run(['rtk','proxy',str(tool),'sign','--ks',str(keystore),'--ks-key-alias','androiddebugkey','--ks-pass','pass:android','--key-pass','pass:android','--v1-signing-enabled','false','--v2-signing-enabled','true','--v3-signing-enabled','true','--v4-signing-enabled','false',str(temporary)],check=True)
            subprocess.run(['rtk','proxy',str(tool),'verify','--verbose','--min-sdk-version','26',str(temporary)],check=True)
        with zipfile.ZipFile(temporary) as packaged:
            for name,(_,meta) in paths.items():
                info=packaged.getinfo(name)
                assert info.file_size==meta['bytes'] and info.compress_type==zipfile.ZIP_STORED
        temporary.replace(apk)
        apk.with_suffix(apk.suffix+'.idsig').unlink(missing_ok=True)
        result=dict(apk=str(apk),bytes=apk.stat().st_size,embedded_ocr_files=len(paths),ocr_weight_bytes=sum(m['bytes'] for _,m in paths.values()),zip64=False,standalone=True,model_checksums_verified=True)
        apk.with_suffix('.offline-models.json').write_text(json.dumps(result,indent=2))
        print(json.dumps(result,indent=2),flush=True)
    finally:temporary.unlink(missing_ok=True)

if __name__=='__main__':main()
