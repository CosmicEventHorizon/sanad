#!/usr/bin/env python3
"""Form 1 Latin crop curriculum: disjoint fonts/pages, novel text, camera stress."""
from __future__ import annotations
import argparse
import collections
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
import requests
from PIL import Image,ImageDraw,ImageFont

from robust_crop_processing import augment_crop,preprocess_crop

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/data')
BASE_FONTS=['allura','dancingscript','caveat','marckscript','badscript','sacramento','kalam',
            'patrickhand','handlee','shadowsintolight','satisfy','parisienne']
EXTRA_FONTS=['homemadeapple','nothingyoucoulddo','gochihand','coveredbyyourgrace','justanotherhand','indieflower','rocksalt']


def fetch_fonts():
    paths={}
    for family in BASE_FONTS:
        candidates=list((SOURCE/'handwriting_fonts'/family).glob('*.ttf'))
        if candidates:
            paths[family]=candidates[0]
    provenance=[]
    for family in EXTRA_FONTS:
        directory=ROOT/'ai/pretrained/handwriting_fonts'/family
        directory.mkdir(parents=True,exist_ok=True)
        for category in ['ofl','apache']:
            base=f'https://raw.githubusercontent.com/google/fonts/main/{category}/{family}/'
            metadata=requests.get(base+'METADATA.pb',timeout=30)
            if metadata.status_code==404:
                continue
            metadata.raise_for_status()
            names=re.findall(r'filename: "([^"]+)"',metadata.text)
            name=next((x for x in names if 'Regular' in x),names[0])
            license_name='OFL.txt' if category=='ofl' else 'LICENSE.txt'
            for asset in [name,license_name]:
                path=directory/asset
                if not path.exists():
                    response=requests.get(base+quote(asset),timeout=60); response.raise_for_status()
                    path.write_bytes(response.content)
            paths[family]=directory/name
            provenance.append({'family':family,'source':base,'license':license_name})
            break
        if family not in paths:
            raise RuntimeError(f'Could not fetch licensed font {family}')
    (ROOT/'ai/pretrained/handwriting_fonts/sources.json').write_text(json.dumps(provenance,indent=2)+'\n')
    return paths


def font_split(font):
    if font in {'satisfy','homemadeapple'}:
        return 'val'
    if font in {'parisienne','nothingyoucoulddo'}:
        return 'test'
    return 'train'


def random_label(rng,index,split):
    field=['record_code','region','province','health_facility_name','patient_full_name','other_risk_factor'][index%6]
    # Separate lexical banks prevent learning the same few field answers.
    given={'train':['Amine','Salma','Youssef','Mariam','Idriss','Nadia','Omar','Samira','Hassan','Leila'],
           'val':['Amina','Ilyas','Sofia','Khadija','Yassine','Rachida'],
           'test':['Fatima','Mehdi','Nour','Hakim','Zineb','Anas']}[split]
    place={'train':['Atlas','Ait Melloul','Agadir','Tanger','Rabat','Oujda','Kenitra','Taza','El Jadida','Meknes'],
           'val':['Berkane','Figuig','Nador','Midelt','Azrou','Temara'],
           'test':['Essaouira','Dakhla','Guelmim','Taroudant','Sefrou','Ifrane']}[split]
    if field=='record_code':
        return field,f'{rng.choice(["S1","F1","PM","ANC"])}-{int(rng.integers(10000,999999)):06d}'
    if field=='region':
        return field,str(rng.choice(place))+str(rng.choice([' Nord',' Sud',' Centre',' Est',' Ouest','']))
    if field=='province':
        return field,str(rng.choice(['Province de ','Prefecture ','']))+str(rng.choice(place))
    if field=='health_facility_name':
        return field,str(rng.choice(['Centre de santé ','Clinique ','Dispensaire ','Health Centre ']))+str(rng.choice(place))
    if field=='patient_full_name':
        return field,str(rng.choice(given))+' '+str(rng.choice(['El ','Ben ','Ait ','Al ','']))+str(rng.choice(given))
    risks={'train':['Asthme','Antécédent obstétrical','Allergie','Hypothyroïdie','Obésité'],
           'val':['Maladie rénale','Trouble thyroïdien','Cicatrice utérine'],
           'test':['Grossesse multiple','Insuffisance rénale','Antécédent de césarienne']}[split]
    return field,str(rng.choice(risks))


def render(label,font_path,rng):
    font=ImageFont.truetype(str(font_path),int(rng.integers(27,49)))
    bbox=font.getbbox(label)
    ink_h=bbox[3]-bbox[1]
    text_width=bbox[2]-bbox[0]
    pad=int(rng.integers(6,19))
    height=max(32,ink_h+2*pad)
    width=max(48,text_width+2*pad+int(rng.uniform(0,1.3)*text_width))
    paper=np.array(rng.choice([[250,238,241],[255,255,255],[247,242,230],[243,228,231]]),dtype=np.uint8)
    im=Image.new('RGB',(width,height),tuple(int(x) for x in paper))
    draw=ImageDraw.Draw(im)
    ink=[(18,41,120),(20,65,160),(25,25,30),(45,49,70)][int(rng.integers(0,4))]
    draw.text((pad-bbox[0],pad-bbox[1]),label,font=font,fill=ink)
    if rng.random()<.4:
        draw.line((0,height-2,width,height-2),fill=(70,65,65),width=1)
    return cv2.cvtColor(np.asarray(im),cv2.COLOR_RGB2BGR)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'dataset/prepared/robust_form1_v2')
    parser.add_argument('--synthetic-sources',type=int,default=4800)
    parser.add_argument('--variants',type=int,default=4)
    args=parser.parse_args()
    if args.output.exists():
        raise SystemExit(f'Refusing to overwrite {args.output}')
    fonts=fetch_fonts()
    records={x['image_filename'].split('.')[0]:x for x in map(json.loads,(SOURCE/'forms/01_pregnancy_postpartum_monitoring/annotations.jsonl').read_text().splitlines())}
    rows=[]
    def add(image,label,group,font,field,source_kind):
        split=font_split(font)
        for variant in range(args.variants if split=='train' else 3):
            seed=int(hashlib.sha256(f'{group}/{variant}'.encode()).hexdigest()[:8],16)
            # Each held-out condition has a fixed seed. No augmented siblings cross splits.
            crop=image if variant==0 else augment_crop(image,np.random.default_rng(seed),1 if variant%3 else 1.6)
            relative=Path('images')/split/f'{group}__v{variant}.jpg'
            dest=args.output/relative; dest.parent.mkdir(parents=True,exist_ok=True)
            cv2.imwrite(str(dest),crop,[cv2.IMWRITE_JPEG_QUALITY,94])
            rows.append({'path':str(dest.resolve()),'file_name':relative.as_posix(),'text':label,'split':split,
                         'group':group,'font':font,'field':field,'source_kind':source_kind,
                         'variant':'clean' if variant==0 else 'camera' if variant%3 else 'hard','seed':seed})
    # Preserve actual detector crop geometry and paper textures from the existing pipeline.
    seen=set()
    for old_split in ['train','val','test']:
        old=ROOT/'dataset/prepared/ppocrv6_standardized'
        for row in csv.DictReader((old/f'shared_{old_split}.csv').open()):
            base=row['group_key'].split('__')[0]
            record=records[base]
            if record['language'] not in ['en','fr']:
                continue
            field=Path(row['file_name']).stem.split('__')[-1]
            group=base+'__'+field
            if group in seen:
                continue
            seen.add(group)
            image=cv2.imread(str(old/row['file_name']))
            add(image,row['text'],group,record['font_family'],field,'production_yolo_crop')
    family_names=sorted(fonts)
    for index in range(args.synthetic_sources):
        family=family_names[index%len(family_names)]
        rng=np.random.default_rng(20261130+index)
        field,label=random_label(rng,index,font_split(family))
        add(render(label,fonts[family],rng),label,f'synthetic_{index:06d}',family,field,'novel_form1_field_render')
        if (index+1)%500==0:
            print(f'{index+1}/{args.synthetic_sources} synthetic source crops',flush=True)
    # Hash groups and font assertions make leakage errors explicit.
    groups=collections.defaultdict(set); split_fonts=collections.defaultdict(set)
    for row in rows:
        groups[row['group']].add(row['split']); split_fonts[row['split']].add(row['font'])
    assert all(len(value)==1 for value in groups.values())
    assert not (split_fonts['train']&split_fonts['val'] or split_fonts['train']&split_fonts['test'] or split_fonts['val']&split_fonts['test'])
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    # Deterministic preparation modes let the pilot compare actual input choices.
    for split in ['train','val','test']:
        selected=[r for r in rows if r['split']==split]
        (args.output/f'{split}.txt').write_text(''.join(f'{r["file_name"]}\t{r["text"]}\n' for r in selected))
        if split=='train':
            subset=sorted(selected,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:1536]
            (args.output/'pilot_train.txt').write_text(''.join(f'{r["file_name"]}\t{r["text"]}\n' for r in subset))
        else:
            subset=sorted(selected,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:256]
            (args.output/f'pilot_{split}.txt').write_text(''.join(f'{r["file_name"]}\t{r["text"]}\n' for r in subset))
    report={'form':'Form 1 only','languages':['en','fr'],'counts':dict(collections.Counter(r['split'] for r in rows)),
            'fonts':{k:sorted(v) for k,v in split_fonts.items()},'unique_source_crops':len(groups),
            'augmentations':['expanded rotation','perspective','crop padding','shadow','exposure','white balance','downsampling','motion blur','defocus','noise','JPEG'],
            'evaluation_limit':'Synthetic handwriting; real handwritten camera ground truth still required for production acceptance.',
            'contains_real_handwriting':False}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    main()
