#!/usr/bin/env python3
"""Re-run production label/handwriting assignment and save only actual OCR inputs."""
from __future__ import annotations
import argparse
import collections
import html
import json
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort
from diagnose_android_pipeline import Detection,run_detector,match_handwriting,rectify_detection,canonical_anchor_geometry,refine_missing_handwriting

ROOT=Path(__file__).resolve().parents[2]
FIELD_MAP={'record_code':'form_number','other_risk_factor':'other_risk_factors'}


def session(path):
    options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
    return ort.InferenceSession(str(path),sess_options=options,providers=['CPUExecutionProvider'])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=ROOT/'dataset/prepared/camera_form1_v2')
    parser.add_argument('--handwriting',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--splits',nargs='+',default=['train','val','test'])
    parser.add_argument('--limit',type=int)
    parser.add_argument('--pages',nargs='+',help='Named regression cases; audits remain scoped to this subset.')
    parser.add_argument('--padding',type=float)
    parser.add_argument('--assets',type=Path,default=ROOT/'app/src/main/assets')
    parser.add_argument('--field-refinement',action='store_true')
    parser.add_argument('--infer-text-anchors','--registered-template-geometry',dest='infer_text_anchors',action='store_true')
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    cv2.setNumThreads(2); args.output.mkdir(parents=True)
    assets=args.assets
    spec=json.loads((assets/'forms/pregnancy_monitoring/spec.json').read_text())
    anchors=json.loads((assets/spec['anchors']).read_text())['classes']
    anchor_model=session(assets/spec['pipeline']['anchor_detection']['model'])
    handwriting_model=session(args.handwriting)
    records=[json.loads(x) for x in (args.dataset/'annotations.jsonl').read_text().splitlines()]
    records=[x for x in records if x['split'] in args.splits]
    if args.pages:records=[x for x in records if x['name'] in set(args.pages)]
    if args.limit: records=records[:args.limit]
    rows=[]; evaluation_rows=[]; audit=[]; counts=collections.defaultdict(collections.Counter)
    for index,record in enumerate(records):
        source=cv2.imread(str(args.dataset/'handwriting/images'/record['split']/(record['name']+'.jpg')))
        boxes,_,_=run_detector(source,anchor_model,spec['pipeline']['anchor_detection'],len(anchors))
        by_class={}
        for box in boxes:
            if box.class_id not in by_class or box.confidence>by_class[box.class_id].confidence:
                by_class[box.class_id]=box
        if args.infer_text_anchors:
            # Every prepared page has measured template registration. Geometry
            # can be inferred; handwriting/checkbox content still comes from pixels.
            for anchor in anchors:
                class_id=anchor['class_id']
                if class_id not in by_class:
                    x1,y1,x2,y2=anchor['canonical_anchor']
                    by_class[class_id]=Detection((x1+x2)*1654/2,(y1+y2)*2339/2,(x2-x1)*1654,(y2-y1)*2339,0.,.5,class_id)
            by_class=canonical_anchor_geometry(by_class,anchors)
        hands,_,_=run_detector(source,handwriting_model,spec['pipeline']['handwriting_detection'],1)
        if args.field_refinement or spec['pipeline']['handwriting_detection'].get('field_refinement',False):
            hands,_=refine_missing_handwriting(source,handwriting_model,spec['pipeline']['handwriting_detection'],by_class,anchors,hands)
        matches,costs=match_handwriting(by_class,anchors,hands)
        for expected in record['handwriting']:
            if expected.get('consumption')=='presence_only': continue
            field=FIELD_MAP.get(expected['field'],expected['field']); split=record['split']
            counts[split]['expected']+=1
            matched=matches.get(field)
            result={'page':record['name'],'field':field,'expected':expected['text'],'split':split,'matched':matched is not None}
            if matched is not None:
                padding=args.padding if args.padding is not None else spec['pipeline']['handwriting_detection']['crop_padding']
                crop,corners=rectify_detection(source,matched,padding)
                polygon=np.float32(expected['polygon'])
                intersection,_=cv2.intersectConvexConvex(cv2.convexHull(polygon),cv2.convexHull(corners))
                coverage=float(intersection/max(1.,cv2.contourArea(polygon)))
                result.update(coverage=coverage,assignment_cost=costs[field],handwriting_detection=matched.__dict__)
                # Always report consumed inputs, even when a bad assignment makes
                # them unsuitable as supervised training samples.
                relative=Path('images')/split/(record['name']+'__'+field+'.jpg')
                destination=args.output/relative; destination.parent.mkdir(parents=True,exist_ok=True)
                cv2.imwrite(str(destination),crop,[cv2.IMWRITE_JPEG_QUALITY,96])
                result['file_name']=relative.as_posix()
                sample={'path':str(destination.resolve()),'file_name':relative.as_posix(),'text':expected['text'],
                        'split':split,'font':record['font'],'field':field,
                        'group':record['name'].split('_partial')[0].split('_full')[0],
                        'sample_id':record['name']+'__'+field,
                        'variant':'clean','source_kind':'camera_production_detector_crop',
                        'glyph_coverage':coverage,'training_eligible':coverage>=.98}
                real_source=record.get('real_handwriting_sources',{}).get(expected['field'])
                sample['contains_real_handwriting']=bool(real_source)
                if real_source:
                    document=real_source['source_document']
                    sample.update(font='real_gnhk_'+document,group='gnhk_'+document,
                        real_handwriting_source_document=document,real_handwriting_original_split=real_source['split'],
                        original_handwriting_sample_id=real_source['sample_id'])
                elif record['font'].startswith('real_gnhk_'):
                    sample['font']=record.get('fallback_font','allura')
                ch,cw=crop.shape[:2]
                input_matrix=cv2.getPerspectiveTransform(corners,np.float32([[0,0],[cw,0],[cw,ch],[0,ch]]))
                sample['glyph_polygon_in_crop']=cv2.perspectiveTransform(polygon[None],input_matrix)[0].tolist()
                # Evaluation must read every crop the application would consume,
                # including incomplete crops. Only supervised training excludes
                # labels whose writing was cut off by detection or assignment.
                evaluation_rows.append(sample)
                if coverage>=.98:
                    counts[split]['correctly_covered']+=1
                    rows.append(sample)
                else:
                    counts[split]['truncated_or_wrong_assignment']+=1
            else:
                counts[split]['missed']+=1
            audit.append(result)
        if (index+1)%20==0: print(f'{index+1}/{len(records)} production pages',flush=True)
    for split in args.splits:
        selected=[x for x in rows if x['split']==split]
        (args.output/f'{split}.txt').write_text(''.join(f'{x["file_name"]}\t{x["text"]}\n' for x in selected))
    (args.output/'manifest.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))
    (args.output/'evaluation_manifest.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in evaluation_rows))
    report={'handwriting_model':str(args.handwriting),'padding':args.padding,'infer_text_anchors':args.infer_text_anchors,'counts':{k:dict(v) for k,v in counts.items()},
            'selected_regression_pages':args.pages,
            'field_refinement':args.field_refinement or spec['pipeline']['handwriting_detection'].get('field_refinement',False),
            'registered_template_geometry':args.infer_text_anchors,'checkbox_states_inferred':False,
            'expected_fields':len(audit),'correctly_cropped':len(rows),
            'complete_glyph_crop_recall':len(rows)/max(1,len(audit)),
            'misses_remain_in_denominator':True,'audit':audit}
    (args.output/'detection_audit.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    sections=[]
    for item in audit[:200]:
        picture=f'<img src="{html.escape(item["file_name"])}">' if 'file_name' in item else '<p>No handwriting assigned</p>'
        sections.append(f'<section><h3>{html.escape(item["page"]+" / "+item["field"])}</h3>{picture}<p>Expected: {html.escape(item["expected"])} · glyph coverage: {item.get("coverage",0):.1%}</p></section>')
    page='<!doctype html><meta charset="utf-8"><style>body{font:16px system-ui;background:#101d2a;color:#eee;margin:32px}section{padding:18px;background:#1c3044;margin:16px 0}img{max-width:95%;max-height:110px;background:white}</style><h1>Actual OCR inputs from the camera pipeline</h1><p>Missing and truncated fields count as failures. Only crops sent to OCR are pictured.</p>'+''.join(sections)
    (args.output/'index.html').write_text(page)
    print(json.dumps({k:v for k,v in report.items() if k!='audit'},indent=2),flush=True)


if __name__=='__main__': main()
