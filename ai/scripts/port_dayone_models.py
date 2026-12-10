#!/usr/bin/env python3
"""Stage the frozen eight-form model pack on Arch and convert its form bundles.

Weights are immutable hardlinks, not duplicate downloads. The APK finalizer embeds
all four readers directly into APK assets without copying them through AGP caches.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')

def immutable_link(source, target):
    source = source.resolve(strict=True)
    if source.stat().st_dev != ROOT.stat().st_dev:
        raise RuntimeError(f'Refusing a source outside the Arch filesystem: {source}')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if os.path.samefile(source, target): return
        if hashlib.sha256(source.read_bytes()).digest() == hashlib.sha256(target.read_bytes()).digest(): return
        raise FileExistsError(f'Refusing to replace unrelated existing file: {target}')
    os.link(source, target)

def convert(source):
    assets = ROOT/'app/src/main/assets'
    pack = source/'vision_pipeline/mobile_install_all_forms'
    staged = ROOT/'ai/model_packs/dayone'
    manifest = json.loads((pack/'manifest.json').read_text())
    for relative, metadata in manifest['files'].items():
        original = pack/relative
        if original.stat().st_size != metadata['bytes']: raise ValueError(relative)
        immutable_link(original, staged/relative)
    immutable_link(pack/'manifest.json', staged/'manifest.json')
    for route in ['latin','arabic','numeric','date']:
        write(assets/f'models/dayone/{route}/reader.json', json.loads((pack/route/'reader.json').read_text()))
    ocr_files={}
    for route in ['latin','arabic','numeric','date']:
        config=json.loads((pack/route/'reader.json').read_text())
        for key in ['encoder','decoder']:
            name=route+'/'+config[key];ocr_files[name]=manifest['files'][name]
    write(assets/'models/dayone/weights_manifest.json',dict(version=1,files=ocr_files))
    for name in ['forms','script','handwriting']:
        immutable_link(pack/f'{name}.onnx', assets/f'models/dayone/{name}.onnx')
        write(assets/f'models/dayone/{name}.json', json.loads((pack/f'{name}.json').read_text()))
    # The source's blank renderer removes synthetic patient text and ink from
    # the PDF; never use a filled example as a registration template.
    sys.path.insert(0, str(source/'scripts'))
    from generate_diverse_forms import blank_template, PDF
    import fitz
    strings = {}
    bundles = []
    for number, directory in enumerate(sorted((pack/'forms_config').iterdir()), 1):
        original = json.loads((directory/'spec.json').read_text())
        grammar = json.loads((directory/'grammar.json').read_text())
        form = directory.name
        form_id = 'pregnancy_monitoring' if number == 1 else form[3:]
        folder = assets/'forms'/form_id
        folder.mkdir(parents=True, exist_ok=True)
        write(folder/'grammar.json',grammar)
        # Existing Form 1 detector has a different class contract. Keep it as a
        # separate prior asset, and give imported weights an unambiguous name.
        immutable_link(directory/'anchors.onnx', folder/'dayone_anchors.onnx')
        boxes = json.loads((source/f'data/processed/all_forms/{form}/training_anchor_boxes.json').read_text())
        slots = {x['key']:x for x in json.loads((source/f'data/forms/{form}/field_layout.json').read_text())}
        classes = original['classes']
        converted = []
        fields = []
        def resource(key, value):
            name = f'dayone_{number}_'+re.sub('[^a-z0-9_]', '_', key.lower())
            strings[name] = value
            return name
        def relative(box, anchor):
            x,y,r,b=boxes[anchor]['box']; cx,cy=(x+r)/2,(y+b)/2
            # Source coordinates are centered at the anchor; the newer runtime
            # uses its top-left as (0,0). Preserve that half-anchor translation.
            return [.5+(box[0]-cx)/(r-x),.5+(box[1]-cy)/(b-y),.5+(box[2]-cx)/(r-x),.5+(box[3]-cy)/(b-y)]
        for key,binding in original['bindings'].items():
            slot=slots[key];kind=binding['kind']; primary=binding.get('anchor')
            if kind=='choice': primary=(binding.get('note') or binding['options'][0])['anchor']
            schema=binding['schema'];type_ = 'text'
            if kind=='printed': type_='printed'
            elif kind=='checkbox': type_='boolean'
            elif kind=='choice': type_='multiple_choice' if schema['type']=='array' else 'single_choice'
            elif schema['type'] in ['double','integer']: type_='numeric'
            route='date' if schema['type']=='date' else 'numeric' if schema['type'] in ['double','integer'] or key=='record_code' else 'auto'
            # Retain newer Form 1 record identity and choice IDs.
            field_id=({'record_code':'form_number','coverage_mode':'facility_mobility','other_risk_factor':'other_risk_factors'}.get(key,key) if number==1 else key)
            crop=relative(slot['box'],primary) if kind!='choice' else [0,0,1,1]
            item=dict(class_id=classes.index(primary),field_id=field_id,field_type=type_,relative_crop=crop,canonical_anchor=boxes[primary]['box'],ocr_route=route,source_key=key)
            item['schema_rule']=grammar['rules'][re.sub(r'\[\d+\]','[]',key)]
            if kind=='printed': item['fixed_value']=str(binding['fixed'])
            if kind=='choice':
                item['options']=[]
                for option in slot['options']:
                    value=str(option['value'])
                    if number==1: value={'HEART_DISEASE':'cardiopathy'}.get(value,value.lower())
                    item['options'].append(dict(id=value,relative_crop=relative(option['box'],primary)))
                if slot.get('note_box'):
                    item['options'].append(dict(id='other' if number==1 else 'OTHER',relative_crop=relative(slot['note_box'],primary),handwriting_presence=True))
            converted.append(item)
            label=slot.get('hint') or key
            if '.' in key or '[' in key:
                label=re.sub(r'\[(\d+)\]',lambda match:' '+str(int(match[1])+1),key).replace('.',' / ')
            label=label.replace('_',' ').strip()
            field=dict(id=field_id,type=type_,label_string_resource=resource(field_id,label))
            if item.get('options'):
                field['options']=[dict(id=o['id'],label_string_resource=resource(field_id+'_'+o['id'],o['id'])) for o in item['options']]
            fields.append(field)
        # Geometry-only anchors preserve every detector class, including row /
        # column labels not independently exposed as clinical fields.
        used={x['class_id'] for x in converted}
        for i,name in enumerate(classes):
            if i not in used: converted.append(dict(class_id=i,field_id='_geometry_'+name,field_type='geometry',relative_crop=[0,0,1,1],canonical_anchor=boxes[name]['box']))
        write(folder/'anchors.json', dict(classes=converted, detector_class_count=len(classes)))
        base=f'forms/{form_id}'
        detector=dict(engine='onnx_runtime',architecture='yolo11n_obb',model=base+'/dayone_anchors.onnx',input=dict(width=1280,height=1280),confidence_threshold=.25,iou_threshold=.45,maximum_detections=600)
        handwriting=dict(detector,model='models/dayone/handwriting.onnx',confidence_threshold=.15,crop_padding=.15)
        spec=dict(schema_version=1,form_id=form_id,template=base+'/template.json',registration_template=base+'/registration_template.jpg',anchors=base+'/anchors.json',supported_locales=['en','fr','ar'],pipeline=dict(anchor_detection=detector,handwriting_detection=handwriting,handwriting_recognition=dict(engine='dayone_transformer',model_directory='models/dayone/latin',arabic_model_directory='models/dayone/arabic',script_model='models/dayone/script.onnx'),numeric_recognition=dict(engine='dayone_transformer',model_directory='models/dayone/numeric'),date_recognition=dict(engine='dayone_transformer',model_directory='models/dayone/date'),checkbox_recognition=dict(model='models/checkbox_linear.json',engine='linear_classifier',minimum_ink_ratio=.08)))
        write(folder/'spec.json',spec)
        spec['grammar']=base+'/grammar.json'
        write(folder/'spec.json',spec)
        write(folder/'template.json',dict(schema_version=1,form_id=form_id,title_string_resource=resource('title',form[3:].replace('_',' ').title()),sections=[dict(id='fields',label_string_resource=resource('fields','Form fields'),fields=fields)]))
        with fitz.open(PDF) as document:
            blank_template(document,number).save(folder/'registration_template.jpg',quality=95)
        bundles.append(dict(number=number,form_id=form_id,source_form=form,field_count=len(fields),anchor_classes=len(classes)))
    routing=dict(classes=[b['form_id'] for b in bundles],model='models/dayone/forms.onnx',size=320)
    write(assets/'models/dayone/form_routing.json',routing)
    xml='<resources>\n'+''.join(f'    <string name="{k}" translatable="false">{escape(v).replace(chr(39), chr(92)+chr(39))}</string>\n' for k,v in strings.items())+'</resources>\n'
    (ROOT/'app/src/main/res/values/dayone_forms.xml').write_text(xml)
    write(ROOT/'ai/model_packs/dayone_port.json',dict(source=str(source),source_manifest_sha256=hashlib.sha256((pack/'manifest.json').read_bytes()).hexdigest(),weights='immutable hardlinks on Arch; no retraining',total_source_bytes=sum(x['bytes'] for x in manifest['files'].values()),forms=bundles))
    print(json.dumps(bundles,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon'))
    convert(parser.parse_args().source)
