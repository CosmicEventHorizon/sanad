#!/usr/bin/env python3
"""Emit the supplied PostgreSQL contract, including its shared enum types and private scan bucket."""
from generate_schema import ROOT, FORMS, CHILDREN, load, enum_type, POSTGRES_ENUMS as ENUMS

def generate():
 tables=load();types={}
 for table,fields in tables.items():
  for f in fields:
   if f['type']=='ENUM':types[ENUMS[enum_type(table,f)]]=f['values']
 out=['BEGIN;','']
 for name,values in types.items():out.append('CREATE TYPE public.'+name+' AS ENUM ('+', '.join("'"+v+"'" for v in values)+');')
 for table,fields in tables.items():
  columns=[]
  for f in fields:
   typ='public.'+ENUMS[enum_type(table,f)] if f['type']=='ENUM' else f['type'];col='    '+f['name']+' '+typ+(' NOT NULL' if f['required'] else '')
   if f['name']=='id':col+=' PRIMARY KEY'
   if table in FORMS and f['name']=='record_id':col+=' UNIQUE'
   if table=='Record' and f['name']=='review_status':col+=' DEFAULT false'
   columns.append(col)
  if table=='Record':columns.append('    FOREIGN KEY (patient_id) REFERENCES public."Patient"(id)')
  elif table!='Patient':
   columns.append('    FOREIGN KEY (record_id) REFERENCES public."Record"(id)')
   if table in CHILDREN:
    parent,maximum,key=CHILDREN[table];columns+=['    FOREIGN KEY (record_id) REFERENCES public."'+parent+'"(record_id)','    UNIQUE (record_id, '+key+')']
    if key!='anomaly_type':columns.append('    CHECK ('+key+' BETWEEN 1 AND '+str(maximum)+')')
  out+=['','CREATE TABLE public."'+table+'" (',',\n'.join(columns),');']
 out+=['',"INSERT INTO storage.buckets (id, name, public)","VALUES ('sanad-scans', 'sanad-scans', false);",'', 'COMMIT;','']
 (ROOT/'schema/postgresql.sql').write_text('\n'.join(out))
if __name__=='__main__':generate()
