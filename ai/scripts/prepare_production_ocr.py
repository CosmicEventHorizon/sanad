#!/usr/bin/env python3
"""Arch-local real handwriting plus generated forms/dates; no Drive evaluation data."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import shutil

import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from robust_crop_processing import augment_crop

ROOT=Path(__file__).resolve().parents[2]
ORGANIZER=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
BACKUP=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')
FORBIDDEN=[Path(p) for p in ['/home/anon/Games','/run/media','/media','/mnt','/boot']]


def local(path):
    p=Path(path)
    # Relocate metadata references to an existing ARCH backup without probing
    # their old Windows paths. Never open a prohibited original.
    if str(p).startswith('/home/anon/Games/') and 'real-handwriting-words-v5/' in str(p):
        p=BACKUP/'real-handwriting-words-v5'/str(p).split('real-handwriting-words-v5/',1)[1]
    if any(p.is_relative_to(x) for x in FORBIDDEN):return None
    p=p.resolve()
    if not p.is_relative_to(Path('/home/anon')) or any(p.is_relative_to(x) for x in FORBIDDEN):return None
    if not p.is_file() or p.stat().st_dev!=Path('/home/anon').stat().st_dev:return None
    return p


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=False);cv2.setNumThreads(1)
    alphabet=set((ROOT/'app/src/main/assets/models/ppocrv5_latin/ppocrv6_dict.txt').read_text()+' ')
    records=[];seen=set();excluded=Counter()
    sources=[(ROOT/'ai/runs/camera-recovery-v2/data/latin/manifest.jsonl','organizer'),
             (ROOT/'ai/runs/arch_recovery/aligned-real-camera-ocr-curriculum/manifest.jsonl','real')]
    for manifest,kind in sources:
        with manifest.open() as stream:
            for line in stream:
                r=json.loads(line)
                if kind=='real' and (r.get('source_kind')!='real_handwriting' or r.get('training_variant','clean')!='clean' or r.get('quad_ordering')!='cyclic_minimum_sum_v2'):continue
                split={'validation':'val','synthetic_test':'test'}.get(r['split'],r['split'])
                if split not in ['train','val','test']:continue
                path=local(r['path'])
                if path is None:excluded['unavailable_or_other_drive']+=1;continue
                if str(path) in seen:continue
                text=r['text'].strip()
                if not text or len(text)>80 or any(c not in alphabet for c in text):excluded['unsupported_text']+=1;continue
                seen.add(str(path));task=r.get('task','text')
                numeric=task in ['numbers','dates'] or (any(c.isdigit() for c in text) and all(c.isdigit() or c in ' .,/-+:%°' for c in text))
                group=r.get('group',r.get('source_document',str(path)))
                records.append(dict(path=str(path),text=text,split=split,group=group,kind=kind,task=task,numeric=numeric,license=r.get('license','local organizer material')))
    groups=defaultdict(set)
    for r in records:groups[r['group']].add(r['split'])
    conflicts={g for g,s in groups.items() if len(s)>1}
    records=[r for r in records if r['group'] not in conflicts]
    font_paths=[p for p in (ORGANIZER/'data/handwriting_fonts').rglob('*.ttf') if not any(s in p.name.lower() for s in ['amiri','aref','lateef','scheher','mirza','reem'])]
    assert len(font_paths)>=8
    for index in range(12000):
        if index%200==0:
            assert shutil.disk_usage(ROOT).free>12.5*2**30
            print('generated',index,flush=True)
        rng=random.Random(2026122500+index);bucket=index%100
        split='train' if bucket<80 else 'val' if bucket<90 else 'test'
        if index%2==0:
            day=rng.randint(1,28);month=rng.randint(1,12);year=rng.randint(1950,2035)
            template=rng.choice(['{d}/{m}/{y}','{d:02}/{m:02}/{y}','{y}-{m:02}-{d:02}','{d}/{m}','{d}/{m}/{yy:02}'])
            text=template.format(d=day,m=month,y=year,yy=year%100);task='dates'
        else:
            number=rng.choice([str(rng.randint(0,300)),f'{rng.uniform(0,200):.1f}',str(rng.randint(1000,9999)),f'{rng.randint(80,180)}/{rng.randint(40,100)}'])
            suffix=rng.choice(['',' kg',' g',' cm',' °C',' mmHg',' SA',' j'])
            text=number+suffix;task='numbers'
        if any(c not in alphabet for c in text):continue
        font=ImageFont.truetype(str(font_paths[index%len(font_paths)]),rng.randint(38,65))
        bounds=font.getbbox(text);width=max(20,bounds[2]-bounds[0]+22);height=max(24,bounds[3]-bounds[1]+20)
        paper=(248,198,212) if rng.random()<.5 else (245,245,240)
        image=Image.new('RGB',(width,height),paper);draw=ImageDraw.Draw(image)
        ink=(35,60,135) if rng.random()<.65 else (rng.randint(10,65),)*3
        draw.text((11-bounds[0],10-bounds[1]),text,font=font,fill=ink)
        pixels=cv2.cvtColor(np.array(image),cv2.COLOR_RGB2BGR)
        # Stable camera variation for every split; text never changes after rendering.
        pixels=augment_crop(pixels,np.random.default_rng(20261225+index),.6 if split=='train' else .9)
        path=out/'generated'/split/(f'{index:06d}.jpg');path.parent.mkdir(parents=True,exist_ok=True)
        cv2.imwrite(str(path),pixels,[cv2.IMWRITE_JPEG_QUALITY,90])
        records.append(dict(path=str(path),text=text,split=split,group=f'new_numeric_{index}',kind='generated_numeric',task=task,numeric=True,font=str(font_paths[index%len(font_paths)]),license='local licensed font rendering'))
    reports={}
    for reader in ['latin','numeric']:
        folder=out/reader;folder.mkdir()
        eligible=records if reader=='latin' else [r for r in records if r['numeric']]
        selected=[]
        for split in ['train','val','test']:
            rows=[r for r in eligible if r['split']==split]
            rows.sort(key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())
            limit=(60000 if reader=='latin' else 36000) if split=='train' else 2048
            # Balance original handwriting and generated forms instead of letting
            # repeated font/medical vocabulary erase real-world stroke diversity.
            if reader=='latin' and split=='train':
                real=[r for r in rows if r['kind']=='real'][:36000]
                other=[r for r in rows if r['kind']!='real'][:30000]
                rows=real+other
            rows=rows[:limit];assert rows
            (folder/(split+'.txt')).write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in rows))
            selected+=rows
        (folder/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in selected))
        grouped={s:{r['group'] for r in selected if r['split']==s} for s in ['train','val','test']}
        assert not(grouped['train']&grouped['val'] or grouped['train']&grouped['test'] or grouped['val']&grouped['test'])
        reports[reader]=dict(splits=dict(Counter(r['split'] for r in selected)),kinds=dict(Counter(r['kind'] for r in selected)),source_groups_disjoint=True)
    report=dict(readers=reports,excluded=dict(excluded),conflicting_groups_removed=len(conflicts),drive_testdata_used=False,source_manifest_paths=[str(s) for s,_ in sources],scope='Training sources and independent source-document splits only; never Drive evaluation photos/crops/transcriptions')
    (out/'provenance.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)


if __name__=='__main__':main()
