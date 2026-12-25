#!/usr/bin/env python3
"""Mix independently split real French words with existing OCR training sources."""
import collections,hashlib,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/production-completion'
def order(rows):return sorted(rows,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())
def write(name,rows,provenance):
 from gnhk_annotation_crops import GnhkAnnotationCrops
 mapper=GnhkAnnotationCrops();rows=[mapper.repair(r) for r in rows];mapper.flush()
 out=RUN/'ocr_data'/name;out.mkdir(exist_ok=False)
 groups={s:{r['group'] for r in rows if r['split']==s} for s in ['train','val','test']}
 assert not groups['train']&groups['val'] and not groups['train']&groups['test'] and not groups['val']&groups['test']
 with (out/'manifest.jsonl').open('w') as f:
  for row in rows:f.write(json.dumps(row,ensure_ascii=False)+'\n')
 for split in ['train','val','test']:
  selected=order([r for r in rows if r['split']==split])
  (out/(split+'.txt')).write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in selected))
 counts={s:dict(collections.Counter(r['kind'] for r in rows if r['split']==s)) for s in ['train','val','test']}
 (out/'provenance.json').write_text(json.dumps(dict(**provenance,counts=counts,groups_disjoint=True,drive_testdata_used=False),indent=2));print(name,json.dumps(counts),flush=True)
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 source=RUN/'rimes/crops';provenance=json.loads((source/'provenance.json').read_text());assert provenance['official_splits_preserved'] and not provenance['drive_testdata_used']
 confirmation=json.loads((source/'word_confirmation.json').read_text())
 french=[json.loads(l) for l in (source/'reviewed_manifest.jsonl').read_text().splitlines()]
 assert all(r['isolated_gold_word_confirmed'] for r in french)
 legacy=[json.loads(l) for l in (RUN/'ocr_data/latin/manifest.jsonl').read_text().splitlines()]
 # Exclude the entire legacy line-crop source: inspection showed adjacent lines
 # in crops labelled as one line. Keep its untouched historical reports.
 legacy=[r for r in legacy if 'real-handwriting-lines' not in r['path']]
 rows=[];frequency=collections.Counter()
 for row in order([r for r in french if r['split']=='train' and r['task']=='text']):
  key=row['text'].casefold()
  if frequency[key]>=200:continue
  frequency[key]+=1;rows.append(row)
  if len(rows)>=40000:break
 for kind,maximum in [('real',0),('organizer',10000),('french',5000),('generated_numeric',5000)]:rows+=order([r for r in legacy if r['split']=='train' and r['kind']==kind])[:maximum]
 rows += [r for r in legacy if r['split']!='train']+[r for r in french if r['split']!='train' and r['task']=='text']
 write('french_mixed',rows,dict(rimes=provenance,crop_confirmation=confirmation,frequency_cap_per_training_word=200,legacy_line_crops_excluded=True,gnhk_training_excluded=True,isolated_crops_confirmed=True))
 write('french_clean_training',[r for r in rows if not(r['split']=='train' and r['kind']=='real')],dict(rimes=provenance,isolated_crops_confirmed=True,gnhk_training_excluded=True))
 numeric=[json.loads(l) for l in (RUN/'ocr_data/numeric/manifest.jsonl').read_text().splitlines()]
 clean=[]
 for row in french:
  if row['task']!='numbers':continue
  start,end=row['character_range'];text=row['source_line_text']
  if (start==0 or text[start-1].isspace()) and (end==len(text) or text[end].isspace()):clean.append(row)
 numeric += [r for r in clean for _ in range(4 if r['split']=='train' else 1)]
 # Keep uncertain older GNHK geometry as controls, rather than training targets.
 numeric=[r for r in numeric if not(r['split']=='train' and r['kind']=='real')]
 write('french_numeric_mixed',numeric,dict(rimes=provenance,crop_confirmation=confirmation,new_material='Gold-confirmed whole numeric tokens',new_unique_by_split=dict(collections.Counter(r['split'] for r in clean)),new_training_weight=4,subword_spans_excluded=True,isolated_crops_confirmed=True))
if __name__=='__main__':main()
