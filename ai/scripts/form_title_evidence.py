"""Production-parity heading OCR evidence, independent of evaluation annotations."""
import math
from itertools import combinations
import re
import unicodedata

import cv2
import numpy as np


def normalize(text):
    text = unicodedata.normalize('NFKD', text).lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


def similarity(a, b):
    if a == b:
        return 1.
    if min(len(a), len(b)) < 4:
        return 0.
    previous = list(range(len(b)+1))
    for i, first in enumerate(a, 1):
        row = [i]
        for j, second in enumerate(b, 1):
            row.append(min(row[-1]+1, previous[j]+1, previous[j-1]+(first != second)))
        previous = row
    return 1-previous[-1]/max(len(a), len(b))


def match_title(text, config):
    tokens = normalize(text).split()
    def score(token):
        return max((similarity(token, found) for found in tokens), default=0.)
    matches = []
    for family in config['families']:
        if any(score(word)>=config['minimum_token_similarity'] for word in family.get('excluded_tokens',[])):
            continue
        scores = []
        for keywords in family['keyword_groups']:
            values = [score(word) for word in keywords]
            if min(values, default=0.) >= config['minimum_token_similarity']:
                scores.append(sum(values)/len(values))
        quality = max(scores, default=0.)
        if quality < config['minimum_identity_similarity']:
            continue
        dimensions = {}
        contradictory = False
        for name in ('phases', 'roles'):
            observed = {key: max(map(score, words), default=0.) for key, words in family.get(name, {}).items()}
            observed = {key: value for key, value in observed.items() if value >= config['minimum_token_similarity']}
            if len(observed) > 1:
                contradictory = True
            if len(observed) == 1:
                key, value = next(iter(observed.items()))
                dimensions[name[:-1]] = key
                quality *= value
        support = [f['id'] for f in family['forms'] if all(f.get(k) == v for k, v in dimensions.items())]
        matches.append(dict(family=family['id'], supported_forms=support,
                            quality=quality, contradictory=contradictory, observed=dimensions))
    if len(matches) != 1:
        return None
    return matches[0]


def fuse(classifier, witnesses, config):
    assert classifier and all(math.isfinite(v) and v >= 0 for v in classifier.values())
    original = max(classifier, key=classifier.get)
    accepted = []
    contradiction = False
    for witness in witnesses:
        match = match_title(witness['text'], config)
        if match is None:
            continue
        if not math.isfinite(witness['detector_confidence']) or not math.isfinite(witness['ocr_confidence']) or witness['detector_confidence'] < config['minimum_detection_confidence'] or witness['ocr_confidence'] < config['minimum_ocr_confidence']:
            continue
        if match['contradictory']:
            contradiction = True
            continue
        accepted.append(dict(witness, **match))
    for i, first in enumerate(accepted):
        for second in accepted[i+1:]:
            if not set(first['supported_forms']) & set(second['supported_forms']):
                contradiction = True
    if contradiction or not accepted:
        return dict(form=original, confidence=classifier[original], baseline_form=original,
                    reason='conflicting_titles' if contradiction else 'classifier_only',
                    needs_review=True,
                    scores=dict(classifier), witnesses=accepted)
    # Correlated OCR reads of the same printed title must not multiply votes.
    accepted.sort(key=lambda w: w['quality']*w['detector_confidence']*w['ocr_confidence'], reverse=True)
    witness = accepted[0]
    reliability=lambda w:w['quality']*w['detector_confidence']*w['ocr_confidence']
    active=[w for w in accepted if reliability(w)>=reliability(witness)*config['relative_support_minimum']]
    support=set.intersection(*(set(w['supported_forms']) for w in active))
    if not support:
        return dict(form=original,confidence=classifier[original],baseline_form=original,
                    reason='conflicting_titles',needs_review=True,scores=dict(classifier),witnesses=accepted)
    strength = config['evidence_weight']*min(map(reliability,active))
    retained=1-config['prior_floor']*len(classifier)
    assert retained>0
    scores = {form: math.log(config['prior_floor']+retained*score) + strength*math.log(
        config['supported_likelihood'] if form in support else config['unsupported_likelihood'])
        for form, score in classifier.items()}
    maximum = max(scores.values())
    scores = {k: math.exp(v-maximum) for k, v in scores.items()}
    total = sum(scores.values())
    scores = {k: v/total for k, v in scores.items()}
    ordered = sorted(scores, key=scores.get, reverse=True)
    form = ordered[0]
    disagreement = original not in support
    reason='title_corrected_classifier' if form!=original else 'unresolved_title_disagreement' if disagreement else 'partial_title_support' if len(support)>1 else 'classifier_and_title_agree'
    return dict(form=form, confidence=scores[form], baseline_form=original,
                reason=reason,
                needs_review=disagreement or len(support)>1 or scores[form] < .65 or scores[form]-scores[ordered[1]] < .2,
                scores=scores, witnesses=accepted,effective_supported_forms=[f for f in classifier if f in support])


def title_lines(image, maximum=3):
    """Split printed lines by ink projection; no page/template coordinates."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    radius=min(15,max(5,round(h*.25)))
    background=cv2.boxFilter(gray,cv2.CV_32F,(radius*2+1,radius*2+1),normalize=True,borderType=cv2.BORDER_REPLICATE)
    ink = gray.astype(np.float32) < background-10.
    rows = ink.sum(1)
    # A thin page edge can span every row without being a text line. Scale
    # the projection floor to the strongest text row, retaining short subtitles.
    active = rows >= max(2, math.ceil(w*.004), math.ceil(rows.max()*.05))
    spans = []
    for y in range(h):
        if active[y] and (not spans or y-spans[-1][-1]-1 > max(2, round(h*.025))):
            spans.append([y])
        elif active[y]:
            spans[-1].append(y)
    if not spans or len(spans) > maximum:
        return [image]
    output = []
    for rows in spans:
        if len(rows) < 2:
            continue
        top, bottom = max(0, rows[0]-4), min(h, rows[-1]+5)
        columns = np.where(ink[rows[0]:rows[-1]+1].sum(0)>0)[0]
        if not len(columns):
            continue
        left, right = max(0, int(columns[0])-3), min(w, int(columns[-1])+4)
        if right-left >= 5:
            output.append(image[top:bottom, left:right])
    return output or [image]


def line_witnesses(readings,detector_confidence):
    """A noisy caption cannot veto an independently readable heading line.

    Main + role lines can jointly identify a form. These correlated subsets are
    intersected by fuse(), never counted as independent repeated votes.
    """
    readable=[(text,confidence) for text,confidence in readings if text.strip()]
    return [dict(text=' '.join(text for text,_ in subset),
                 detector_confidence=detector_confidence,
                 ocr_confidence=min(confidence for _,confidence in subset))
            for count in range(1,len(readable)+1) for subset in combinations(readable,count)]


def read_title(crop, reader, maximum=3):
    readings=[]
    for line in title_lines(crop,maximum):
        probabilities=reader.probabilities(line)
        ids=probabilities.argmax(1)
        selected=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
        text=reader.decode(probabilities)
        confidence=float(np.mean(probabilities[selected,ids[selected]])) if selected and text else 0.
        readings.append((text,confidence))
    return dict(text=' '.join(t for t, _ in readings),
                ocr_confidence=min((c for t, c in readings if t.strip()), default=0.))
