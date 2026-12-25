#!/usr/bin/env python3
"""Bind previously unsupported schema fields using the original printed artwork.

The added fields reuse a nearby registration label's channel. They are captured
from actual handwriting/outline observations, not from a fabricated label class.
"""
import json
from pathlib import Path
import unicodedata
import fitz
import numpy as np
from prepare_structure_training import PDF,ROOT,FORMS,outlines


def fold(value):return ''.join(c for c in unicodedata.normalize('NFKD',value).lower() if not unicodedata.combining(c)).strip()


def main():
    doc=fitz.open(PDF);enabled=[]
    definitions={
        'RecordDetails':[('parturient_name','nom/prenom de la parturiente','text')],
        'Delivery':[('patient_name','patiente','text')],
        'MotherHistory':[('cin','cin','text'),('address','adresse','text'),('phone','telephone','text'),('spouse_name','nom du mari','text')],
        'MotherEarlyPP':[('complications_present','presence de complication','boolean'),('medications_taken','notion de prise de medicaments','boolean')],
        'MotherLatePP':[('complications_present','presence de complication','boolean'),('medications_taken','notion de prise de medicaments','boolean')],
    }
    for form,fields in definitions.items():
        page=doc[FORMS.index(form)];pw,ph=page.rect.width,page.rect.height
        spans=[s for b in page.get_text('dict')['blocks'] for line in b.get('lines',[]) for s in line['spans'] if s['font'].startswith('Helvetica')]
        drawings=page.get_drawings();squares=[p for cls,p in outlines(page) if cls==0]
        directory=ROOT/'app/src/main/assets/forms'/form
        path=directory/'anchors.json';artifact=json.loads(path.read_text());anchors=artifact['classes']
        rules=json.loads((directory/'grammar.json').read_text())['rules']
        for key,prefix,kind in fields:
            if any(a['field_id']==key for a in anchors):continue
            candidates=[s for s in spans if fold(s['text']).startswith(prefix) and 'fictive' not in fold(s['text'])]
            assert candidates,(form,key,'Missing printed caption')
            label=candidates[0];x0,y0,x1,y1=label['bbox'];origin=label['origin']
            if kind=='boolean':
                proposals=[]
                for square in squares:
                    c=square.mean(0)/np.float32([1654/pw,2339/ph])
                    if c[0]>x1-3 and abs(c[1]-origin[1])<14:
                        proposals.append((abs(c[1]-origin[1])+abs(c[0]-x1)*.1,square))
                assert proposals,(form,key,'Missing printed checkbox')
                points=min(proposals,key=lambda x:x[0])[1];box=[*points.min(0),*points.max(0)]
            else:
                proposals=[]
                for drawing in drawings:
                    color=drawing.get('color')
                    if color is None or color[2]>color[0]+.2:continue
                    for item in drawing['items']:
                        if item[0]!='l':continue
                        a,b=item[1:]
                        if b.x-a.x<40 or abs(a.y-b.y)>4:continue
                        if -10<=a.x-x1<60 and abs(a.y-origin[1])<10:
                            proposals.append((abs(a.y-origin[1])*4+abs(a.x-x1),a,b))
                assert proposals,(form,key,'Missing printed underline')
                _,a,b=min(proposals,key=lambda x:x[0])
                box=[a.x*1654/pw,(a.y-15)*2339/ph,b.x*1654/pw,(b.y+2)*2339/ph]
            center=np.float32([(box[0]+box[2])*.5,(box[1]+box[3])*.5])
            def distance(anchor):
                c=anchor['canonical_anchor'];return np.linalg.norm(center-[(c[0]+c[2])*827,(c[1]+c[3])*1169.5])
            ref=min(anchors,key=distance);c=ref['canonical_anchor'];ax=c[0]*1654;ay=c[1]*2339;aw=(c[2]-c[0])*1654;ah=(c[3]-c[1])*2339
            relative=[float(v) for v in [(box[0]-ax)/aw,(box[1]-ay)/ah,(box[2]-ax)/aw,(box[3]-ay)/ah]]
            rule=rules.get(key,dict(type='boolean' if kind=='boolean' else 'string',allow_blank=True))
            anchors.append(dict(class_id=ref['class_id'],field_id=key,field_type=kind,relative_crop=relative,canonical_anchor=c,
                                ocr_route='numeric' if key in {'cin','phone'} else 'auto',source_key=key,schema_rule=rule,
                                label_evidence='layout_reference_only; TODO: dedicated printed-label training class'))
            enabled.append(form+'.'+key)
        path.write_text(json.dumps(artifact,indent=2,ensure_ascii=False)+'\n')
    # Keep the canonical schema capture map in step with newly bound fields.
    capture_path=ROOT/'schema/capture_map.json'
    capture=json.loads(capture_path.read_text())
    for form in FORMS:
        artifact=json.loads((ROOT/'app/src/main/assets/forms'/form/'anchors.json').read_text())
        for anchor in artifact['classes']:
            if anchor['field_type']=='geometry':continue
            entry=dict(class_id=anchor['class_id'],relative_crop=anchor['relative_crop'])
            choices=capture[form].setdefault(anchor['field_id'],[])
            if entry not in choices:choices.append(entry)
    capture_path.write_text(json.dumps(capture,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(enabled),flush=True)


if __name__=='__main__':main()
