"""Desktop parity adapter for FormOcrConfig.kt, used by full pipeline benchmarks."""
import json
from pathlib import Path
import re
import time

import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleRecognizer
from dayone_ocr import DayOneOCR, session
from dayone_field_parsing import parse_field, normalize

ROOT=Path(__file__).resolve().parents[2]

def needs_specialist(issues):
    review_only=('INFERRED_UNIT_REQUIRES_REVIEW','OUTSIDE_OCR_SANITY_RANGE','OUTSIDE_TRANSCRIPTION_REVIEW_RANGE','INCOMPLETE_DATE_REQUIRES_REVIEW','AMBIGUOUS_CENTURY_REQUIRES_REVIEW')
    return any(not i.startswith(review_only) for i in issues)


def is_arabic_letter(c):
    return c.isalpha() and any(a<=ord(c)<=b for a,b in ((0x600,0x6ff),(0x750,0x77f),(0x8a0,0x8ff),(0xfb50,0xfdff),(0xfe70,0xfeff)))


def arabic_logical_order(text):
    pieces=[]
    run=''
    for c in text:
        if not is_arabic_letter(c):
            run+=c
        else:
            if run:pieces.append(run);run=''
            pieces.append(c)
    if run:pieces.append(run)
    return ''.join(reversed(pieces))


class FormConfiguredOCR(DayOneOCR):
    def __init__(self, assets, form_id, script_override='auto'):
        super().__init__(assets,script_override=script_override)
        config=(ROOT/'app/src/main/java/com/sanad/app/infrastructure/ocr/FormOcrConfig.kt').read_text()
        forms=json.loads((self.assets/'models/dayone/form_routing.json').read_text())['classes']
        number=forms.index(form_id)+1
        self.form_id=form_id
        self.fast_numeric='const val FAST_LATIN_NUMERICS = true' in config
        self.numeric_directory=re.search(r'const val FAST_NUMERIC_DIRECTORY = "([^"]+)"',config)[1]
        self.fast=re.search(rf'val FORM_{number} = Profile\.(\w+)',config)[1]=='FAST_CTC'
        self.compact_arabic='const val USE_COMPACT_ARABIC = true' in config
        arabic_profile=re.search(rf'val ARABIC_FORM_{number} = ArabicModel\.(\w+)',config)[1]
        directories={name:re.search(rf'const val {constant} = "([^"]+)"',config)[1] for name,constant in (
            ('ORIGINAL','FAST_ARABIC_DIRECTORY'),('HANDWRITING','HANDWRITING_ARABIC_DIRECTORY'),('NUMERIC','NUMERIC_ARABIC_DIRECTORY'))}
        self.arabic_directory=directories[arabic_profile]
        numeric_profile=re.search(r'val ARABIC_NUMERIC_READER = ArabicModel\.(\w+)',config)[1]
        self.arabic_numeric_directory=directories[numeric_profile]
        numeric_forms=re.search(r'val ARABIC_FAST_NUMERIC_FORMS = setOf\((.*?)\)',config,re.S)[1]
        self.arabic_fast_numeric=form_id in re.findall(r'"([^"]+)"',numeric_forms)
        grammar=json.loads((self.assets/f'forms/{form_id}/grammar.json').read_text())
        self.missing_markers={normalize(v).casefold() for v in grammar['unknown']+grammar['not_applicable']}
        self.ctc=None
        self.ctc_directory=None
        self.language_model=None
        self.latin_handwriting_second_pass='const val LATIN_HANDWRITING_SECOND_PASS = true' in config
        self.latin_handwriting_directory=re.search(r'const val LATIN_HANDWRITING_DIRECTORY = "([^\"]+)"',config)[1]
        self.latin_handwriting_limit=int(re.search(r'const val MAX_LATIN_HANDWRITING_CROPS = (\d+)',config)[1])
        self.latin_handwriting_budget=int(re.search(r'const val LATIN_HANDWRITING_BUDGET_MS = (\d+)',config)[1])/1000
        self.specialist_retries={}
        self.pressure_pair_cache={}
        self.retry_limit=int(re.search(r'const val MAX_SPECIALIST_RETRIES = (\d+)',config)[1])
        self.retry_budget=int(re.search(r'const val SPECIALIST_RETRY_BUDGET_MS = (\d+)',config)[1])/1000

    def close(self):
        self.ctc=None
        self.ctc_directory=None
        self.language_model=None
        super().close()

    def ctc_read(self,crop,language,numeric=False,directory_override=None):
        directory=self.assets/((self.arabic_numeric_directory if numeric else self.arabic_directory) if language=='arabic' else self.numeric_directory if numeric else 'models/ppocrv5_latin')
        if directory_override is not None:directory=directory_override
        if self.ctc_directory!=directory:
            self.close()
            reader=PaddleRecognizer(directory/'recognizer.onnx',directory/'ppocrv6_dict.txt',threads=2)
            # Match Android's optimized CPU session and disabled arena/memory pattern.
            reader.session=session(directory/'recognizer.onnx')
            self.ctc=reader
            self.ctc_directory=directory
        if language=='latin' and numeric:
            scale=float(re.search(r'const val LATIN_NUMERIC_HORIZONTAL_SCALE = ([0-9.]+)',(ROOT/'app/src/main/java/com/sanad/app/infrastructure/ocr/FormOcrConfig.kt').read_text())[1])
            crop=cv2.resize(crop,(round(crop.shape[1]*scale),crop.shape[0]),interpolation=cv2.INTER_CUBIC)
        pixels=self.ctc.prepare(crop)
        probabilities=self.ctc.session.run(None,{self.ctc.session.get_inputs()[0].name:pixels})[0][0]
        ids=probabilities.argmax(1)
        positions=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
        text=self.ctc.decode(probabilities)
        confidence=float(np.mean(probabilities[positions,ids[positions]])) if positions else 0.
        if not text.strip():confidence=0.
        if language=='arabic':text=arabic_logical_order(text)
        image=np.clip((pixels[0].transpose(1,2,0)+1)*127.5,0,255).astype(np.uint8)
        result=dict(text=text,confidence=confidence,route=language,tokens=[],pieces=[],ocr_input=image)
        if language=='latin' and not numeric:
            from character_language_model import CharacterLanguageModel
            from ctc_prefix_decode import prefix_beam_decode
            prior_path=self.assets/'models/ppocrv5_latin/character_prior.json'
            if prior_path.exists():
                if self.language_model is None:self.language_model=CharacterLanguageModel(json.loads(prior_path.read_text()))
                number_pattern=r'(?<![^\W_])\d+(?:[.,/-]\d+)*(?![^\W_])'
                numbers=re.findall(number_pattern,text)
                accepts=lambda prefix:re.findall(number_pattern,''.join(self.ctc.characters[t] for t in prefix).strip())==numbers
                scorer=self.language_model.prefix_scorer(self.ctc.characters,.2)
                greedy_score=float(np.log(np.maximum(probabilities.max(1),1e-30)).sum())
                ids,score=prefix_beam_decode(probabilities,8,8,scorer,accepts,greedy_score-4.6)
                candidate=''.join(self.ctc.characters[t] for t in ids).strip()
                if candidate and candidate!=text and re.findall(number_pattern,text)==re.findall(number_pattern,candidate):
                    support=float(np.exp((score-scorer(ids)-greedy_score)/max(1,len(candidate))))
                    result.update(text=candidate,confidence=min(.65,confidence,support),unconstrained_text=text,decoding='open_character_prior_review_required')
        if numeric:
            from ctc_prefix_decode import prefix_beam_decode
            greedy_score=float(np.log(np.maximum(probabilities.max(1),1e-30)).sum())
            ids,score=prefix_beam_decode(probabilities,8,8,minimum_ctc_log_probability=greedy_score-4.6)
            candidate=''.join(self.ctc.characters[t] for t in ids).strip()
            if language=='arabic':candidate=arabic_logical_order(candidate)
            if candidate and candidate!=result['text']:
                support=float(np.exp((score-greedy_score)/max(1,len(candidate))))
                result.update(text=candidate,confidence=min(.65,confidence,support),unconstrained_text=text,decoding='ctc_prefix_path_review_required')
            from numeric_ctc_constraint import alternative
            candidate=alternative(probabilities,self.ctc.characters,result['text'],self._field_anchor,arabic_logical_order if language=='arabic' else lambda text:text)
            if candidate:result.update(candidate,confidence=min(result['confidence'],candidate['confidence']))
        return result

    def recognize_for_field(self,crop,route,anchor):
        self._field_anchor=anchor
        language=None
        if route=='arabic' and self.compact_arabic:language='arabic'
        elif route in ('numeric','date') and self.numerical_script=='arabic':
            if self.arabic_fast_numeric:language='arabic'
        elif route in ('numeric','date') and self.fast_numeric:language='latin'
        elif self.fast and route!='arabic':
            language=self.numerical_script if route in ('numeric','date') else 'latin'
        if language is None:return super().recognize(crop,route)
        result=self.ctc_read(crop,language,route in ('numeric','date'))
        if language=='latin' and route=='numeric' and anchor.get('source_key',anchor['field_id']).endswith(('systolic_bp_mmhg','diastolic_bp_mmhg')):
            from dayone_field_parsing import PAIR
            from pressure_pair_crop import split_pressure_pair
            import hashlib
            if PAIR.fullmatch(normalize(result['text'])) is None:
                key=hashlib.sha256(crop.tobytes()).hexdigest()
                if key not in self.pressure_pair_cache:
                    pair=split_pressure_pair(crop)
                    reads=[self.ctc_read(part,'latin',True) for part in pair] if pair else []
                    valid=len(reads)==2 and all(re.fullmatch(r'\d{1,6}',r['text']) for r in reads)
                    self.pressure_pair_cache[key]=(reads,pair) if valid else None
                cached=self.pressure_pair_cache[key]
                if cached:
                    reads,pair=cached
                    result=dict(result,text='/'.join(r['text'] for r in reads),confidence=min(.65,*(r['confidence'] for r in reads)),unconstrained_text=result['text'],decoding='visual_pressure_separator_review_required',
                                extra_reader_calls=[dict(role='pressure_'+str(i),ocr_input=r['ocr_input'],crop=part) for i,(r,part) in enumerate(zip(reads,pair))])
        result['route']=route
        issues=parse_field(result['text'],anchor)[1] if route in ('numeric','date') else []
        invalid=needs_specialist(issues)
        if route in ('numeric','date') and invalid and normalize(result['text']).casefold() not in self.missing_markers:
            self.specialist_retries[anchor['field_id']]=(route,crop.copy())
            result['confidence']=min(.3,result['confidence'])
        if route=='arabic' and not any(is_arabic_letter(c) for c in result['text']):
            result['confidence']=0.
        return result

    def prepare_fields(self,source,anchors,matches,padding):
        self.specialist_retries={}
        self.pressure_pair_cache={}
        super().prepare_fields(source,anchors,matches,padding)
        retry_started=time.monotonic();retry_count=0
        for route in ('numeric','date'):
            for key,(retry_route,crop) in self.specialist_retries.items():
                if retry_route!=route:continue
                if retry_count>=self.retry_limit or time.monotonic()-retry_started>=self.retry_budget:break
                retry_count+=1
                self._retry_field=key
                result=self.recognize(crop,route,deadline=retry_started+self.retry_budget)
                if not result.get('completed',True) or not result['text'].strip():continue
                result['routes_tried']=[route]
                previous=self.cache[key];anchor=next(a for a in anchors if a['field_id']==key)
                old_issues=parse_field(previous['text'],anchor)[1];new_issues=parse_field(result['text'],anchor)[1]
                old_bad=needs_specialist(old_issues);new_bad=needs_specialist(new_issues)
                old_score=min(.3,previous['confidence']) if old_issues else previous['confidence']
                new_score=min(.3,result['confidence']) if new_issues else result['confidence']
                if (old_bad and not new_bad) or (old_bad==new_bad and new_score>old_score):self.cache[key]=result
        self.specialist_retries.clear()
        if self.latin_handwriting_second_pass:
            from latin_handwriting_policy import attempt,accept
            from diagnose_android_pipeline import rectify_detection
            from ocr_text_lines import split_text_lines
            self.close();started=time.monotonic();reads=0
            for anchor in anchors:
                key=anchor['field_id'];previous=self.cache.get(key)
                if previous is None or previous.get('route')!='latin':continue
                original_confidence=previous.get('script_confidence_before_clamp',previous['confidence'])
                if not attempt(previous['text'],original_confidence):continue
                if reads>=self.latin_handwriting_limit or time.monotonic()-started>=self.latin_handwriting_budget:break
                crop,_=rectify_detection(source,matches[key],padding);lines=split_text_lines(crop);parts=[]
                for line in lines:
                    if reads>=self.latin_handwriting_limit or time.monotonic()-started>=self.latin_handwriting_budget:break
                    reads+=1;parts.append(self.recognize_latin_handwriting(line,anchor))
                if len(parts)==len(lines):
                    text=' '.join(p['text'] for p in parts).strip();confidence=min(p['confidence'] for p in parts)
                    if accept(previous['text'],original_confidence,text,confidence):
                        self.cache[key]=dict(previous,text=text,confidence=min(.5 if 'script_confidence_before_clamp' in previous else .65,confidence),unconstrained_text=previous['text'],decoding='qualified_latin_handwriting_second_pass_review_required',routes_tried=previous.get('routes_tried',[])+['latin_handwriting'])
        self.close()

    def recognize_latin_handwriting(self,crop,anchor):
        return self.ctc_read(crop,'latin',False,self.assets/self.latin_handwriting_directory)
