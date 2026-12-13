#!/usr/bin/env python3
"""Compare local CTC readers on saved, actual pipeline crops (desktop CPU)."""
import argparse
import copy
import json
from pathlib import Path
import time

import cv2
from benchmark_mobile_ocr import PaddleRecognizer
from dayone_field_parsing import apply_parsing
from evaluate_dayone_port import canonical

ROOT = Path(__file__).resolve().parents[2]
FORMS = ('identification_and_history', 'current_pregnancy',
         'early_postnatal_newborn', 'late_postnatal_newborn')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit-per-form', type=int, default=0)
    parser.add_argument('--models', nargs='+')
    parser.add_argument('--arabic', action='store_true')
    parser.add_argument('--cohort-directory',type=Path)
    args = parser.parse_args()
    candidates = {
        'ppocrv5_mobile': (ROOT/'ai/pretrained/latin_ppocrv5/recognizer.onnx', ROOT/'ai/pretrained/latin_ppocrv5/characters.txt'),
        'ppocrv5_crop_pilot': (ROOT/'ai/runs/ocr_recovery/latin_v5_pilot/inference/recognizer.onnx', ROOT/'ai/pretrained/latin_ppocrv5/characters.txt'),
        'ppocrv6_original': (ROOT/'ai/runs/ocr_recovery/paddle_original/inference/recognizer.onnx', ROOT/'app/src/main/assets/models/ppocrv6/ppocrv6_dict.txt'),
        'arabic_mobile': (ROOT/'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec.onnx', ROOT/'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec_dict.txt'),
        'arabic_tuned': (ROOT/'ai/runs/form_ocr_routing/arabic_pilot_balanced/inference/recognizer.onnx', ROOT/'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec_dict.txt'),
        'arabic_numeric': (ROOT/'ai/runs/form_ocr_routing/arabic_pilot_numeric/inference/recognizer.onnx', ROOT/'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec_dict.txt'),
    }
    results = []
    for model_name, (model, dictionary) in candidates.items():
        if args.models and model_name not in args.models:
            continue
        reader = PaddleRecognizer(model, dictionary, threads=2)
        forms=sorted(p.name for p in args.cohort_directory.iterdir() if (p/'evaluation.json').exists()) if args.cohort_directory else (('early_postnatal_newborn',) if args.arabic else FORMS)
        for form in forms:
            folder = args.cohort_directory/form if args.cohort_directory else ROOT/'ai/runs'/('dayone_arabic_validation' if args.arabic else 'dayone_port')/form
            truth = json.loads((folder/'evaluation.json').read_text())
            pipeline_path = next(folder.glob('*/pipeline.json'))
            report = json.loads(pipeline_path.read_text())
            anchors = json.loads((ROOT/'app/src/main/assets/forms'/form/'anchors.json').read_text())['classes']
            by_id = {a['field_id']: a for a in anchors}
            updated = copy.deepcopy(report)
            elapsed = 0.0
            predictions = []
            for field in updated['fields']:
                if args.limit_per_form and len(predictions) >= args.limit_per_form:
                    break
                if field.get('ocr_route') not in ('latin', 'arabic', 'numeric', 'date') or not field.get('crop_path'):
                    continue
                crop_path = folder/field['crop_path']
                if not crop_path.exists() and field.get('source_field'):
                    source_field = next(f for f in report['fields'] if f['field_id'] == field['source_field'])
                    crop_path = folder/source_field['crop_path']
                if not crop_path.exists() and field.get('source') == 'explicit_blood_pressure_pair':
                    crop_path = Path(str(crop_path).replace('diastolic_bp_mmhg', 'systolic_bp_mmhg'))
                image = cv2.imread(str(crop_path))
                if image is None:
                    raise FileNotFoundError(field['crop_path'])
                start = time.perf_counter()
                text, confidence = reader.recognize_scored(image)
                if model_name.startswith('arabic_'):
                    from form_configured_ocr import arabic_logical_order
                    text = arabic_logical_order(text)
                seconds = time.perf_counter()-start
                elapsed += seconds
                field.update(value=text, raw_text=text, confidence=confidence)
                field.pop('source', None)
                field.pop('source_field', None)
                predictions.append(dict(field_id=field['field_id'], text=text, seconds=seconds))
            updated = apply_parsing(updated, anchors)
            outputs = {f['field_id']: f for f in updated['fields']}
            scored = [];free_text=[];numbers=[]
            for item in truth['details']:
                if item['kind'] != 'text' or not item['nonblank']:
                    continue
                if item['field_id'] not in {p['field_id'] for p in predictions}:
                    continue
                field = outputs.get(item['field_id'], {})
                kind = by_id[item['field_id']].get('schema_rule', {}).get('type', 'string')
                correct=canonical(field.get('value', ''), 'text', kind) == canonical(item['expected'], 'text', kind)
                scored.append(correct)
                (numbers if by_id[item['field_id']].get('ocr_route') in ('numeric','date') else free_text).append(correct)
            row = dict(model=model_name, form=form, ocr_seconds=elapsed, crops=len(predictions),
                       nonblank_text_correct=sum(scored), nonblank_text_total=len(scored), predictions=predictions)
            row.update(free_text_correct=sum(free_text),free_text_total=len(free_text),numeric_date_correct=sum(numbers),numeric_date_total=len(numbers))
            results.append(row)
            print(json.dumps({k: v for k, v in row.items() if k != 'predictions'}), flush=True)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(dict(scope='Desktop CPU, two threads; OCR replay of saved production crops, not phone or end-to-end timings; organizer development examples.', results=results), indent=2))
        del reader


if __name__ == '__main__':
    main()
