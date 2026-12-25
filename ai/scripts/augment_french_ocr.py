#!/usr/bin/env python3
"""Independent French vocabulary rendering; never consumes evaluation photos/text."""
import hashlib,json,os,random,shutil
from collections import Counter
from pathlib import Path
import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from wordfreq import top_n_list
from robust_crop_processing import augment_crop
from prepare_production_ocr import ROOT,ORGANIZER

def main():
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    out=ROOT/'ai/runs/production-completion/ocr_data'
    target=out/'french';target.mkdir(exist_ok=True);cv2.setNumThreads(1)
    alphabet=set((ROOT/'app/src/main/assets/models/ppocrv5_latin/ppocrv6_dict.txt').read_text()+' ')
    words=[w for w in top_n_list('fr',40000) if 2<=len(w)<=22 and all(c in alphabet for c in w) and any(c.isalpha() for c in w)]
    fonts=[p for p in (ORGANIZER/'data/handwriting_fonts').rglob('*.ttf') if not any(s in p.name.lower() for s in ['amiri','aref','lateef','scheher','mirza','reem'])]
    partitions={s:[] for s in ['train','val','test']}
    for word in words:
        bucket=int(hashlib.sha256(word.encode()).hexdigest()[:8],16)%10
        partitions['train' if bucket<8 else 'val' if bucket==8 else 'test'].append(word)
    rows=[]
    for i in range(15000):
        if i%500==0:
            assert shutil.disk_usage(ROOT).free>12.5*2**30
            print('french',i,flush=True)
        rng=random.Random(202612250000+i);bucket=i%100
        split='train' if bucket<80 else 'val' if bucket<90 else 'test'
        # Split vocabulary too: validation words cannot be memorized in training.
        split_words=partitions[split]
        if i%10==0:
            text=''.join(rng.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789') for _ in range(rng.randint(3,10)))
        else:
            text=' '.join(rng.choices(split_words,k=rng.choices([1,2,3],[.65,.25,.10])[0]))
            if rng.random()<.5:text=text[0].upper()+text[1:]
        font=ImageFont.truetype(str(fonts[i%len(fonts)]),rng.randint(38,65));box=font.getbbox(text)
        image=Image.new('RGB',(max(20,box[2]-box[0]+24),max(28,box[3]-box[1]+24)),rng.choice([(248,198,212),(245,245,240)]))
        ImageDraw.Draw(image).text((12-box[0],12-box[1]),text,font=font,fill=rng.choice([(35,60,135),(20,20,20),(45,45,45)]))
        pixels=augment_crop(cv2.cvtColor(np.array(image),cv2.COLOR_RGB2BGR),np.random.default_rng(241225+i),.6 if split=='train' else .9)
        path=target/split/f'{i:05}.jpg';path.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(path),pixels,[cv2.IMWRITE_JPEG_QUALITY,90])
        rows.append(dict(path=str(path),text=text,split=split,group=f'french_render_{i}',kind='french',task='text',numeric=False,
                         font=str(fonts[i%len(fonts)]),license='Wordfreq vocabulary CC-BY-SA-4.0; Robyn Speer and wordfreq contributors; local organizer font rendering'))
    (target/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    old=[json.loads(l) for l in (out/'latin/manifest.jsonl').read_text().splitlines()]
    merged=old+rows;selected=[]
    for split in ['train','val','test']:
        candidates=sorted([r for r in merged if r['split']==split],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())
        if split=='train':
            chosen=[r for r in candidates if r['kind']=='real'][:30000]+[r for r in candidates if r['kind']=='french'][:12000]+[r for r in candidates if r['kind'] not in ['real','french']][:18000]
        else:
            # Preserve existing independent qualification sets and add French;
            # report each source separately instead of hiding regressions.
            chosen=[r for r in candidates if r['kind']!='french']+[r for r in candidates if r['kind']=='french'][:512]
        selected+=chosen
        (out/'latin'/f'{split}.txt').write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in chosen))
    (out/'latin/manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in selected))
    (target/'ATTRIBUTION.md').write_text('Vocabulary: wordfreq by Robyn Speer and contributors, https://github.com/rspeer/wordfreq . Data CC-BY-SA-4.0, https://creativecommons.org/licenses/by-sa/4.0/ . Renderings and transcriptions derived from this vocabulary are CC-BY-SA-4.0. Font assets supplied with local organizer dataset. No Drive evaluation inputs used.\n')
    report=dict(splits=dict(Counter(r['split'] for r in selected)),kinds=dict(Counter(r['kind'] for r in selected)),drive_testdata_used=False)
    (target/'report.json').write_text(json.dumps(report,indent=2));print(report,flush=True)

if __name__=='__main__':main()
