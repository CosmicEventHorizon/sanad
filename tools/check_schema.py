#!/usr/bin/env python3
"""Release gate: approved document, editable diagram, Room and model JSON must agree."""
from pathlib import Path
import hashlib,json,re,sqlite3,sys
from generate_schema import ROOT,FORMS,CHILDREN,load,sql_type

def check():
 tables=load(); metadata=json.loads((ROOT/'schema/database.json').read_text())
 assert metadata['tables']==tables
 assert metadata['source_sha256']==hashlib.sha256((ROOT/'DATABASE_SCHEMA.md').read_bytes()).hexdigest()
 assert json.loads((ROOT/'app/src/main/assets/models/database_schema.json').read_text())==metadata
 assert metadata['storage_buckets']=={'sanad-scans':{'public':False}}
 pg=(ROOT/'schema/postgresql.sql').read_text()
 for table,fields in tables.items():
  block=pg.split('CREATE TABLE public."'+table+'" (',1)[1].split(');',1)[0]
  for f in fields:
   typ='public.'+f['postgres_enum'] if f['type']=='ENUM' else f['type']
   assert re.search(r'^\s*'+re.escape(f['name'])+r'\s+'+re.escape(typ)+r'(?:\s|,|$)',block,re.M),(table,f['name'])
 assert "VALUES ('sanad-scans', 'sanad-scans', false)" in pg
 assert len(re.findall(r'CREATE TYPE public\.',pg))==18
 room=json.loads((ROOT/'app/schemas/com.sanad.app.infrastructure.persistence.database.SanadDatabase/4.json').read_text())['database']
 assert {e['tableName'] for e in room['entities']}==set(tables)
 for e in room['entities']:
  fields={f['name']:f for f in tables[e['tableName']]}
  assert {f['columnName'] for f in e['fields']}==set(fields)
  for f in e['fields']:
   expected=fields[f['columnName']]
   assert f['notNull']==expected['required'],(e['tableName'],f)
   assert f['affinity']==sql_type(expected),(e['tableName'],f)
 assets=ROOT/'app/src/main/assets/forms'
 assert {p.name for p in assets.iterdir()}==set(FORMS)
 todo=(ROOT/'app/src/main/java/com/sanad/app/domain/schema/UnsupportedCapture.kt').read_text()
 unsupported=[]
 for form in FORMS:
  folder=assets/form;spec=json.loads((folder/'spec.json').read_text());template=json.loads((folder/'template.json').read_text());anchors=json.loads((folder/'anchors.json').read_text());grammar=json.loads((folder/'grammar.json').read_text());assert {'aliases','unknown','not_applicable'}<=grammar.keys();rules=grammar['rules']
  assert spec['form_id']==template['form_id']==form
  fields={f['id']:f for s in template['sections'] for f in s['fields']}
  expected={f['name']:f for f in tables[form] if f['name'] not in ['id','record_id']}
  for child,(parent,count,key) in CHILDREN.items():
   if parent==form:
    for i in range(count):expected.update({f'{child}[{i}].{f["name"]}':f for f in tables[child] if f['name'] not in ['id','record_id']})
  assert set(fields)==set(expected)==set(rules),(form,set(fields)^set(expected))
  for key,f in fields.items():
   assert f['sql_type']==expected[key]['type'] and f['required']==expected[key]['required'],(form,key)
   if f['sql_type']=='ENUM':assert [o['id'] for o in f['options']]==expected[key]['values']
   if not f['capture_supported']:
    unsupported.append(form+'.'+key);assert form+'.'+key in todo
  for a in anchors['classes']:
   if a['field_type']=='geometry':continue
   assert a['field_id'] in fields and fields[a['field_id']]['capture_supported']
   assert a['source_key']==a['field_id']
   if fields[a['field_id']]['sql_type']=='BOOLEAN':assert a['field_type']=='boolean'
  # Existing YOLO output indices must remain present, even for disabled fields.
  assert set(a['class_id'] for a in anchors['classes'])==set(range(anchors['detector_class_count']))
 for file in ['forms.json','form_routing.json']:
  assert json.loads((ROOT/'app/src/main/assets/models/dayone'/file).read_text())['classes']==FORMS
 db=sqlite3.connect(':memory:');db.execute('PRAGMA foreign_keys=ON');db.executescript((ROOT/'schema/database.sql').read_text())
 assert {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}==set(tables)
 def reject(sql):
  try:db.execute(sql)
  except sqlite3.IntegrityError:return
  raise AssertionError('Constraint accepted invalid data: '+sql)
 reject("INSERT INTO Patient(id,cin) VALUES ('missing',NULL)")
 reject("INSERT INTO Patient(id,cin) VALUES ('empty','')")
 reject("INSERT INTO Record(id,patient_id,form_type,created_at,review_status) VALUES ('r','missing','Delivery',0,0)")
 db.execute("INSERT INTO Patient(id,cin) VALUES ('p','AB12')")
 reject("INSERT INTO Record(id,patient_id,form_type,created_at,review_status) VALUES ('r','p','old_form_name',0,0)")
 db.execute("INSERT INTO Record(id,patient_id,form_type,created_at,review_status) VALUES ('r','p','Delivery',0,0)")
 db.execute("INSERT INTO Delivery(id,record_id,instruments_forceps,instruments_vacuum) VALUES ('d','r',1,1)")
 reject("INSERT INTO Delivery(id,record_id) VALUES ('duplicate','r')")
 reject("UPDATE Delivery SET instruments_forceps=2")
 reject("DELETE FROM Patient WHERE id='p'")
 reject("DELETE FROM Record WHERE id='r'")
 db.execute("DELETE FROM Delivery WHERE record_id='r'");db.execute("DELETE FROM Record WHERE id='r'")
 print(f'Schema gate passed: {len(tables)} tables, {sum(map(len,tables.values()))} columns, eight bundles, {len(unsupported)} explicit capture TODOs.')
if __name__=='__main__':check()
