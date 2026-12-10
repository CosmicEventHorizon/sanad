#!/usr/bin/env python3
"""Consolidate experiments and fail closed when long-training quality is unproven."""
from __future__ import annotations
import argparse
import hashlib
import html
import json
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'ai/runs/ocr_recovery'


def read(path):
    return json.loads(path.read_text()) if path.exists() else None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--android-checks-passed',action='store_true')
    args=parser.parse_args()
    gates=read(ROOT/'ai/config/ocr_recovery_gates.json')
    names=[('PP-OCRv6 original','camera_crops_original.json'),
           ('PP-OCRv6 camera crop pilot','camera_crops_pilot.json'),
           ('Latin PP-OCRv5 mobile original','camera_crops_latin_v5.json'),
           ('Latin PP-OCRv5 mobile crop pilot','camera_crops_latin_v5_pilot.json')]
    comparisons=[]
    for label,filename in names:
        item=read(RUN/filename)
        if item:
            comparisons.append({'name':label,'report':filename,'model':item['model'],
                                'score':item['scores']['clean/raw'],'runtime_device':item['runtime_device'],
                                'peak_process_rss_mib':item['peak_process_rss_mib']})
    broad=[]
    for label,filename in [('PP-OCRv6 broader-font pilot','broad_v6_frozen_validation.json'),
                           ('Latin PP-OCRv5 broader-font pilot','broad_latin_v5_frozen_validation.json'),
                           ('Latin PP-OCRv5 96px short trial','latin_v5_height96_validation.json'),
                           ('PP-OCRv6 corrected curriculum + CTC-only','broad_v6_ctc_v4_validation.json'),
                           ('PP-OCRv6 aligned production-crop replay','broad_v6_aligned_v5_validation.json')]:
        item=read(RUN/filename)
        if item:
            broad.append({'name':label,'report':filename,'model':item['model'],
                          'score':item['scores']['clean/raw'],'stress_scores':item['scores'],
                          'runtime_device':item['runtime_device'],'peak_process_rss_mib':item['peak_process_rss_mib']})
    selected=max(broad or comparisons,key=lambda x:(x['score']['exact'],-x['score']['cer']))
    saved=RUN/'aligned_v5_pilot/inference/recognizer.onnx'
    if selected['report']=='broad_v6_aligned_v5_validation.json' and saved.exists():
        original=Path(selected['model'])
        if original.exists() and hashlib.sha256(original.read_bytes()).digest()==hashlib.sha256(saved.read_bytes()).digest():
            selected['original_trial_model']=selected['model']
            selected['model']=str(saved)
    original_detection=read(ROOT/'dataset/prepared/camera_pipeline_crops_baseline/detection_audit.json')
    crop_detection=read(ROOT/'dataset/prepared/camera_pipeline_crops_inferred/detection_audit.json')
    detector=read(RUN/'handwriting_refinement_pilot/pilot_report.json')
    orientation=read(RUN/'raw_detection_candidate.json')
    score=selected['score']; reasons=[]
    if score['exact']<gates['raw_crop_exact_match_minimum']:
        reasons.append(f'Best measured raw OCR exact accuracy is {score["exact"]:.1%}, below {gates["raw_crop_exact_match_minimum"]:.0%}.')
    if score['cer']>gates['raw_crop_cer_maximum']:
        reasons.append(f'Raw crop CER is {score["cer"]:.2%}, above {gates["raw_crop_cer_maximum"]:.0%}.')
    for condition,stress in selected.get('stress_scores',{}).items():
        if condition!='clean/raw' and stress['exact']<gates['raw_crop_exact_match_minimum']:
            reasons.append(f'{condition} augmented exact accuracy is only {stress["exact"]:.1%}.')
    if score['samples']<gates['unique_validation_crops_minimum']:
        reasons.append('The comparative crop sample is too small for long-training qualification.')
    if crop_detection['complete_glyph_crop_recall']<gates['complete_glyph_crop_recall_minimum']:
        reasons.append('Complete-text crop recall is below the qualification threshold.')
    if detector['after']['metrics/precision(B)']<gates['handwriting_precision_minimum']:
        reasons.append('Handwriting precision is below the qualification threshold.')
    if detector['after']['metrics/recall(B)']<gates['handwriting_recall_minimum']:
        reasons.append('Handwriting recall is below the qualification threshold.')
    pipeline_trials=[r for r in [read(RUN/name) for name in ['current_pipeline_val_ocr.json','aligned_v5_pipeline_val_ocr.json',
                                                          'current_pipeline_val_raw.json','aligned_v5_pipeline_val_raw.json']] if r]
    pipeline_ocr=max(pipeline_trials,key=lambda r:next(iter(r['scores'].values()))['exact']) if pipeline_trials else None
    if pipeline_ocr:
        full_rate=sum(p['exact'] for p in pipeline_ocr['predictions'])/crop_detection['counts']['val']['expected']
        if full_rate<gates['raw_crop_exact_match_minimum']:
            reasons.append(f'Best all-field pipeline exact accuracy is only {full_rate:.1%}.')
    else:
        reasons.append('All-field pipeline recognition has not been measured.')
    dataset=ROOT/'dataset/prepared'/({'broad_v6_ctc_v4_validation.json':'broad_form1_v4',
                                   'broad_v6_aligned_v5_validation.json':'broad_form1_v5'}.get(selected['report'],'broad_form1_v3'))
    qualification={'schema_version':1,'generated_at_epoch':time.time(),'status':'qualification_not_met',
        'long_training_started':False,'long_training_qualified':not reasons,'production_ready':False,
        'selected_for_further_experiments':selected,'ocr_comparison_same_crops':comparisons,
        'full_frozen_validation_comparison':broad,'current_focus':'Augmented-image qualification; phone testing deferred by user.',
        'ocr_dataset':str(dataset),
        'ocr_manifest_sha256':hashlib.sha256((dataset/'manifest.jsonl').read_bytes()).hexdigest(),
        'complete_crop_recall_before':original_detection['complete_glyph_crop_recall'],
        'complete_crop_recall_after':crop_detection['complete_glyph_crop_recall'],
        'comparison_note':'Old and new detectors evaluated on the same 80 held-out synthetic camera pages; all 368 expected fields remain in the denominator.',
        'raw_rotated_page_anchor_recall':orientation['anchor_recall'],'raw_rotated_pages':orientation['pages'],
        'detector_validation':detector['after'],'synthetic_crop_dataset':read(ROOT/'dataset/prepared/robust_form1_v2/report.json'),
        'synthetic_page_dataset':read(ROOT/'dataset/prepared/camera_form1_v2/report.json'),
        'android_unit_tests_and_instrumentation_compilation_passed':args.android_checks_passed,
        'physical_android_runtime_verified':False,'real_human_handwriting_camera_validation_available':False,
        'long_training_disqualifiers':reasons,
        'release_disqualifiers':['Augmented-image recognition remains too weak for release.'],
        'deferred_release_checks':['Held-out real human-handwritten camera validation.','Physical Android timing and peak-memory verification.'],
        'gates':gates,'sources':[
            {'title':'Official PaddleOCR recognition models','url':'https://www.paddleocr.ai/main/en/version3.x/module_usage/text_recognition.html'},
            {'title':'Official document orientation model','url':'https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/module_usage/doc_img_orientation_classification.en.md'},
            {'title':'Official Android ONNX deployment','url':'https://www.paddleocr.ai/latest/en/version3.x/inference_deployment/cross_platform/android_deployment.html'},
            {'title':'TrOCR handwriting checkpoint and single-line limitations','url':'https://huggingface.co/microsoft/trocr-base-handwritten'},
            {'title':'PARSeq reference implementation','url':'https://github.com/baudm/parseq'},
            {'title':'UVDoc document dewarping research','url':'https://github.com/tanguymagne/UVDoc'}]}
    RUN.mkdir(parents=True,exist_ok=True)
    (RUN/'qualification.json').write_text(json.dumps(qualification,indent=2,ensure_ascii=False)+'\n')
    table=''.join(f'<tr><td>{html.escape(x["name"])}</td><td>{x["score"]["samples"]}</td><td>{x["score"]["exact"]:.1%}</td><td>{x["score"]["cer"]:.2%}</td><td>{x["score"]["mean_seconds"]*1000:.1f} ms</td></tr>' for x in comparisons)
    stress_table=''.join(f'<tr><td>{html.escape(x["name"])}</td><td>{html.escape(condition)}</td><td>{score["samples"]}</td><td>{score["exact"]:.1%}</td><td>{score["cer"]:.2%}</td></tr>' for x in broad for condition,score in x['stress_scores'].items())
    deskew=read(RUN/'broad_v6_deskew_validation.json')
    if deskew:
        qualification['line_deskew_ablation']=deskew['scores']
        (RUN/'qualification.json').write_text(json.dumps(qualification,indent=2,ensure_ascii=False)+'\n')
        stress_table+=''.join(f'<tr><td>PP-OCRv6 broader-font pilot + line deskew</td><td>{html.escape(condition)}</td><td>{score["samples"]}</td><td>{score["exact"]:.1%}</td><td>{score["cer"]:.2%}</td></tr>' for condition,score in deskew['scores'].items())
    pipeline_note=''
    if pipeline_ocr:
        condition,result=next(iter(pipeline_ocr['scores'].items()))
        expected=crop_detection['counts']['val']['expected']
        correct=sum(p['exact'] for p in pipeline_ocr['predictions'])
        pipeline_result={'scope':'All expected handwriting text fields with improved crop geometry. Checkbox classification is separate.',
                         'model':pipeline_ocr['model'],
                         'preprocessing':condition,
                         'expected_fields':expected,'recognizer_inputs':result['samples'],'exact_fields':correct,
                         'exact_field_rate_with_missing_inputs_counted_wrong':correct/expected,'cer_on_consumed_inputs':result['cer']}
        qualification['improved_pipeline_validation']=pipeline_result
        qualification['pipeline_ocr_trial_comparison']=[{'model':r['model'],'scores':r['scores']} for r in pipeline_trials]
        (RUN/'qualification.json').write_text(json.dumps(qualification,indent=2,ensure_ascii=False)+'\n')
        pipeline_note=f'<h2>Improved pipeline: all expected handwriting fields</h2><p>{correct}/{expected} exact readings ({correct/expected:.1%}), using {html.escape(condition)}. All {expected} expected validation fields remain in the denominator. Checkbox classification is separate.</p>'
    failures=''.join(f'<li>{html.escape(x)}</li>' for x in reasons+qualification['release_disqualifiers'])
    sources=''.join(f'<li><a href="{x["url"]}">{html.escape(x["title"])}</a></li>' for x in qualification['sources'])
    page=f'''<!doctype html><html><head><meta charset="utf-8"><title>Sanad OCR recovery</title><style>
body{{font:17px system-ui;max-width:1100px;margin:40px auto;background:#0d1d2b;color:#eef5f8;line-height:1.5;padding:20px}}h1,h2{{color:#31d0b5}}table{{border-collapse:collapse;width:100%}}td,th{{padding:12px;border-bottom:1px solid #385367;text-align:left}}a{{color:#7cdfd3}}.warning{{background:#4b3025;padding:18px}}.metric{{background:#18354c;padding:20px;margin:15px 0}}</style></head><body>
<h1>Sanad camera / OCR recovery</h1><p class="warning">Not production-qualified. Long training has not started. These are synthetic handwriting and simulated camera results.</p>
<div class="metric">Raw rotated-page label recall: 37.5% → {orientation['anchor_recall']:.1%} across {orientation['pages']} pages.<br>Complete-glyph OCR crop coverage: {original_detection['complete_glyph_crop_recall']:.1%} → {crop_detection['complete_glyph_crop_recall']:.1%} across all 368 expected fields.</div>
<h2>Current augmented-image benchmark</h2><p>Phone testing is deferred. All candidates use the same 160 frozen validation crops. Clean means the saved simulated-camera pipeline crop; camera and hard add further crop distortion. No real-camera quality claim follows from these results.</p><table><tr><th>Recognizer</th><th>Condition</th><th>Crops</th><th>Exact text</th><th>CER</th></tr>{stress_table}</table>
<p><a href="aligned_v5_input_crops/index.html">Latest fixed-crop candidate: actual OCR inputs and incorrect readings</a> · <a href="improved_pipeline_input_crops/index.html">Best all-field trial: actual OCR inputs and incorrect readings</a></p>
{pipeline_note}
<h2>OCR comparison on the same saved pipeline crops</h2><p>Raw exact text, case, spacing and accents. No vocabulary substitutions. Recognition-only sample: detection misses are evaluated separately above. CPU numbers are desktop measurements, not phone timings.</p>
<table><tr><th>Recognizer</th><th>Crops</th><th>Exact text</th><th>CER</th><th>Mean CPU time</th></tr>{table}</table>
<h2>What changed</h2><p>Four-direction orientation before template registration; page-border fallback; inferred text-field locations when zoom cuts off printed labels, while requiring detected handwriting; regenerated tight glyph boxes; novel Form 1 text and held-out fonts; explicit model-session and OpenCV-buffer release; removal of synthetic-answer replacement rules.</p>
<h2>Why long training / release are gated</h2><ul>{failures}</ul>
<p><a href="../../../dataset/prepared/camera_pipeline_crops_inferred/index.html">Inspect only the actual OCR input crops</a> · <a href="qualification.json">Machine-readable qualification report</a></p>
<h2>Research sources</h2><ul>{sources}</ul></body></html>'''
    (RUN/'index.html').write_text(page)
    print(json.dumps({'selected':selected['name'],'long_training_qualified':qualification['long_training_qualified'],'production_ready':False,'reasons':reasons,'report':str(RUN/'index.html')},indent=2))


if __name__=='__main__': main()
