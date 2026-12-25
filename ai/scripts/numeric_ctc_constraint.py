"""Schema-alphabet CTC alternatives; never edits a decoded digit or invents a year."""
import numpy as np
from dayone_field_parsing import parse_field
from ctc_prefix_decode import prefix_beam_decode

REVIEW_ONLY=('INFERRED_UNIT_REQUIRES_REVIEW','OUTSIDE_OCR_SANITY_RANGE','OUTSIDE_TRANSCRIPTION_REVIEW_RANGE','INCOMPLETE_DATE_REQUIRES_REVIEW','AMBIGUOUS_CENTURY_REQUIRES_REVIEW')

def alternative(probabilities,dictionary,raw,anchor,transform=lambda text:text,protect_digits=True):
    rule=anchor.get('schema_rule',{});kind=rule.get('type')
    confusable=1<=len(raw.strip())<=2 and all(c in 'OoIlSZ' for c in raw.strip())
    if kind not in ('integer','double','date') or not (any(c.isdecimal() for c in raw) or confusable):return None
    invalid=lambda text:any(not i.startswith(REVIEW_ONLY) for i in parse_field(text,anchor)[1])
    if not invalid(raw):return None
    allowed=set('0123456789٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹ .,/-+:')
    if kind!='date':
        for unit in rule.get('unit_aliases',{}):allowed.update(unit.lower());allowed.update(unit.upper())
    masked=probabilities.copy();choices=[i for i,s in enumerate(dictionary) if i!=0 and not(s and all(c in allowed for c in s))];masked[:,choices]=0
    original=probabilities.argmax(1)
    for t,token in enumerate(original if protect_digits else []):
        if probabilities[t,token]>=.95 and dictionary[token] and all(c.isdecimal() for c in dictionary[token]):
            masked[t,:]=0;masked[t,token]=probabilities[t,token]
    accepts=lambda prefix:not invalid(transform(''.join(dictionary[t] for t in prefix).strip()))
    greedy_score=float(np.log(np.maximum(masked.max(1),1e-30)).sum())
    ids,score=prefix_beam_decode(masked,8,8,accept_prefix=accepts,minimum_ctc_log_probability=greedy_score-4.6)
    text=transform(''.join(dictionary[t] for t in ids).strip())
    if text==raw or not text or invalid(text):return None
    support=float(np.exp((score-greedy_score)/max(1,len(text))))
    return dict(text=text,confidence=min(.65,support),unconstrained_text=raw,decoding='schema_alphabet_review_required')
