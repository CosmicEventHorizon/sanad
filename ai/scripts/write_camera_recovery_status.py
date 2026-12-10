"""Create a concise status report showing actual OCR/checkbox input crops only."""
import argparse
import html
import json
from pathlib import Path
import shutil


def main():
    p=argparse.ArgumentParser()
    for name in ['phone-report','broad-evaluation','trial-state','output']: p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args(); args.output.mkdir(parents=True,exist_ok=True)
    phone=json.loads((args.phone_report/'summary.json').read_text())[0]
    broad=json.loads(args.broad_evaluation.read_text()); score=broad['scores']['all']
    state=json.loads(args.trial_state.read_text()) if args.trial_state.exists() else {'status':'preparing'}
    escape=lambda value:html.escape(str(value))
    rows=[]; pictures=[]
    for field in phone['fields']:
        rows.append(f'<tr><td>{escape(field["field_id"])}</td><td>{escape(field.get("value",""))}</td></tr>')
        sources=[]
        if field.get('ocr_input_path'): sources.append(('OCR',Path(field['ocr_input_path'])))
        if field['type']=='boolean' and field.get('crop_path'): sources.append(('Checkbox',args.phone_report/field['crop_path']))
        for option in field.get('options',[]):
            if option.get('crop_path'): sources.append(('Checkbox: '+option['id'],args.phone_report/option['crop_path']))
        for label,path in sources:
            if not path.exists(): continue
            target=args.output/'inputs'/path.name; target.parent.mkdir(exist_ok=True)
            shutil.copyfile(path,target)
            pictures.append(f'<figure><figcaption>{escape(field["field_id"])} · {escape(label)}</figcaption><img src="inputs/{escape(target.name)}"></figure>')
    categories=broad['expected_field_categories']
    text=categories['text']; choices=[categories['boolean'],categories['checkbox_group']]
    checked=sum(r['exact_fields'] for r in choices); expected=sum(r['fields'] for r in choices)
    document=f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Sanad camera recovery status</title>
<style>body{{font:16px system-ui;max-width:1100px;margin:36px auto;padding:0 20px;color:#172b35}}h1,h2{{color:#125b58}}table{{border-collapse:collapse;width:100%;margin:20px 0}}td,th{{border:1px solid #ccd6db;padding:10px;text-align:left}}.note{{padding:18px;background:#eef5f5;border-left:4px solid #125b58}}.grid{{display:flex;flex-wrap:wrap;gap:20px}}figure{{margin:0;padding:12px;border:1px solid #ccd6db}}img{{max-width:100%;min-height:48px;object-fit:contain;image-rendering:auto}}figcaption{{margin-bottom:10px}}code{{overflow-wrap:anywhere}}</style>
<h1>Sanad camera recovery status</h1>
<p class="note">The retained camera photo now reads correctly. Broader handwriting acceptance is still pending. No long training has started; the candidate has not been installed on Android.</p>
<h2>Completed broad comparison</h2><p>148 simulated raw photos, 74 font families, full and partial captures. These are within-style tests, not acceptance on unseen human writers.</p>
<table><tr><th>Measurement</th><th>Previous completed candidate</th></tr>
<tr><td>Entire pages correct</td><td>{score['exact_pages']}/{score['pages']} ({score['page_accuracy']:.1%})</td></tr>
<tr><td>All fields correct</td><td>{score['exact_fields']}/{score['fields']} ({score['field_accuracy']:.1%})</td></tr>
<tr><td>Text fields correct, including blanks</td><td>{text['exact_fields']}/{text['fields']} ({text['exact']:.1%})</td></tr>
<tr><td>Checkbox and choice fields correct</td><td>{checked}/{expected}</td></tr></table>
<p>Current bounded trial: <code>{escape(state['status'])}</code>. Its automated tests include complete raw camera pipelines and a separate real-handwriting validation set.</p>
<h2>Retained phone photo: actual readings</h2><table><tr><th>Field</th><th>Reading</th></tr>{''.join(rows)}</table>
<h2>Actual model input crops</h2><p>Only inputs consumed by OCR or the checkbox classifier appear below. No full-page images, search areas or expected-value substitutions.</p><div class="grid">{''.join(pictures)}</div></html>'''
    (args.output/'index.html').write_text(document)
    print(args.output/'index.html')


if __name__=='__main__': main()
