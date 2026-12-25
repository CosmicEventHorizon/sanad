"""Schema parsing only: no expected-answer substitutions or digit repair."""
import datetime
import re
import unicodedata
from dayone_unit_grammar import parse_numeric

PAIR=re.compile(r'^(\d{1,3}(?:[.,]\d+)?)\s*/\s*(\d{1,3}(?:[.,]\d+)?)\s*(mm\s*hg|cm\s*hg|kpa)?$',re.I)

def normalize(raw):
    text=unicodedata.normalize('NFKC',str(raw))
    text=''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    return ' '.join(text.replace('٫','.').replace('٬','').replace('\u200e','').replace('\u200f','').split())

def parse_field(raw,anchor):
    text=normalize(raw);rule=anchor.get('schema_rule',{});kind=rule.get('type','string');key=anchor.get('source_key',anchor['field_id'])
    if not text:return '',[]
    if kind in ['integer','double']:
        pair=PAIR.fullmatch(text)
        if pair and key.endswith(('systolic_bp_mmhg','diastolic_bp_mmhg')):
            text=pair[1 if key.endswith('systolic_bp_mmhg') else 2]+(' '+pair[3] if pair[3] else '')
        result=parse_numeric(text,rule,key)
        if any(issue.startswith(('UNKNOWN_OR_WRONG_UNIT','INVALID_NUMERIC_SYNTAX')) for issue in result['issues']):return text,result['issues']
        return (str(result['value']) if result['value'] is not None else text),result['issues']
    if kind=='boolean':
        word=re.sub(r'^[123]\s*[:.)-]\s*','',text).casefold()
        if word in ['yes','oui','true','1','نعم','checked','x']:return 'true',[]
        if word in ['no','non','false','0','لا','unchecked']:return 'false',[]
        return text,['UNRECOGNIZED_BOOLEAN']
    if kind=='date':
        date_text=re.sub(r'(?<=\d)\s+(?=\d)','',text)
        for pattern in ['%Y-%m-%d','%d/%m/%Y','%d-%m-%Y','%d.%m.%Y']:
            try:
                value=datetime.datetime.strptime(date_text,pattern).date()
                if 1900<=value.year<=2100:return value.isoformat(),[]
            except ValueError:pass
        partial=re.fullmatch(r'(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(\d{2}))?',date_text)
        if partial:
            try:
                day,month=map(int,partial.groups()[:2]);datetime.date(2000+(int(partial[3]) if partial[3] else 0),month,day)
                return text,['AMBIGUOUS_CENTURY_REQUIRES_REVIEW' if partial[3] else 'INCOMPLETE_DATE_REQUIRES_REVIEW']
            except ValueError:pass
        return text,['INVALID_OR_AMBIGUOUS_DATE']
    return text,[]

def apply_parsing(report,anchors):
    by_id={a['field_id']:a for a in anchors};fields={f['field_id']:f for f in report['fields']}
    # An explicitly read A/B pair supplies two components, even if one detector
    # box covered both adjacent cells. Do not manufacture an unobserved value.
    for key,field in list(fields.items()):
        if not key.endswith(('systolic_bp_mmhg','diastolic_bp_mmhg')):continue
        raw=field.get('raw_text',field.get('value',''));match=PAIR.fullmatch(normalize(raw))
        if match is None:continue
        prefix=key.rsplit('.',1)[0]+'.' if '.' in key else ''
        keys=[prefix+'systolic_bp_mmhg',prefix+'diastolic_bp_mmhg']
        if not all(k in fields for k in keys):continue
        suffix=' '+match[3] if match[3] else ''
        values=[parse_field(match[i+1]+suffix,by_id[k]) for i,k in enumerate(keys)]
        if any(issues for _,issues in values):continue
        # Preserve any independently read conflicting component for review.
        conflict=False
        for component,(value,_) in zip(keys,values):
            observed=fields[component].get('value','')
            if component!=key and observed:
                independent,issues=parse_field(observed,by_id[component])
                if issues or independent!=value:conflict=True
        if conflict:continue
        for component,(value,_) in zip(keys,values):
            fields[component].update(value=value,raw_text=raw,source='explicit_blood_pressure_pair',source_field=key,ocr_route=field.get('ocr_route'),confidence=field.get('confidence',0),failure=None)
    for key,field in fields.items():
        anchor=by_id[key]
        if anchor['field_type'] not in ['text','numeric','number'] or field.get('source')=='explicit_blood_pressure_pair':continue
        raw=field.get('raw_text',field.get('value',''));value,issues=parse_field(raw,anchor)
        field.update(raw_text=raw,value=value,parse_issues=issues)
        if issues:field['confidence']=min(.3,field.get('confidence',0))
    return report
