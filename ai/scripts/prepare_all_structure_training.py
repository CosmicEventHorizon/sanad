#!/usr/bin/env python3
"""Bounded four-process preparation, followed by one source-disjoint dataset."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import yaml
from prepare_structure_training import FORMS, ROOT, link, reserve, finalize_existing


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--merge-existing',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=a.merge_existing or a.resume)
    parts=out.parent/(out.name+'_parts');parts.mkdir(exist_ok=a.merge_existing or a.resume)
    def run(form):
        if a.resume and (parts/form).is_dir():
            finalize_existing(parts/form,[form])
            print('VALIDATED',form,flush=True)
            return
        with (parts/(form+'.log')).open('w') as log:
            subprocess.run(['rtk','proxy','python','ai/scripts/prepare_structure_training.py','--output',str(parts/form),'--forms',form],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
        print('PREPARED',form,flush=True)
    if not a.merge_existing:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run,FORMS))
    else:
        for form in FORMS:
            finalize_existing(parts/form,[form])
    report=dict(forms={},drive_testdata_used=False,source_groups_disjoint=True,shared_classes=['checkbox_outline','table_cell_outline'],scope='Generated organizer pages; not real-camera accuracy')
    manifest=[]
    for form in FORMS:
        reserve();part=parts/form
        meta=json.loads((part/'provenance.json').read_text());report['forms'].update(meta['forms'])
        manifest.extend(map(json.loads,(part/'manifest.jsonl').read_text().splitlines()))
        for category in ['shared','labels','previews']:
            for path in (part/category).rglob('*'):
                if path.is_file():
                    target=out/category/path.relative_to(part/category)
                    if path.name=='dataset.yaml':
                        if category=='shared':continue
                        config=yaml.safe_load(path.read_text());config['path']=str(target.parent)
                        target.parent.mkdir(parents=True,exist_ok=True);target.write_text(yaml.safe_dump(config,sort_keys=False))
                    else:link(path,target)
    shared=out/'shared'
    (shared/'dataset.yaml').write_text(yaml.safe_dump(dict(path=str(shared),train='images/train',val='images/val',test='images/test',names={0:'checkbox_outline',1:'table_cell_outline'}),sort_keys=False))
    report['shared_images']={s:len(list((shared/'images'/s).glob('*.jpg'))) for s in ('train','val','test')}
    for split in ['train','val','test']:
        ids={int(line.split()[0]) for p in (shared/'labels'/split).glob('*.txt') for line in p.read_text().splitlines()}
        assert ids=={0,1}, 'Both outline classes must be present in the combined dataset'
    groups={s:{r['group'] for r in manifest if r['split']==s} for s in ('train','val','test')}
    assert not(groups['train']&groups['val'] or groups['train']&groups['test'] or groups['val']&groups['test'])
    (out/'manifest.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in manifest))
    (out/'provenance.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)


if __name__=='__main__':main()
