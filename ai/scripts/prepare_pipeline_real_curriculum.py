#!/usr/bin/env python3
"""Align OCR learning with current detector crops and current preprocessing."""
import argparse
import collections
import concurrent.futures
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_mobile_ocr import augmentation_seed
from robust_crop_processing import augment_crop,preprocess_crop,straighten_crop


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--training-crops',type=Path,nargs='+',required=True)
    p.add_argument('--evaluation-crops',type=Path,required=True)
    p.add_argument('--additional-evaluation-crops',type=Path,nargs='*',default=[])
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--preprocessing',choices=['deskew','protected_deskew','detector_deskew'],default='protected_deskew')
    p.add_argument('--extra-real',type=Path,nargs='*',default=[])
    p.add_argument('--include-all-target-fonts',action='store_true',help='Train the two original target styles previously reserved for unseen-font diagnostics; stop claiming those styles are unseen.')
    p.add_argument('--reuse-preprocessed-base',action='store_true',help='Reuse audited base pixels only when their preprocessing hash matches; replace detector replay and camera evaluation crops.')
    args=p.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    args.output=args.output.resolve(); args.output.mkdir(parents=True)
    cv2.setNumThreads(1)
    read=lambda path:[json.loads(x) for x in path.read_text().splitlines()]
    rows=read(args.base/'manifest.jsonl')
    preprocessing_hash=hashlib.sha256(Path(__file__).with_name('robust_crop_processing.py').read_bytes()).hexdigest()
    if args.reuse_preprocessed_base:
        previous=json.loads((args.base/'report.json').read_text())
        if previous.get('preprocessing_sha256')!=preprocessing_hash or previous.get('preprocessing')!=args.preprocessing:
            raise ValueError('Cannot reuse pixels after preprocessing changed')
        rows=[r for r in rows if r.get('source_kind')!='camera_production_detector_crop']
    for manifest in args.extra_real:
        extra=read(manifest)
        assert all(r['font']=='real_handwriting' for r in extra)
        rows.extend(extra)
    # Old two-font replay is replaced by crops from the actual current detector.
    rows=[r for r in rows if r.get('source_kind')!='production_crop_replay']
    evaluation_folders=[args.evaluation_crops,*args.additional_evaluation_crops]
    fresh_eval=[r for folder in evaluation_folders for r in read(folder/'evaluation_manifest.jsonl')]
    def real_source(row):
        return row['font']=='real_handwriting' or row.get('contains_real_handwriting',False) or row['font'].startswith('real_gnhk_')
    evaluation_values={r['text'] for r in rows+fresh_eval if r['split']!='train' and not real_source(r)}
    jobs=[]; retained=[]; removed=collections.Counter();reused_base_pixels=0
    for row in rows:
        if row['font']=='real_handwriting':
            if row.get('quad_ordering')!='cyclic_minimum_sum_v2':
                raise ValueError('Legacy real crop geometry cannot enter a new training curriculum: '+row['path'])
            retained.append(row); continue
        if row['split']=='train' and not real_source(row) and row['text'] in evaluation_values:
            removed['base_training_value_overlap']+=1; continue
        if args.reuse_preprocessed_base:
            if row.get('preprocessing')!=args.preprocessing:
                raise ValueError('Base row has a different preprocessing mode: '+row['path'])
            retained.append(row);reused_base_pixels+=1;continue
        jobs.append(row)
    for folder in args.training_crops:
        for row in read(folder/'manifest.jsonl'):
            assert row['split']=='train'
            if not real_source(row) and row['text'] in evaluation_values:
                removed['production_training_value_overlap']+=1; continue
            for variant in ['clean','augmented']:
                jobs.append({**row,'source_kind':'production_crop_replay','raw_source_path':row['path'],
                             'training_variant':variant,'preprocessing':'deskew'})
    for row in fresh_eval:
        jobs.append({**row,'raw_source_path':row['path'],'training_variant':'clean',
                     'evaluation_set':'broad_camera','preprocessing':'deskew'})
    train_groups={r['group'] for r in jobs+retained if r['split']=='train'}
    assert not train_groups.intersection(r['group'] for r in jobs+retained if r['split']!='train')
    def render(row):
        raw=row.get('raw_source_path',row['path'])
        image=cv2.imread(raw)
        if image is None: raise FileNotFoundError(raw)
        if row.get('source_kind')=='broad_form1_field_render':
            margin=max(4,int(np.ceil(image.shape[0]*.15)))
            image=cv2.copyMakeBorder(image,margin,margin,margin,margin,cv2.BORDER_CONSTANT,value=(255,255,255))
        variant=row.get('training_variant','clean')
        seed=row.get('augmentation_seed',int(hashlib.sha256((raw+'|current_pipeline').encode()).hexdigest()[:8],16))
        rng=np.random.default_rng(seed)
        if variant=='augmented': view,augmentation=augment_crop(image,rng,float(rng.uniform(.4,1.7)),return_transform=True)
        else: view,augmentation=image,np.eye(3)
        protection=.6 if args.preprocessing=='detector_deskew' else .8 if args.preprocessing=='protected_deskew' else 0.
        view,processing=straighten_crop(view,return_transform=True,protect_center=protection)
        coverage=None
        if row.get('glyph_polygon_in_crop') is not None:
            polygon=cv2.perspectiveTransform(np.float32(row['glyph_polygon_in_crop'])[None],processing@augmentation)[0]
            vh,vw=view.shape[:2]
            area,_=cv2.intersectConvexConvex(cv2.convexHull(polygon),np.float32([[0,0],[vw,0],[vw,vh],[0,vh]]))
            coverage=float(area/max(1.,cv2.contourArea(polygon)))
            if coverage<.98 and (row['split']=='train' or row.get('glyph_coverage',1.)>=.98):
                raise ValueError(f'Preprocessing clipped a supervised glyph: {raw} / {variant}: {coverage:.3f}')
        identity=hashlib.sha256((raw+'|'+variant).encode()).hexdigest()[:24]
        path=args.output/'images'/row['split']/(identity+'.png'); path.parent.mkdir(parents=True,exist_ok=True)
        if not cv2.imwrite(str(path),view): raise OSError(path)
        return {**row,'path':str(path),'file_name':str(path),'raw_source_path':raw,'augmentation_seed':seed,
                'preprocessing':args.preprocessing,'preprocessing_glyph_coverage':coverage,'variant':'clean'}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for index,row in enumerate(pool.map(render,jobs)):
            retained.append(row)
            if (index+1)%2000==0: print(index+1,'/',len(jobs),'aligned crops',flush=True)
    rows=retained
    training_fonts={r['font'] for r in rows if r['split']=='train'}
    if not args.include_all_target_fonts:
        assert not training_fonts.intersection({'parisienne','nothingyoucoulddo'})
    for split in ['train','val','test']:
        (args.output/f'{split}.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in rows if r['split']==split))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    # Equal representation of every production font and both real word/line
    # subsets. These copies are checkpoint-selection views, not unique cases.
    selected=[]
    by_font=collections.defaultdict(list)
    for row in rows:
        if row.get('evaluation_set')=='broad_camera': by_font[row['font']].append(row)
    key=lambda r:hashlib.sha256(r.get('sample_id',r['path']).encode()).hexdigest()
    for font,group in sorted(by_font.items()): selected.append(sorted(group,key=key)[0])
    for field in ['auxiliary_word','auxiliary_line']:
        group=[r for r in rows if r['split']=='val' and r.get('field')==field]
        selected.extend(sorted(group,key=key)[:32])
    selection=[]
    for index,row in enumerate(selected):
        raw=row.get('raw_source_path',row['path']); image=cv2.imread(raw)
        if image is None: raise FileNotFoundError(raw)
        for condition in ['clean','camera','hard']:
            crop=image if condition=='clean' else augment_crop(image,np.random.default_rng(augmentation_seed(row,condition)),1 if condition=='camera' else 1.6)
            # Real words/lines already contain the conservative crop stage.
            if condition!='clean' or 'raw_source_path' in row: crop=preprocess_crop(crop,args.preprocessing)
            path=args.output/'selection_images'/f'{index:03d}_{condition}.png'; path.parent.mkdir(exist_ok=True)
            if not cv2.imwrite(str(path),crop): raise OSError(path)
            selection.append({'path':str(path),'text':row['text'],'source':raw,'condition':condition,'font':row['font']})
    (args.output/'pilot_val.txt').write_text(''.join(f'{r["path"]}\t{r["text"]}\n' for r in selection))
    (args.output/'selection_manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in selection))
    report={'kind':'Latin Form 1 production-crop alignment plus auxiliary real handwriting; within-style validation',
            'source_groups_disjoint':True,'font_validation_is_unseen_style':False,
            'held_out_untrained_font_families':[] if args.include_all_target_fonts else ['parisienne','nothingyoucoulddo'],
            'all_original_target_fonts_allowed_in_training':args.include_all_target_fonts,
            'production_validation_fonts':len(by_font),'checkpoint_selection_unique_crops':len(selected),
            'checkpoint_selection_views':len(selection),'preprocessing':args.preprocessing,
            'preprocessing_sha256':preprocessing_hash,
            'counts':dict(collections.Counter(r['split'] for r in rows)),
            'training_sources':dict(collections.Counter(r.get('source_kind') for r in rows if r['split']=='train')),
            'removed':dict(removed),'production_raw_evaluation_manifest':str(args.evaluation_crops/'evaluation_manifest.jsonl')}
    report['production_raw_evaluation_manifests']=[str(folder/'evaluation_manifest.jsonl') for folder in evaluation_folders]
    report['real_handwriting_uses_source_document_separation_not_word_exclusion']=True
    report['base_pixels_reused_without_resampling']=reused_base_pixels
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()
