#!/usr/bin/env python3
"""Broaden training handwriting and text while keeping the benchmark frozen."""
from __future__ import annotations
import argparse
import collections
import concurrent.futures
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote
import cv2
import numpy as np
import requests
from fontTools.ttLib import TTFont
from PIL import Image,ImageDraw,ImageFont

from prepare_robust_form1_crops import SOURCE,BASE_FONTS,EXTRA_FONTS,font_split
from robust_crop_processing import augment_crop,straighten_crop

ROOT=Path(__file__).resolve().parents[2]
NEW_FONTS='alexbrush arizonia ballet bethellen bilbo bilboswashcaps calligraffitti cedarvillecursive charm charmonman cookie courgette dawningofanewday devonshire euphoriascript felipa fondamento greatvibes herrvonmuellerhoff jimnightshade kaushanscript kristi labelleaurore leaguescript lovedbytheking loversquarrel meddon meiescript missfajardose mrdafoe mrssaintdelafield mrssheppards norican overtherainbow pinyonscript qwigley rancho redressed reeniebeanie rochester rougescript ruthie seaweedscript tangerine vibur waitingforthesunrise windsong zeyada yesteryear whisper italianno pangolin neucha petitformalscript shortstack sueellenfrancisco swankyandmoomoo'.split()
HELD_OUT={'satisfy','homemadeapple','parisienne','nothingyoucoulddo'}


def fetch_font(family):
    for directory in [SOURCE/'handwriting_fonts'/family,ROOT/'ai/pretrained/handwriting_fonts'/family]:
        files=list(directory.glob('*.ttf'))
        if files and any((directory/name).exists() for name in ['OFL.txt','LICENSE.txt']):
            return family,files[0]
    directory=ROOT/'ai/pretrained/handwriting_fonts'/family
    directory.mkdir(parents=True,exist_ok=True)
    for category in ['ofl','apache']:
        base=f'https://raw.githubusercontent.com/google/fonts/main/{category}/{family}/'
        response=requests.get(base+'METADATA.pb',timeout=25)
        if response.status_code==404: continue
        response.raise_for_status()
        names=re.findall(r'filename: "([^"]+)"',response.text)
        name=next((x for x in names if 'Regular' in x),names[0])
        for asset in [name,'OFL.txt' if category=='ofl' else 'LICENSE.txt']:
            target=directory/asset
            if not target.exists():
                response=requests.get(base+quote(asset),timeout=45); response.raise_for_status()
                target.write_bytes(response.content)
        return family,directory/name
    return family,None


def invented_word(rng):
    syllables=['ba','be','bi','bo','bra','da','de','di','dra','fa','fi','fra','ga','gi','ha','hi','ja','ji','ka','ki','la','li','ma','mi','na','ni','pa','pi','ra','ri','sa','si','ta','ti','va','vi','wa','ya','za','zi']
    # Balance every initial, especially I/J/F/T/R and vowel initials. A small
    # list of familiar names otherwise teaches almost no examples of some caps.
    word=str(rng.choice(list('ABCDEFGHIJKLMNOPQRSTUVWXYZ')))+''.join(str(x) for x in rng.choice(syllables,int(rng.integers(1,4))))
    return word


def label_for(rng,index):
    field=['record_code','region','province','health_facility_name','patient_full_name','other_risk_factor'][index%6]
    if field=='record_code':
        alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
        prefix=''.join(rng.choice(list(alphabet),int(rng.integers(1,4))))
        return field,prefix+'-'+''.join(rng.choice(list('0123456789'),int(rng.integers(4,8))))
    word=invented_word(rng)
    if field=='patient_full_name':
        name=word+' '+str(rng.choice(['','El ','Ben ','Ait ','Al ']))+invented_word(rng)
        return field,name.upper() if rng.random()<.2 else name
    if field=='region': return field,word+str(rng.choice(['',' Nord',' Sud',' Centre',' Est',' Ouest']))
    if field=='province': return field,str(rng.choice(['Province de ','Prefecture de ','']))+word
    if field=='health_facility_name': return field,str(rng.choice(['Centre de santé ','Clinique ','Dispensaire ','Health Centre ']))+word
    risk=['Asthme','Anémie chronique','Diabète gestationnel','Cardiopathie','Hypertension','Allergie sévère','Antécédent médical','Obésité','Suivi spécialisé','Trouble cardiaque','Pathologie rénale','Cicatrice ancienne','Fatigue importante','Risque obstétrical']
    return field,str(rng.choice(risk))+' '+str(int(rng.integers(1,100)))


def render_crop(text,font_path,rng):
    font=ImageFont.truetype(str(font_path),int(rng.integers(24,57)))
    x1,y1,x2,y2=font.getbbox(text)
    mask=Image.new('L',(x2-x1+8,y2-y1+8))
    ImageDraw.Draw(mask).text((4-x1,4-y1),text,font=font,fill=255)
    bounds=mask.getbbox()
    if bounds is None: raise ValueError('Blank text render')
    mask=mask.crop(bounds)
    # Variation reflects tight glyph detections, padding and occasional field context.
    pad_y=max(3,round(mask.height*rng.uniform(.12,.9)))
    pad_x=max(4,round(mask.height*rng.uniform(.15,1.)))
    trailing=round(mask.width*rng.uniform(.2,1.5)) if rng.random()<.2 else 0
    width=mask.width+2*pad_x+trailing; height=mask.height+2*pad_y
    paper=tuple(int(x) for x in rng.choice([[255,255,255],[248,232,237],[244,190,205],[247,244,232],[225,225,225]]))
    result=Image.new('RGB',(width,height),paper)
    ink=[(18,41,120),(20,65,160),(25,25,30),(45,49,70)][int(rng.integers(0,4))]
    result.paste(ink,(pad_x,pad_y,pad_x+mask.width,pad_y+mask.height),mask)
    if rng.random()<.15:
        ImageDraw.Draw(result).line((0,height-1,width,height-1),fill=(65,65,65),width=1)
    image=cv2.cvtColor(np.asarray(result),cv2.COLOR_RGB2BGR)
    if rng.random()<.85:
        image=augment_crop(image,rng,float(rng.uniform(.25,1.85)))
        # The pipeline rectifies line geometry. Train this residual correction
        # against the same labels rather than stretching a tilted line to fit.
        if rng.random()<.65: image=straighten_crop(image)
    if image.shape[1]>900 or image.shape[0]>128:
        scale=min(900/image.shape[1],128/image.shape[0])
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    return image


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'dataset/prepared/broad_form1_v3')
    parser.add_argument('--samples',type=int,default=24000)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    cv2.setNumThreads(1)
    names=sorted(set(BASE_FONTS+EXTRA_FONTS+NEW_FONTS)-HELD_OUT)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        fonts={name:path for name,path in pool.map(fetch_font,names) if path}
    assert not (set(fonts)&HELD_OUT)
    print(f'{len(fonts)} training font families; validation/test fonts remain excluded',flush=True)
    cmaps={name:set().union(*(set(table.cmap) for table in TTFont(path)['cmap'].tables)) for name,path in fonts.items()}
    source=ROOT/'dataset/prepared/camera_pipeline_crops_v2'
    originals=[json.loads(x) for x in (source/'manifest.jsonl').read_text().splitlines()]
    rows=[]
    for row in originals:
        if row['split']=='train':
            # Replay production crops without moving or re-encoding the source.
            rows.append({**row,'file_name':row['path'],'source_kind':'production_crop_replay'})
        else:
            rows.append({**row,'file_name':row['path']})
    args.output.mkdir(parents=True)
    font_names=sorted(fonts); count=0; rejected=0
    for index in range(args.samples):
        family=font_names[index%len(font_names)]; rng=np.random.default_rng(20261201+index)
        for attempt in range(20):
            # Font cycling and six field types must be independent: the font
            # count can be divisible by six, otherwise each font sees one field.
            field,label=label_for(rng,int(rng.integers(0,6)))
            if all(ord(x) in cmaps[family] for x in label): break
        else:
            rejected+=1; continue
        path=args.output/'images/train'/f'broad_{index:06d}.jpg'
        path.parent.mkdir(parents=True,exist_ok=True)
        image=render_crop(label,fonts[family],rng)
        cv2.imwrite(str(path),image,[cv2.IMWRITE_JPEG_QUALITY,90])
        rows.append({'path':str(path.resolve()),'file_name':str(path.resolve()),'text':label,'split':'train',
                     'font':family,'field':field,'group':f'broad_{index:06d}','variant':'clean',
                     'source_kind':'broad_form1_field_render','seed':20261201+index})
        count+=1
        if (index+1)%2000==0: print(f'{index+1}/{args.samples} broad training crops',flush=True)
    for split in ['train','val','test']:
        selected=[r for r in rows if r['split']==split]
        (args.output/f'{split}.txt').write_text(''.join(f'{r["file_name"]}\t{r["text"]}\n' for r in selected))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    report={'train_font_families':sorted(fonts),'held_out_font_families':sorted(HELD_OUT),
            'field_sampling':'Independent random field type for each font; no font/field cycling correlation.',
            'augmentation_severity_range':[.25,1.85],
            'new_training_crops':count,'unsupported_font_label_pairs_skipped':rejected,
            'counts':dict(collections.Counter(r['split'] for r in rows)),
            'validation_and_test':'Unmodified production pipeline crops; identical pixels and labels to v2.',
            'fixed_validation_manifest_sha256':hashlib.sha256((source/'val.txt').read_bytes()).hexdigest(),
            'form':'Form 1 only','languages':['en','fr'],'synthetic':True}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
