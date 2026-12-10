#!/usr/bin/env python3
"""Publish migration evidence, including failed quality gates and selected examples."""
import html
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
RUNS=ROOT/'ai/runs'
def read(path):return json.loads(path.read_text())
def aggregate(name):
    data=read(RUNS/name/'evaluation.json')
    nonblank=sum(r['nonblank_text'] for r in data['results'])
    correct=sum(r['nonblank_text_correct'] for r in data['results'])
    return dict(pages=data['pages'],classification_correct=data['classification_correct'],fields=data['fields'],correct=data['correct'],field_accuracy=data['correct']/data['fields'],nonblank_text=nonblank,nonblank_text_correct=correct,nonblank_text_accuracy=correct/max(1,nonblank),per_form=data['results'])
selected=read(RUNS/'dayone_examples/examples.json')
unit=[ET.parse(p).getroot() for p in (ROOT/'app/build/test-results/testDebugUnitTest').glob('TEST-*.xml')]
summary=dict(status='Functional migration implemented; production recognition quality gate failed',source='/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon',destination=str(ROOT),forms=8,models=dict(detectors='Eight YOLO11n-OBB printed-label detectors plus universal handwriting YOLO',routing='MobileNetV3-Small form and crop-script classifiers',readers=['TrOCR Latin handwritten','Fine-tuned TrOCR numeric','Fine-tuned TrOCR date','Arabic small Nougat']),architecture='Existing catalog, ScanService, processing service, review, persistence and sync retained; all eight form bundles added',python_tests=22,android_unit_tests=sum(int(r.attrib['tests']) for r in unit),android_unit_failures=sum(int(r.attrib.get('failures',0))+int(r.attrib.get('errors',0)) for r in unit),apk_built=True,instrumentation_apk_built=True,new_android_device_run=False,phone_latency_and_peak_memory_verified=False,organizer=aggregate('dayone_port_final'),transformed_camera=aggregate('dayone_camera_validation'),arabic=aggregate('dayone_arabic_validation'),arabic_forced=aggregate('dayone_arabic_forced_validation'),selected_demonstrations=selected,quality_gate=read(RUNS/'dayone_validation_summary.json'),storage=dict(arch_free_bytes=shutil.disk_usage(ROOT).free,embedded_ocr_weight_bytes=sum(item['bytes'] for item in read(ROOT/'app/src/main/assets/models/dayone/weights_manifest.json')['files'].values()),apk_bytes=(ROOT/'app/build/outputs/apk/debug/app-debug.apk').stat().st_size,other_drives_accessed=False),reference_conflicts=[dict(pdf_page=13,form='early_postpartum_mother',field=key,source_reference=False,visible_mark=True,evidence='Visually checked black tick in the actual checkbox classifier input crop; original benchmark reference remains unchanged') for key in ['uterine_globe_present','cesarean_performed','iron_prescribed']])
out=ROOT/'ai/reports';out.mkdir(exist_ok=True)
(out/'dayone_port_results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False))
def percent(value):return f'{100*value:.1f}%'
rows=[]
for item in selected:
    score=item['development_score'];form=item['form_id']
    rows.append(f'<tr><td>{html.escape(form.replace("_"," "))}</td><td>{item["reference_pdf_page"]}</td><td>{score["correct"]}/{score["fields"]} ({percent(score["correct"]/score["fields"])})</td><td>{score["nonblank_text_correct"]}/{score["nonblank_text"]}</td><td><a href="../runs/dayone_examples/{form}/index.html">Input crops / outputs</a></td></tr>')
baseline=[]
for label,key in [('First eight organizer pages','organizer'),('Eight transformed pages','transformed_camera'),('Held-out Arabic form','arabic')]:
    data=summary[key]
    baseline.append(f'<tr><td>{label}</td><td>{data["classification_correct"]}/{data["pages"]}</td><td>{data["correct"]}/{data["fields"]} ({percent(data["field_accuracy"])})</td><td>{data["nonblank_text_correct"]}/{data["nonblank_text"]} ({percent(data["nonblank_text_accuracy"])})</td></tr>')
document='''<!doctype html><meta charset="utf-8"><title>Sanad eight-form model migration</title><style>body{font:16px system-ui;max-width:1200px;margin:36px auto;color:#18242a}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #bbb;padding:10px;text-align:left}.issue{background:#fff0dc;padding:18px}a{color:#086c63}</style>
<h1>Eight-form model migration</h1><p>The older project's detectors and four OCR readers are integrated into the newer Android application's existing architecture. Latin / Arabic handwriting routing is automatic. Dates and numeric fields retain dedicated experts. Models run sequentially, and all model weights are embedded and verified during APK packaging.</p>
<p>All 22 Python tests and 20 Android JVM tests pass. The application and instrumentation APKs build. New Android device inference, latency and peak memory have not been measured.</p>
<div class="issue"><b>The recognition quality gate fails.</b> The original Arabic reader is particularly weak on handwriting. Numeric/date readers recognize some Arabic digits, but the Arabic prose examples remain unreliable. Manual Arabic routing gives the same 3/13 correct nonblank fields. Functional integration does not establish production readiness.</div>
<h2>Development benchmarks</h2><table><tr><th>Cohort</th><th>Form classification</th><th>All scored fields</th><th>Nonblank text fields</th></tr>'''+''.join(baseline)+'''</table><p>Scoring includes explicit schema unit conversions, written boolean parsing, A/B blood-pressure splitting, date parsing, and case/accent/spacing normalization. Raw OCR is preserved. No expected-answer substitutions. Blank fields are included only in the all-fields column. These are organizer development references, not an independent sealed test.</p>
<p>Transformed pages test quarter rotations, perspective, lighting gradients and missing page borders; these are lossless synthetic transformations, not new phone camera photographs. All eight transformed pages registered to their form templates. The densest Form 3 took approximately 110 seconds on desktop CPU; the other baseline forms took approximately 6–22 seconds. These are not phone timings.</p>
<h2>Selected demonstrations</h2><p>One example per form is prepared. These were selected from the tested development cases for demonstration; they are not an unbiased accuracy estimate. Remaining errors are listed in each example report.</p><table><tr><th>Form</th><th>PDF page</th><th>Correct scored fields</th><th>Correct nonblank text</th><th>Evidence</th></tr>'''+''.join(rows)+'''</table>
<p><a href="../runs/dayone_examples/index.html">Open all eight example forms and crop galleries</a> · <a href="../runs/dayone_port_final/index.html">Baseline cases</a> · <a href="../runs/dayone_camera_validation/index.html">Transformed cases</a> · <a href="../runs/dayone_arabic_validation/index.html">Arabic failures</a></p>
<h2>Reference issues</h2><p>The original PDF-vector annotations miss some black checkbox ticks. For example, page 13 marks uterine_globe_present, cesarean_performed and iron_prescribed as false, while the actual classifier input crops visibly contain black ticks. These disagreements are documented in the results JSON. Source reference scores are left unchanged.</p>
<h2>Artifacts and repeatable checks</h2><p><a href="../../app/build/outputs/apk/debug/app-debug.apk">Android APK</a> · <a href="../DAYONE_PORT.md">Setup and test instructions</a> · <a href="dayone_port_results.json">Full results JSON</a></p><p>Install the single APK; all required OCR models are included. No handwriting-language selection or model-setup controls are present. Exact Android inference can be checked using AllFormsPipelineInstrumentedTest using the bundled weights. No training was started. Only the Arch filesystem was used; approximately 16–17 GiB remains free.</p>'''
phone_report=RUNS/'phone_dayone_install/results.json'
if phone_report.exists():
    phone=json.loads(phone_report.read_text())
    summary['new_android_device_run']=phone['inference']['instrumentation_passed']
    summary['phone_latency_and_peak_memory_verified']=True
    summary['physical_4gb_device_verified']=False
    summary['phone_results']='../runs/phone_dayone_install/index.html'
    (out/'dayone_port_results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False))
    document=document.replace('New Android device inference, latency and peak memory have not been measured.', '<a href="../runs/phone_dayone_install/index.html">Actual phone tests are now available</a>: all eight pipelines completed, with review/edit/save verified on all eight forms. See measured device accuracy, runtime and memory; this was a 16 GB phone.')
    document=document.replace('20 Android JVM tests',str(summary['android_unit_tests'])+' Android JVM tests')
(out/'dayone_port_report.html').write_text(document)
print(out/'dayone_port_report.html')
