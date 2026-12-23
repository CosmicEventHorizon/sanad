#!/usr/bin/env python3
"""Checkbox crops from independently labeled generated forms, keeping document splits."""
import json
from collections import Counter
from pathlib import Path
import cv2
ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/data/forms')
OUT=ROOT/'ai/runs/camera-recovery-v2/data/checkbox'

def main():
    OUT.mkdir(parents=True,exist_ok=True);rows=[]
    for folder in sorted(SOURCE.iterdir()):
        if not (folder/'annotations.jsonl').is_file():continue
        counts=Counter()
        for line in (folder/'annotations.jsonl').read_text().splitlines():
            r=json.loads(line);split=r['split'];split={'synthetic_test':'test','validation':'val'}.get(split,split)
            if split not in ['train','val','test'] or r['profile']!='clean' or counts[split]>=dict(train=40,val=10,test=10)[split]:continue
            path=(folder/'images'/r['image_filename']).resolve()
            if not path.is_relative_to(SOURCE) or not path.is_file():continue
            image=cv2.imread(str(path));h,w=image.shape[:2];counts[split]+=1
            for key,field in r['fields'].items():
                if field.get('status')!='KNOWN':continue
                options=field.get('components',[]) if field['kind']=='choice' else [dict(bbox=field['bbox'],checked=bool(field['canonical_value']))] if field['kind']=='checkbox' else []
                for j,option in enumerate(options):
                    x1,y1,x2,y2=option['bbox'];dx=(x2-x1)*.24;dy=(y2-y1)*.24
                    patch=image[max(0,round((y1-dy)*h)):min(h,round((y2+dy)*h)),max(0,round((x1-dx)*w)):min(w,round((x2+dx)*w))]
                    if patch.size==0:continue
                    dest=OUT/'images'/split/f'{folder.name}_{counts[split]}_{len(rows)}.png';dest.parent.mkdir(parents=True,exist_ok=True)
                    cv2.imwrite(str(dest),cv2.resize(patch,(48,48)))
                    rows.append(dict(path=str(dest.resolve()),checked=bool(option['checked']),split=split,group=str(path),form=folder.name,field=key))
        print(folder.name,dict(counts),flush=True)
    groups={split:{r['group'] for r in rows if r['split']==split} for split in ['train','val','test']}
    assert not (groups['train']&groups['val'] or groups['train']&groups['test'] or groups['test']&groups['val'])
    (OUT/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows));(OUT/'provenance.json').write_text(json.dumps(dict(counts=dict(Counter(r['split'] for r in rows)),source='Local labeled generated forms only; no Drive testdata',group_overlap=0),indent=2))

if __name__=='__main__':main()
