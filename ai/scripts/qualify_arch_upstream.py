#!/usr/bin/env python3
"""Include blank-field false detections in upstream acceptance, before OCR."""
import json
from pathlib import Path
import cv2
import numpy as np

WORK = Path(__file__).resolve().parents[2]/'ai/runs/arch_recovery'


def qualify(clean=False,output_prefix='clean'):
    summaries={}
    for cohort in ['grid','real','target']:
        output=WORK/((output_prefix+'_'+cohort+'_upstream') if clean else (cohort+'_raw_upstream'))
        report_path=output/'upstream_audit.json'
        result=json.loads(report_path.read_text())
        dataset=WORK/('clean_'+cohort+'_val' if clean else cohort+'_fresh_standardization')
        records=[json.loads(x) for x in (dataset/'annotations.jsonl').read_text().splitlines()]
        generation=json.loads((dataset/'report.json').read_text())
        if len(records)!=generation['raw_pages'] or generation['upstream_failures']:
            raise ValueError('Generated raw captures must all remain in the upstream denominator')
        if len(records)!=result['pages']:
            raise ValueError('Incomplete raw upstream audit')
        blanks=[]
        manifest=[]
        for record in records:
            path=output/record['name']/'pipeline.json'
            predicted={r['field_id']:r for r in json.loads(path.read_text())['fields']} if path.exists() else {}
            # Enrich saved detector crops from their generation provenance;
            # no OCR or recognition result is involved in this bookkeeping.
            for label in record['handwriting']:
                if label.get('consumption')=='presence_only':continue
                field={'record_code':'form_number','other_risk_factor':'other_risk_factors'}.get(label['field'],label['field'])
                item=predicted.get(field,{})
                if 'crop_corners' not in item or item.get('failure')=='no_handwriting_match':continue
                polygon=cv2.convexHull(np.float32(label['polygon']))
                overlap,_=cv2.intersectConvexConvex(polygon,cv2.convexHull(np.float32(item['crop_corners'])))
                sample=dict(path=str((output/item['crop_path']).resolve()),text=label['text'],split='val',
                    field=field,sample_id=record['name']+'__'+field,font=record['font'],
                    group=record['name'].split('_full')[0].split('_partial')[0],
                    glyph_coverage=float(overlap/max(1.,cv2.contourArea(polygon))),
                    source_kind='raw_pipeline_actual_ocr_input')
                source=record.get('real_handwriting_sources',{}).get(label['field'])
                sample['contains_real_handwriting']=bool(source)
                if source:
                    document=source['source_document']
                    sample.update(font='real_gnhk_'+document,group='gnhk_'+document,
                        real_handwriting_source_document=document,
                        real_handwriting_original_split=source['split'],
                        original_handwriting_sample_id=source['sample_id'])
                elif record['font'].startswith('real_gnhk_'):
                    sample['font']=record.get('fallback_font','allura')
                width,height=item['crop_width'],item['crop_height']
                transform=cv2.getPerspectiveTransform(np.float32(item['crop_corners']),
                    np.float32([[0,0],[width,0],[width,height],[0,height]]))
                sample['glyph_polygon_in_crop']=cv2.perspectiveTransform(np.float32(label['polygon'])[None],transform)[0].tolist()
                manifest.append(sample)
            for field,truth in record['expectations'].items():
                if truth['kind']!='text' or truth['value']!='': continue
                field={'record_code':'form_number','other_risk_factor':'other_risk_factors'}.get(field,field)
                item=predicted.get(field,{})
                matched=bool(item) and item.get('failure')!='no_handwriting_match'
                blanks.append(dict(page=record['name'],field=field,false_handwriting_assignment=matched))
        good=sum(not r['false_handwriting_assignment'] for r in blanks)
        result['blank_text_fields']=len(blanks)
        result['correct_blank_assignments']=good
        result['blank_assignment_accuracy']=good/max(1,len(blanks)) if blanks else 1.
        result['blank_predictions']=blanks
        (output/'evaluation_manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in manifest))
        result['passed']=not result['failures'] and result['complete_glyph_crop_recall']>=.99 and result['checkbox_accuracy']>=.99 and result['blank_assignment_accuracy']>=.99
        report_path.write_text(json.dumps(result,indent=2))
        summaries[cohort]={k:v for k,v in result.items() if k not in {'audit','checkbox_predictions','blank_predictions'}}
    return summaries


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(); parser.add_argument('--clean',action='store_true'); args=parser.parse_args()
    summary=qualify(clean=args.clean)
    (WORK/('clean_upstream_qualification.json' if args.clean else 'upstream_qualification.json')).write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
