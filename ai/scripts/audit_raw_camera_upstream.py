#!/usr/bin/env python3
"""Audit the complete raw-photo pipeline up to OCR, without loading an OCR model."""
import argparse
import collections
import json
from pathlib import Path

import cv2
import numpy as np
from diagnose_android_pipeline import CheckboxLinearClassifier, process_form, write_html
from evaluate_camera_form1_pipeline import session
from prepare_camera_pipeline_crops import FIELD_MAP


class CaptureOcrInputs:
    def __init__(self, assets):
        self.assets = assets

    def recognize(self, crop, directory):
        # Save the actual crop passed to the recognizer; perform no recognition.
        return dict(text='', confidence=0., tokens=[], pieces=[], ocr_input=crop)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dataset', type=Path, required=True)
    p.add_argument('--assets', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--resume-registered', action='store_true', help='Reuse successful template-registration reports when only the failure fallback changed.')
    args = p.parse_args()
    if args.output.exists() and not args.resume_registered:
        raise SystemExit('Refusing to overwrite existing audit')
    args.output.mkdir(parents=True,exist_ok=args.resume_registered)
    cv2.setNumThreads(2)
    spec = json.loads((args.assets / 'forms/pregnancy_monitoring/spec.json').read_text())
    anchors = json.loads((args.assets / spec['anchors']).read_text())['classes']
    anchor_model = session(args.assets / spec['pipeline']['anchor_detection']['model'])
    handwriting = session(args.assets / spec['pipeline']['handwriting_detection']['model'])
    classifier = CheckboxLinearClassifier(args.assets / spec['pipeline']['checkbox_recognition']['model'])
    template = cv2.imread(str(args.assets / spec['registration_template']))
    records = [json.loads(s) for s in (args.dataset / 'annotations.jsonl').read_text().splitlines()]
    reports, audits, checks, manifest, failures = [], [], [], [], []
    reused=0
    for index, row in enumerate(records):
        try:
            saved=args.output/Path(row['raw']).stem/'pipeline.json'
            if args.resume_registered and saved.exists():
                report=json.loads(saved.read_text())
                if report['standardization_mode']!='template_homography' or report['image']!=row['raw']:
                    raise ValueError('Cached page is not an unchanged successful registration')
                reused+=1
            else:
                report = process_form(Path(row['raw']), args.output, anchor_model, handwriting,
                                      anchors, spec, CaptureOcrInputs(args.assets), template, classifier)
            reports.append(report)
            predicted = {r['field_id']: r for r in report['fields']}
        except Exception as error:
            failures.append({'page': row['name'], 'error': repr(error)})
            predicted = {}
        for label in row['handwriting']:
            if label.get('consumption') == 'presence_only':
                continue
            field = FIELD_MAP.get(label['field'], label['field'])
            item = predicted.get(field, {})
            coverage = 0.
            matched = 'crop_corners' in item and item.get('failure') != 'no_handwriting_match'
            if matched:
                polygon = cv2.convexHull(np.float32(label['polygon']))
                corners = cv2.convexHull(np.float32(item['crop_corners']))
                overlap, _ = cv2.intersectConvexConvex(polygon, corners)
                coverage = float(overlap / max(1., cv2.contourArea(polygon)))
                sample=dict(path=str((args.output / item['crop_path']).resolve()),
                    text=label['text'], split='val', field=field, sample_id=row['name']+'__'+field,
                    font=row['font'], group=row['name'].split('_full')[0].split('_partial')[0],
                    glyph_coverage=coverage, source_kind='raw_pipeline_actual_ocr_input')
                source=row.get('real_handwriting_sources',{}).get(label['field'])
                sample['contains_real_handwriting']=bool(source)
                if source:
                    document=source['source_document']
                    sample.update(font='real_gnhk_'+document,group='gnhk_'+document,
                        real_handwriting_source_document=document,
                        real_handwriting_original_split=source['split'],
                        original_handwriting_sample_id=source['sample_id'])
                elif row['font'].startswith('real_gnhk_'):
                    sample['font']=row.get('fallback_font','allura')
                width,height=item['crop_width'],item['crop_height']
                transform=cv2.getPerspectiveTransform(np.float32(item['crop_corners']),
                    np.float32([[0,0],[width,0],[width,height],[0,height]]))
                sample['glyph_polygon_in_crop']=cv2.perspectiveTransform(np.float32(label['polygon'])[None],transform)[0].tolist()
                manifest.append(sample)
            audits.append(dict(page=row['name'], field=field, matched=matched,
                               coverage=coverage, complete=coverage >= .98))
        for field, truth in row['expectations'].items():
            if truth['kind'] == 'text':
                continue
            field = 'facility_mobility' if field == 'coverage_mode' else field
            value = predicted.get(field, {}).get('value', '')
            expected = truth['value']
            if truth['kind'] == 'checkbox_group':
                value = ','.join(sorted(filter(None, value.split(','))))
                expected = ','.join(sorted(filter(None, expected.split(','))))
            checks.append(dict(page=row['name'], field=field, expected=expected,
                               predicted=value, exact=expected == value))
        progress = dict(completed_pages=index+1, total_pages=len(records), ocr_run=False)
        (args.output / 'progress.json').write_text(json.dumps(progress, indent=2))
        if (index+1) % 10 == 0:
            print(f'{index+1}/{len(records)} full raw upstream audits', flush=True)
    good = sum(r['complete'] for r in audits)
    score = dict(pages=len(records), expected_fields=len(audits), correctly_cropped=good,
        complete_glyph_crop_recall=good/max(1, len(audits)),
        checkbox_fields=len(checks), correct_checkbox_fields=sum(r['exact'] for r in checks),
        checkbox_accuracy=sum(r['exact'] for r in checks)/max(1, len(checks)),
        ocr_run=False, missing_fields_stay_in_denominator=True, failures=failures,
        reused_successful_registration_pages=reused,
        audit=audits, checkbox_predictions=checks)
    score['passed'] = not failures and score['complete_glyph_crop_recall'] >= .99 and score['checkbox_accuracy'] >= .99
    (args.output / 'upstream_audit.json').write_text(json.dumps(score, indent=2))
    (args.output / 'evaluation_manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in manifest))
    write_html(args.output, reports)
    print(json.dumps({k:v for k,v in score.items() if k not in {'audit','checkbox_predictions'}}, indent=2))


if __name__ == '__main__':
    main()
