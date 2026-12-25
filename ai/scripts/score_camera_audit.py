#!/usr/bin/env python3
"""Field-by-field evaluation against separately transcribed camera fixtures.

This module is never imported by production inference or training code.
Uncertain human transcription and absent printed controls are reported separately.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import unicodedata


def normalized(value):
    text=unicodedata.normalize('NFKD',str(value)).casefold()
    return ''.join(c for c in text if c.isalnum() and not unicodedata.combining(c))


def same(expected,actual):
    if expected=='✓' and str(actual).strip() in {'✓','√','✔','V','v','☑'}:return True
    if str(expected).casefold()=='x' and str(actual).strip() in {'X','x','×','✕'}:return True
    if str(expected) in {'+','-'}:return str(expected)==str(actual).strip()
    return normalized(expected)==normalized(actual)


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--truth',type=Path,required=True);a=p.parse_args()
    truth=json.loads(a.truth.read_text());reports={};details=[]
    for form,annotation in truth.items():
        path=a.run/form/'complete.json'
        if not path.exists():continue
        actual_report=json.loads(path.read_text());actual={f['field_id']:f for f in actual_report['fields']}
        groups=defaultdict(list)
        for key,expected in annotation['fields'].items():
            if expected is None or key in annotation.get('uncertain',{}):continue
            field=actual.get(key,{});value=field.get('value','')
            kind='checkbox' if str(expected) in {'true','false'} else 'nonblank_text' if str(expected) and field.get('type') not in {'printed','single_choice','multiple_choice'} else 'choice_or_printed' if str(expected) else 'blank_text'
            exact=same(expected,value)
            failure=None
            if not exact:
                if not field:failure='capture_not_implemented'
                elif not value:failure='missing_handwriting_or_ocr' if expected else None
                elif kind=='checkbox' or field.get('type') in {'single_choice','multiple_choice'}:failure='checkbox_location_or_classification'
                elif not expected:failure='false_handwriting_or_ocr_hallucination'
                else:failure='inspect_crop_then_recognition'
            row=dict(form=form,field=key,expected=expected,actual=value,correct=exact,kind=kind,failure=failure,
                     crop=field.get('crop_path'),confidence=field.get('confidence'),raw=field.get('raw_text'))
            details.append(row);groups[kind].append(row)
        def metric(rows):return dict(fields=len(rows),correct=sum(r['correct'] for r in rows),accuracy=sum(r['correct'] for r in rows)/max(1,len(rows)))
        reports[form]=dict(desktop_seconds=actual_report['seconds'],mode=actual_report['standardization_mode'],matched_text=actual_report['matched_text_field_count'],groups={k:metric(v) for k,v in groups.items()},failures=[r for rows in groups.values() for r in rows if not r['correct']],transcription_uncertain=annotation.get('uncertain',{}))
    output=dict(scope='Eight manually transcribed evaluation photos; no training use; desktop timings include report I/O and are not phone latency',forms=reports,fields=details)
    (a.run/'field_accuracy.json').write_text(json.dumps(output,indent=2,ensure_ascii=False))
    print(json.dumps({f:{k:v for k,v in r.items() if k not in ['failures','transcription_uncertain']} for f,r in reports.items()},indent=2))


if __name__=='__main__':main()
