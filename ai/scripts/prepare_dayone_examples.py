#!/usr/bin/env python3
"""Package explicitly selected development examples without hiding baseline errors."""
import html
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[2]
RUNS=ROOT/'ai/runs'
sources=['dayone_port_final','dayone_demo_selection','dayone_demo_candidates','dayone_form2_demo']
candidates=[]
for name in sources:
    path=RUNS/name/'evaluation.json'
    if path.exists():
        for row in json.loads(path.read_text())['results']:candidates.append((RUNS/name,row))
selected={}
for source,row in candidates:
    score=(row['correct']/row['fields'],row['nonblank_text_correct']/max(1,row['nonblank_text']),row['nonblank_text'])
    if row['form_id'] not in selected or score>selected[row['form_id']][0]:selected[row['form_id']]=(score,source,row)
target=RUNS/'dayone_examples';target.mkdir(exist_ok=True)
fixtures=ROOT/'app/src/androidTest/assets/dayone';fixtures.mkdir(parents=True,exist_ok=True)
cards=[];manifest=[]
for form_id,(_,source,row) in selected.items():
    image=Path(row['image']);folder=target/form_id;folder.mkdir(exist_ok=True)
    extension=image.suffix
    shutil.copyfile(image,folder/('example'+extension))
    original=source/form_id/image.stem
    destination=folder/image.stem
    if destination.exists():shutil.rmtree(destination)
    shutil.copytree(original,destination)
    from diagnose_android_pipeline import write_html
    report=json.loads((destination/'pipeline.json').read_text())
    write_html(folder,[report])
    (folder/'evaluation.json').write_text(json.dumps(row,indent=2,ensure_ascii=False))
    fixture=f'{form_id}{extension}';shutil.copyfile(image,fixtures/fixture)
    manifest.append(dict(form_id=form_id,image=fixture,reference_pdf_page=row['pdf_page'],field_count=len(report['fields']),expected={d['field_id']:d['expected'] for d in row['details']},nonblank_text=[d['field_id'] for d in row['details'] if d['kind']=='text' and d['nonblank']],development_score=dict(correct=row['correct'],fields=row['fields'],nonblank_text_correct=row['nonblank_text_correct'],nonblank_text=row['nonblank_text'])))
    errors=[d for d in row['details'] if not d['normalized_correct']]
    cards.append(f'<section><h2>{html.escape(form_id.replace("_"," ").title())}</h2><p>PDF page {row["pdf_page"]}: {row["correct"]}/{row["fields"]} fields correct; nonblank text {row["nonblank_text_correct"]}/{row["nonblank_text"]}. Desktop pipeline {row.get("seconds")} seconds.</p><p><a href="{form_id}/example{extension}">Example form</a> · <a href="{form_id}/index.html">Actual OCR/checkbox inputs and outputs</a></p><ul>'+''.join(f'<li>{html.escape(d["field_id"])}: expected {html.escape(str(d["expected"]))}; read {html.escape(str(d["predicted"]))}</li>' for d in errors)+'</ul></section>')
(fixtures/'examples.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
(target/'examples.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
body='<!doctype html><meta charset="utf-8"><title>Sanad all-form examples</title><style>body{font:16px system-ui;max-width:1100px;margin:32px auto}section{border-top:1px solid #ddd;padding:18px 0}</style><h1>Selected eight-form development examples</h1><p>These are selected demonstrations. They are not an unbiased estimate of recognition accuracy. Scores include blanks, explicit unit/date parsing, and case/accent/spacing normalization. Every remaining discrepancy is listed. Gallery images contain only actual OCR or checkbox input crops.</p><p><a href="../dayone_port_final/index.html">First-example baseline on all eight forms</a> · <a href="../dayone_camera_validation/index.html">Rotated / perspective / shadow / clipped-border tests</a> · <a href="../dayone_arabic_validation/index.html">Arabic test and failures</a></p>'+''.join(cards)
(target/'index.html').write_text(body)
print(json.dumps([dict(form=f['form_id'],**f['development_score']) for f in manifest],indent=2))
