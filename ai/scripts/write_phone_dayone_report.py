#!/usr/bin/env python3
"""Summarize measured phone inference and UI/persistence checks honestly."""
import html
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'ai/runs/phone_dayone_install'

def main():
    device=json.loads((OUT/'device_validation.json').read_text())
    runtime=json.loads((OUT/'run_summary.json').read_text())
    fixtures=json.loads((ROOT/'app/src/androidTest/assets/dayone/examples.json').read_text())
    by_form={f['form_id']:f for f in fixtures}
    rows=[]
    for page in device['pages']:
        form=page['form_id'];nonblank=set(by_form[form]['nonblank_text'])
        comparisons=page['fields']
        failures=[f for f in comparisons if not f['normalized_equal']]
        rows.append(dict(form_id=form,seconds=page['elapsed_ms']/1000,scored_fields=len(comparisons),correct=sum(f['normalized_equal'] for f in comparisons),nonblank_text_fields=len(nonblank),nonblank_text_correct=sum(f['normalized_equal'] for f in comparisons if f['field'] in nonblank),failures=failures))
    ui_path=OUT/'ui_validation.json'
    ui=json.loads(ui_path.read_text()) if ui_path.exists() else None
    summary=dict(device='DOOGEE S200 Plus',android_version=15,device_physical_ram_gib=15.14,examples_are_selected_development_cases=True,examples_phone_folder='Pictures/Sanad-Examples',inference=runtime,forms=rows,all_fields_correct=sum(r['correct'] for r in rows),all_fields_scored=sum(r['scored_fields'] for r in rows),nonblank_text_correct=sum(r['nonblank_text_correct'] for r in rows),nonblank_text_fields=sum(r['nonblank_text_fields'] for r in rows),ui_and_persistence=ui,arabic_quality='Previously tested Arabic handwriting remains unreliable; these eight demonstration pages use Latin handwriting.',memory_limit_note='Observed process memory on this 16 GB phone is not a hardware test on a physical 4 GB phone.',timing_note='Cold reader/model loads and page processing included; large forms exceed the 30-second target.',records_note='Old application data retained during replacement; backups stored privately on Arch. UI save checks use isolated in-memory SQLite.')
    (OUT/'results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False))
    for name,key in [('ui_picker_flow.json','image_picker_flow'),('installed_apk_verification.json','installed_apk'),('backups/final_record_verification.json','existing_records')]:
        path=OUT/name
        if path.exists():summary[key]=json.loads(path.read_text())
    (OUT/'results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False))
    cards=[]
    for row in rows:
        errors=''.join(f'<li>{html.escape(f["field"])}: expected {html.escape(str(f["expected"]))}; read {html.escape(f["actual"])}</li>' for f in row['failures'])
        cards.append(f'<tr><td>{html.escape(row["form_id"].replace("_"," "))}</td><td>{row["seconds"]:.1f} s</td><td>{row["correct"]}/{row["scored_fields"]}</td><td>{row["nonblank_text_correct"]}/{row["nonblank_text_fields"]}</td></tr>')
        if errors:cards.append(f'<tr><td colspan="4"><ul>{errors}</ul></td></tr>')
    ui_text='Not yet completed.' if ui is None else f'{len(ui.get("forms",[]))}/8 forms checked; complete={ui.get("complete",False)}; isolated database={ui.get("isolated_in_memory_database",False)}.'
    document='<!doctype html><meta charset="utf-8"><title>Sanad phone validation</title><style>body{font:16px system-ui;max-width:1100px;margin:32px auto}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:10px;text-align:left}</style><h1>Actual Android phone validation</h1>'
    document+=f'<p>DOOGEE S200 Plus, Android 15, approximately 16 GB physical RAM. Actual production classifier and form-processing services; eight selected development examples. Functional instrumentation passed: {runtime["instrumentation_passed"]}.</p><p>Peak sampled process PSS: {runtime["peak_sampled_pss_kib"]/1024:.0f} MiB. Peak process RSS high-water mark: {runtime["peak_process_rss_kib"]/1024:.0f} MiB. These are observations on this phone, not a physical 4 GB hardware qualification.</p><table><tr><th>Form</th><th>Time</th><th>Correct scored fields</th><th>Correct nonblank text</th></tr>'+''.join(cards)+'</table>'
    document+=f'<p>Review/edit/save test: {ui_text}</p><p>Scores allow case/accent/spacing normalization and the pipeline’s explicit date/unit parsing. All discrepancies are listed; blank fields are counted separately from nonblank text. Functional completion does not mean perfect OCR. Arabic quality remains below the production gate, and larger forms exceed the 30-second target.</p><p>Eight source images are available in Pictures/Sanad-Examples on the phone and are indexed in the Android image picker. The offline model pack is installed. The visit-date UI fix makes common required metadata editable for every form and uses consultation/delivery dates when present.</p><p><a href="results.json">Full JSON results</a> · <a href="device_validation.json">Raw device field comparisons</a> · <a href="memory_samples.json">Memory samples</a></p>'
    (OUT/'index.html').write_text(document)
    print(json.dumps({k:v for k,v in summary.items() if k not in ['forms','ui_and_persistence']},indent=2))

if __name__=='__main__':main()
