#!/usr/bin/env python3
"""Freeze completed GNHK documents into a bounded mixed-data pilot curriculum."""
import argparse
import collections
import hashlib
import json
import unicodedata
import zipfile
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--real-images',type=Path,required=True)
    p.add_argument('--raw',type=Path,required=True)
    p.add_argument('--completed-documents',type=int,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    args.output.mkdir(parents=True)
    rows=[json.loads(x) for x in (args.base/'manifest.jsonl').read_text().splitlines()]
    real=[]
    with zipfile.ZipFile(args.raw/'train_data.zip') as archive:
        names=sorted(n for n in archive.namelist() if n.endswith('.json'))[:args.completed_documents]
        for name in names:
            stem=Path(name).stem
            split='val' if int(hashlib.sha256(stem.encode()).hexdigest()[:8],16)%10==0 else 'train'
            for index,item in enumerate(json.loads(archive.read(name))):
                text=unicodedata.normalize('NFC',item['text']).strip()
                if item.get('type')!='H' or not text or '%' in text or len(text)>32: continue
                if any(unicodedata.category(c).startswith('L') and 'LATIN' not in unicodedata.name(c,'') for c in text): continue
                for variant in (['clean','augmented'] if split=='train' else ['clean']):
                    identity=f'gnhk_{stem}_{index:04d}'
                    path=args.real_images/'images'/split/(identity+'_'+variant+'.png')
                    if not path.exists(): continue  # tiny annotated geometry is excluded by the preparer
                    real.append({'path':str(path),'file_name':str(path),'text':text,'split':split,
                                 'group':'gnhk_'+stem,'sample_id':identity,'font':'real_handwriting',
                                 'field':'auxiliary_word','variant':'clean','training_variant':variant,
                                 'source_kind':'real_handwriting','preprocessing':'deskew',
                                 'annotation_crop':True,'license':'CC-BY-4.0'})
    rows.extend(real)
    train_groups={r['group'] for r in rows if r['split']=='train'}
    assert not train_groups.intersection(r['group'] for r in rows if r['split']!='train')
    for split in ['train','val','test']:
        (args.output/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in rows if r['split']==split))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    (args.output/'real_handwriting_manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in real))
    selected=[]
    for is_real in [False,True]:
        subset=[r for r in rows if r['split']=='val' and (r['font']=='real_handwriting')==is_real]
        selected.extend(sorted(subset,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:64])
    (args.output/'pilot_val.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in selected))
    report={'kind':'Bounded mixed real-handwriting/Latin Form 1 recognition pilot; not end-to-end acceptance',
            'completed_real_training_archive_documents':len(names),'source_groups_disjoint':True,
            'official_real_test_not_used':True,'selection_unique_crops':len(selected),
            'selection':'64 real words + 64 Form 1 fields, equal weight; clean prepared crops',
            'real_counts':dict(collections.Counter(r['split'] for r in real)),
            'counts':dict(collections.Counter(r['split'] for r in rows)),
            'base':str(args.base),'real_images':str(args.real_images)}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
