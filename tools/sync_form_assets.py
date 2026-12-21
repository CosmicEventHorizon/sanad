#!/usr/bin/env python3
"""One-time schema-3 metadata port; preserves detector channel indices and crops.

The checked-in schema/capture_map.json records the exact existing crop assignments.
Unsupported fields deliberately have no inferred crop; see UnsupportedCapture.kt.
"""
from pathlib import Path
import copy,json,re
from generate_schema import ROOT,FORMS,CHILDREN,LEGACY,KOTLIN,write

def run():
 schema=json.loads((ROOT/'schema/database.json').read_text());tables=schema['tables'];capture={};todo=[]
 base=ROOT/'app/src/main/assets/forms'; snapshots=ROOT/'ai/runs/schema-migration/source-assets'
 for old,form in LEGACY.items():
  folder=base/form
  if not folder.exists():(base/old).rename(folder)
  def source(name):return json.loads((snapshots/old/name).read_text())
  def expected():
   fields={f['name']:dict(f,table=form) for f in tables[form] if f['name'] not in ['id','record_id']}
   for child,(parent,count,_) in CHILDREN.items():
    if parent==form:
     for i in range(count):
      for f in tables[child]:
       if f['name'] not in ['id','record_id']:fields[f'{child}[{i}].{f["name"]}']=dict(f,table=child,index=i)
   return fields
  fields=expected()
  def key(s):
   s=s.replace('visits[','PregnancyVisit[').replace('previous_pregnancy_anomalies[','MotherHistoryPregnancyAnomaly[').replace('previous_deliveries[','MotherHistoryDelivery[')
   s=s.replace('.nature','.anomaly_type').replace('follow_up_contacted','outreach_visits')
   if s.startswith(('family_history.','woman_history.')):s=s.replace('.','_')
   return {'patient_full_name':'parturient_name' if form=='RecordDetails' else 'patient_name','other_risk_factors':'risk_factors_other'}.get(s,s)
  oldgrammar=source('grammar.json')['rules']
  def rule(field,prior=None):
   f=fields[field];d=copy.deepcopy(prior or {})
   d['type']={'TEXT':'string','DATE':'date','REAL':'double','INTEGER':'integer','BOOLEAN':'boolean','ENUM':'enum'}[f['type']]
   d['allow_blank']=not f['required'];d['raw_text_preserved']=True
   for n in ['items','values','allowed_text','minimum','maximum']:d.pop(n,None)
   if f['type']=='ENUM':d['values']=f['values']
   if f['type']=='BOOLEAN':d['allowed_text']=['true','false','1','0','oui','non','نعم','لا']
   if f['type'] in ['INTEGER','REAL']:
    d.setdefault('unit_aliases',{});d.setdefault('unit_policy',{'ocr_substitutions':{}});d.setdefault('ocr_sanity_range',[-9e15,9e15])
   if f['type']=='DATE':d['formats']=['YYYY-MM-DD','DD/MM/YYYY','DD-MM-YYYY','DD.MM.YYYY']
   return d
  original=source('anchors.json'); anchors=[];supported=set();rules={}
  for a in original['classes']:
   n=key(a['field_id']);variants=[]
   if a.get('field_type')=='geometry':pass
   elif a.get('field_type')=='multiple_choice' or n in ['breast_condition','instrument','tetanus_vaccination_dose']:
    for option in a.get('options',[]):
     if option.get('handwriting_presence'):continue
     prefix={'breast_condition':'breast_conditions','instrument':'instruments'}.get(n,n)
     target=prefix+'_'+option['id'].lower()
     if target in fields:
      b=copy.deepcopy(a);b['relative_crop']=option['relative_crop'];b.pop('options',None);b['field_type']='boolean';b['registration_group']=n;variants.append((target,b))
   elif n in fields:
    # TODO(capture-medications): the legacy crop is a narrative handwriting
    # region, not the medication-history checkbox. Do not classify that region.
    if n=='medications_taken':pass
    else:
     b=copy.deepcopy(a)
     if n=='perineum_condition':
      repaired=next((o for o in b.get('options',[]) if o['id']=='REPAIRED'),None)
      if repaired:
       rb=copy.deepcopy(b);rb.pop('options',None);rb['field_type']='boolean';rb['relative_crop']=repaired['relative_crop'];variants.append(('perineum_repaired',rb))
      b['options']=[o for o in b.get('options',[]) if o['id']!='REPAIRED']
     if fields[n]['type']=='ENUM' and 'options' in b:
      b['options']=[o for o in b['options'] if o['id'] in fields[n]['values']]
     variants.append((n,b))
   if not variants:
    b=copy.deepcopy(a);b['field_id']='_detector_geometry_'+str(a['class_id']);b['field_type']='geometry'
    for attr in ['options','source_key','schema_rule','fixed_value']:b.pop(attr,None)
    anchors.append(b)
   for n,b in variants:
    b['field_id']=n;b['source_key']=n;b['schema_rule']=rule(n,oldgrammar.get(a.get('source_key',a['field_id'])) or a.get('schema_rule'))
    if b.get('field_type')=='printed':
     f=fields[n]
     b['fixed_value']=f['values'][f['index']] if n.endswith('.anomaly_type') else str(f.get('index',0)+1)
    anchors.append(b);supported.add(n);rules[n]=b['schema_rule']
  definitions=[];mapping={}
  for n,f in fields.items():
   fixed=None
   if n.endswith(('.visit_number','.delivery_number')):fixed=str(f['index']+1)
   if n.endswith('.anomaly_type'):fixed=f['values'][f['index']]
   typ={'TEXT':'text','DATE':'text','REAL':'numeric','INTEGER':'numeric','BOOLEAN':'boolean','ENUM':'single_choice'}[f['type']]
   definition=dict(id=n,type='printed' if fixed is not None else typ,label=n,sql_type=f['type'],table=f['table'],column=f['name'],required=f['required'],capture_supported=n in supported or fixed is not None)
   if fixed is not None:definition['fixed_value']=fixed
   if f['values']:definition['options']=[dict(id=v,label=v) for v in f['values']]
   if not definition['capture_supported']:
    definition['capture_todo']='TODO(capture): no validated detector/checkbox crop; leave blank for manual review.'
    todo.append((form,n))
   definitions.append(definition);rules.setdefault(n,rule(n))
   mapping[n]=[dict(class_id=a['class_id'],relative_crop=a['relative_crop']) for a in anchors if a['field_id']==n]
  capture[form]=mapping
  write(folder/'template.json',json.dumps(dict(schema_version=3,form_id=form,title_string_resource='dayone_'+str(FORMS.index(form)+1)+'_title',sections=[dict(id='fields',label=form,fields=definitions)]),ensure_ascii=False,indent=2)+'\n')
  write(folder/'anchors.json',json.dumps(dict(schema_version=3,classes=anchors,detector_class_count=original.get('detector_class_count',max(a['class_id'] for a in anchors)+1)),ensure_ascii=False,indent=2)+'\n')
  write(folder/'grammar.json',json.dumps(dict(schema_version=3,rules=rules,**{k:source('grammar.json')[k] for k in ['aliases','unknown','not_applicable']}),ensure_ascii=False,indent=2)+'\n')
  spec=source('spec.json')
  def rename(v):
   if isinstance(v,dict):return {k:rename(x) for k,x in v.items()}
   if isinstance(v,list):return [rename(x) for x in v]
   if isinstance(v,str):return v.replace(old,form)
   return v
  spec=rename(spec);spec['schema_version']=3;spec['form_id']=form;write(folder/'spec.json',json.dumps(spec,ensure_ascii=False,indent=2)+'\n')
 # Output class order is fixed by the existing trained classifier; names now use FormType.
 for name in ['form_routing.json','forms.json']:
  p=ROOT/'app/src/main/assets/models/dayone'/name;d=json.loads(p.read_text());d['classes']=FORMS;write(p,json.dumps(d,indent=2)+'\n')
 write(ROOT/'schema/capture_map.json',json.dumps(capture,indent=2)+'\n')
 lines=['package com.sanad.app.domain.schema','','/** Fields intentionally skipped until their capture geometry/model support is validated. */','object UnsupportedCapture {','    val fields = setOf(']
 for form,n in todo:lines+=['        // TODO(capture): validate '+form+'.'+n+' before enabling automatic extraction.','        "'+form+'.'+n+'",']
 lines+=['    )','}'];write(KOTLIN/'domain/schema/UnsupportedCapture.kt','\n'.join(lines)+'\n')
 print('Ported eight form bundles without changing weights/channel indices;',len(todo),'unsupported fields explicitly documented.')
if __name__=='__main__':run()
