#!/usr/bin/env python3
"""Stage frozen eight-form weights on Arch without overwriting schema-owned metadata.

Weights use immutable hardlinks and are published separately through OTA.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')

def immutable_link(source, target):
    source = source.resolve(strict=True)
    if source.stat().st_dev != ROOT.stat().st_dev:
        raise RuntimeError(f'Refusing a source outside the Arch filesystem: {source}')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if os.path.samefile(source, target): return
        if hashlib.sha256(source.read_bytes()).digest() == hashlib.sha256(target.read_bytes()).digest(): return
        raise FileExistsError(f'Refusing to replace unrelated existing file: {target}')
    os.link(source, target)

def convert(source):
    """Stage frozen weights; the approved schema owns all form metadata."""
    assets=ROOT/'app/src/main/assets'
    schema=json.loads((ROOT/'schema/database.json').read_text())
    pack=source/'vision_pipeline/mobile_install_all_forms'
    manifest=json.loads((pack/'manifest.json').read_text())
    for relative,item in manifest['files'].items():
        original=pack/relative
        if original.stat().st_size!=item['bytes']:raise ValueError(relative)
        immutable_link(original,ROOT/'ai/model_packs/dayone'/relative)
    immutable_link(pack/'manifest.json',ROOT/'ai/model_packs/dayone/manifest.json')
    for name in ['forms','script','handwriting']:
        immutable_link(pack/(name+'.onnx'),assets/'models/dayone'/(name+'.onnx'))
    bundles=[]
    directories=sorted(p for p in (pack/'forms_config').iterdir() if p.is_dir())
    if len(directories)!=len(schema['forms']):raise ValueError('Expected exactly eight source form bundles')
    for index,directory in enumerate(directories):
        form=schema['forms'][index]
        immutable_link(directory/'anchors.onnx',assets/'forms'/form/'dayone_anchors.onnx')
        template=json.loads((assets/'forms'/form/'template.json').read_text())
        assert template['form_id']==form
        bundles.append(dict(number=index+1,form_id=form,source_form=directory.name,field_count=sum(len(s['fields']) for s in template['sections'])))
    write(ROOT/'ai/model_packs/dayone_port.json',dict(source=str(source),forms=bundles,weights='immutable; canonical metadata from DATABASE_SCHEMA.md'))
    print(json.dumps(bundles,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon'))
    convert(parser.parse_args().source)
