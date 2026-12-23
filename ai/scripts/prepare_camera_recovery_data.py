#!/usr/bin/env python3
"""Independent all-form OCR corpus with disjoint source groups and fixed camera validation."""
import argparse,hashlib,json,unicodedata
from collections import Counter,defaultdict
from pathlib import Path
import cv2
import numpy as np
from robust_crop_processing import augment_crop

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')

def visual_arabic(text):
    # CTC scans pixels left to right. Preserve number/Latin runs in mixed text.
    pieces=[];run=''
    for c in text:
        arabic=c.isalpha() and any(a<=ord(c)<=b for a,b in ((0x600,0x6ff),(0x750,0x77f),(0x8a0,0x8ff),(0xfb50,0xfdff),(0xfe70,0xfeff)))
        if arabic:
            if run:pieces.append(run);run=''
            pieces.append(c)
        else:run+=c
    if run:pieces.append(run)
    return ''.join(reversed(pieces))

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'ai/runs/camera-recovery-v2/data');args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True);report={};all_records=[]
    corpora={}
    for language,name in [('latin','latin_ocr_mixed_v4'),('arabic','arabic_ocr_mixed_v3')]:
        corpora[language]=[json.loads(x) for x in (SOURCE/f'data/processed/{name}/labels.jsonl').read_text().splitlines()]
    numeric=[]
    for task in ['numbers','dates']:
        for line in (SOURCE/f'data/{task}/labels.jsonl').read_text().splitlines():
            row=json.loads(line);row['image']=str(SOURCE/'data'/task/row['image']);row['source_image']=str(row['image']);row['task']=task;numeric.append(row)
    for language in ['latin','arabic']:
        folder=args.output/language;folder.mkdir(exist_ok=True)
        dictionary=(ROOT/('.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt' if language=='latin' else 'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec_dict.txt')).read_text().splitlines()
        alphabet=set(''.join(dictionary)+' ');records=[];skipped=Counter();seen=set()
        for row in corpora[language]+numeric:
            path=Path(row['image']).resolve()
            # Resolve before opening: never follow old dataset links onto another drive.
            if not path.is_relative_to(SOURCE) or not path.is_file():skipped['missing_or_outside_source']+=1;continue
            text=unicodedata.normalize('NFC',str(row['text'])).strip()
            if not text or len(text)>80 or any(c not in alphabet for c in text):skipped['unsupported_label']+=1;continue
            split=row['split'];split='test' if split=='synthetic_test' else split
            if split not in ['train','val','test']:skipped['unknown_split']+=1;continue
            key=str(path)
            if key in seen:continue
            seen.add(key)
            group=str(Path(row.get('source_image',path)).resolve())
            records.append(dict(path=key,text=text,training_text=visual_arabic(text) if language=='arabic' else text,split=split,group=group,language=language,task=row.get('task','text')))
        groups=defaultdict(set)
        for r in records:groups[r['group']].add(r['split'])
        # Preserve evaluation splits and drop conflicting training groups instead of leaking.
        conflicts={g for g,s in groups.items() if len(s)>1}
        records=[r for r in records if r['group'] not in conflicts]
        for split in ['train','val','test']:
            subset=[r for r in records if r['split']==split]
            (folder/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["training_text"]}\n' for r in subset))
        validation=sorted((r for r in records if r['split']=='val'),key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:512]
        camera=[]
        for i,row in enumerate(validation):
            image=cv2.imread(row['path'])
            if image is None:raise ValueError(row['path'])
            target=folder/'camera_val'/f'{i:05d}.jpg';target.parent.mkdir(exist_ok=True)
            image=augment_crop(image,np.random.default_rng(20261222+i),1.25)
            cv2.imwrite(str(target),image,[cv2.IMWRITE_JPEG_QUALITY,90])
            camera.append(dict(row,path=str(target.resolve()),original_path=row['path'],split='camera_val'))
        (folder/'camera_val.txt').write_text(''.join(f'{r["path"]}\t{r["training_text"]}\n' for r in camera))
        (folder/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records+camera))
        report[language]=dict(counts=dict(Counter(r['split'] for r in records+camera)),tasks=dict(Counter(r['task'] for r in records)),excluded=dict(skipped),conflicting_groups_dropped=len(conflicts),source_group_overlap=0)
        all_records.extend(records+camera)
    report['provenance']='Only local organizer-generated labeled crops/numbers/dates; no Drive testdata. Training degradation is generated online, leaving labels unchanged.'
    report['manifest_sha256']=hashlib.sha256(''.join(json.dumps(r,sort_keys=True,ensure_ascii=False) for r in all_records).encode()).hexdigest()
    (args.output/'provenance.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':main()
