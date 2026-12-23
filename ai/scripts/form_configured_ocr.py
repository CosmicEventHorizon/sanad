"""Desktop parity adapter for FormOcrConfig.kt, used by full pipeline benchmarks."""
import json
from pathlib import Path
import re

import cv2
import numpy as np
from benchmark_mobile_ocr import PaddleRecognizer
from dayone_ocr import DayOneOCR, session
from dayone_field_parsing import parse_field, normalize

ROOT=Path(__file__).resolve().parents[2]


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
        self.specialist_retries={}

    def close(self):
        self.ctc=None
        self.ctc_directory=None
        super().close()

    def ctc_read(self,crop,language,numeric=False):
        directory=self.assets/((self.arabic_numeric_directory if numeric else self.arabic_directory) if language=='arabic' else 'models/ppocrv5_latin')
        if self.ctc_directory!=directory:
            self.close()
            reader=PaddleRecognizer(directory/'recognizer.onnx',directory/'ppocrv6_dict.txt',threads=2)
            # Match Android's two-thread BASIC options and disabled arena/memory pattern.
            reader.session=session(directory/'recognizer.onnx')
            self.ctc=reader
            self.ctc_directory=directory
        pixels=self.ctc.prepare(crop)
        probabilities=self.ctc.session.run(None,{self.ctc.session.get_inputs()[0].name:pixels})[0][0]
        ids=probabilities.argmax(1)
        positions=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
        text=self.ctc.decode(probabilities)
        confidence=float(np.mean(probabilities[positions,ids[positions]])) if positions else 0.
        if not text.strip():confidence=0.
        if language=='arabic':text=arabic_logical_order(text)
        image=np.clip((pixels[0].transpose(1,2,0)+1)*127.5,0,255).astype(np.uint8)
        return dict(text=text,confidence=confidence,route=language,tokens=[],pieces=[],ocr_input=image)

    def recognize_for_field(self,crop,route,anchor):
        language=None
        if route=='arabic' and self.compact_arabic:language='arabic'
        elif route in ('numeric','date') and self.numerical_script=='arabic':
            if self.arabic_fast_numeric:language='arabic'
        elif route in ('numeric','date') and self.fast_numeric and self.form_id!='RecordDetails':language='latin'
        elif self.fast and route!='arabic':
            language=self.numerical_script if route in ('numeric','date') else 'latin'
        if language is None:return super().recognize(crop,route)
        result=self.ctc_read(crop,language,route in ('numeric','date'))
        result['route']=route
        issues=parse_field(result['text'],anchor)[1] if route in ('numeric','date') else []
        invalid=any(not i.startswith('INFERRED_UNIT_REQUIRES_REVIEW') for i in issues)
        if route in ('numeric','date') and invalid and normalize(result['text']).casefold() not in self.missing_markers:
            self.specialist_retries[anchor['field_id']]=(route,crop.copy())
            result['confidence']=min(.3,result['confidence'])
        if route=='arabic' and not any(is_arabic_letter(c) for c in result['text']):
            result['confidence']=0.
        return result

    def prepare_fields(self,source,anchors,matches,padding):
        self.specialist_retries={}
        super().prepare_fields(source,anchors,matches,padding)
        for route in ('numeric','date'):
            for key,(retry_route,crop) in self.specialist_retries.items():
                if retry_route!=route:continue
                result=super().recognize(crop,route)
                result['routes_tried']=[route]
                self.cache[key]=result
        self.specialist_retries.clear()
        self.close()
