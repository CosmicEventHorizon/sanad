#!/usr/bin/env python3
"""Derive compositing cutouts from corrected real crops, retaining source ink."""
import argparse
import collections
import json
import unicodedata
import zipfile
from pathlib import Path
import cv2
import numpy as np
from prepare_real_handwriting_curriculum import ordered_quad,line_annotations
from real_handwriting_form_patches import foreground_alpha


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--raw',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--lines',action='store_true')
    p.add_argument('--resume-add-alpha',action='store_true')
    args=p.parse_args();cv2.setNumThreads(1)
    if args.output.exists() and not args.resume_add_alpha:raise SystemExit('Refusing to overwrite '+str(args.output))
    args.output.mkdir(parents=True,exist_ok=args.resume_add_alpha)
    groups=collections.defaultdict(list)
    for line in (args.source/'real_handwriting_manifest.jsonl').read_text().splitlines():
        row=json.loads(line)
        if row['split']=='test' or row.get('training_variant')!='clean':continue
        if row.get('quad_ordering')!='cyclic_minimum_sum_v2':raise ValueError('Uncorrected source geometry')
        groups[row['source_document']].append(row)
    result=[]
    with zipfile.ZipFile(args.raw/'train_data.zip') as archive:
        names={Path(name).stem:name for name in archive.namelist() if name.endswith('.json')}
        for document,rows in sorted(groups.items()):
            annotations=json.loads(archive.read(names[document]))
            if args.lines:annotations=line_annotations(annotations)
            for row in rows:
                index=int(row['sample_id'].rsplit('_',1)[1]);item=annotations[index]
                if unicodedata.normalize('NFC',item['text']).strip()!=row['text']:
                    raise ValueError('Annotation identity changed: '+row['sample_id'])
                polygon=item['polygon']
                original=np.float32([[polygon[f'x{k}'],polygon[f'y{k}']] for k in range(4)])
                matrix=cv2.getPerspectiveTransform(ordered_quad(original),np.float32(row['glyph_polygon_in_crop']))
                image=cv2.imread(row['path'])
                if image is None:raise FileNotFoundError(row['path'])
                mask=np.zeros(image.shape[:2],np.uint8)
                for polygon in item.get('word_polygons',[original]):
                    mapped=cv2.perspectiveTransform(np.float32(polygon)[None],matrix)[0]
                    cv2.fillConvexPoly(mask,cv2.convexHull(np.round(mapped).astype(np.int32)),255)
                mask=cv2.dilate(mask,np.ones((5,5),np.uint8))
                alpha=np.clip(foreground_alpha(image),0,255).astype(np.uint8)
                alpha[mask==0]=0
                alpha_target=args.output/'alpha'/row['split']/Path(row['path']).name
                alpha_target.parent.mkdir(parents=True,exist_ok=True)
                if not cv2.imwrite(str(alpha_target),alpha):raise OSError(alpha_target)
                isolated=np.where(mask[:,:,None]>0,image,255).astype(np.uint8)
                target=args.output/'images'/row['split']/Path(row['path']).name
                target.parent.mkdir(parents=True,exist_ok=True)
                if not cv2.imwrite(str(target),isolated):raise OSError(target)
                result.append({**row,'path':str(target),'file_name':str(target),'annotation_isolation':True,
                    'unfiltered_source_path':row['path'],'foreground_alpha_path':str(alpha_target)})
            if len(result)%1000<len(rows):print(len(result),'isolated word/line cutouts',flush=True)
    (args.output/'real_handwriting_manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in result))
    (args.output/'report.json').write_text(json.dumps({'kind':'Annotated foreground isolation for TRAINING compositing; not the unfiltered handwriting evaluation',
        'quad_ordering':'cyclic_minimum_sum_v2','source':str(args.source),'counts':dict(collections.Counter(r['split'] for r in result)),
        'test_excluded':True,'neighbor_ink_removed_using_word_polygons':True,
        'foreground_estimated_before_artificial_paper_boundary':True},indent=2)+'\n')


if __name__=='__main__':main()
