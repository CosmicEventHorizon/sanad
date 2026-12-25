#!/usr/bin/env python3
"""Rectify original annotated GNHK word/line polygons; retain source-disjoint splits."""
import concurrent.futures,collections,hashlib,json,os,shutil
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/production-completion';ARCH=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1';cv2.setNumThreads(1)
 directories=[RUN/'ocr_data'/name for name in ['french_mixed','french_numeric_mixed','numeric_digits_mixed']]
 manifests={d:[json.loads(l) for l in (d/'manifest.jsonl').read_text().splitlines()] for d in directories}
 sought={}
 for rows in manifests.values():
  for row in rows:
   path=Path(row['path'])
   if 'real-handwriting-words-v5' in row['path'] or 'real-handwriting-lines-v5' in row['path']:
    kind='real-handwriting-lines-v5' if 'real-handwriting-lines-v5' in row['path'] else 'real-handwriting-words-v5'
    sought[(kind,row['split'],path.name)]=str(path)
 annotations={}
 for kind in ['real-handwriting-words-v5','real-handwriting-lines-v5']:
  for line in (ARCH/kind/'manifest.jsonl').open():
   row=json.loads(line);key=(kind,row['split'],Path(row['path']).name)
   if key in sought:annotations[key]=row
 output=RUN/'gnhk_annotation_rectified';output.mkdir(exist_ok=False)
 def crop(item):
  key,old=item;kind,split,name=key;annotation=annotations.get(key)
  if annotation is None:return old,None,'missing_annotation'
  source=ARCH/kind/'images'/split/name
  assert source.stat().st_dev==ROOT.stat().st_dev
  image=cv2.imread(str(source));q=np.float32(annotation['glyph_polygon_in_crop'])
  if image is None or q.shape!=(4,2) or not cv2.isContourConvex(q):return old,None,'invalid_geometry'
  w=round((np.linalg.norm(q[1]-q[0])+np.linalg.norm(q[2]-q[3]))*.5);h=round((np.linalg.norm(q[3]-q[0])+np.linalg.norm(q[2]-q[1]))*.5)
  if min(w,h)<4 or max(w,h)>8192:return old,None,'invalid_dimensions'
  transform=cv2.getPerspectiveTransform(q,np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]))
  pixels=cv2.warpPerspective(image,transform,(w,h),borderValue=(255,255,255));pad=max(3,round(h*.15));pixels=cv2.copyMakeBorder(pixels,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=(255,255,255))
  destination=output/kind/split/name;destination.parent.mkdir(parents=True,exist_ok=True);cv2.imwrite(str(destination),pixels)
  return old,dict(path=str(destination),annotation_rectified=True,annotation_source=str(source),annotation_polygon=q.tolist(),annotation_transform=transform.tolist(),source_document=annotation.get('source_document'),source_label=annotation['text']),None
 mapping={};rejected=collections.Counter()
 with concurrent.futures.ThreadPoolExecutor(4) as pool:
  for i,(old,result,reason) in enumerate(pool.map(crop,sought.items())):
   if result:mapping[old]=result
   else:rejected[reason]+=1
   if i%1000==0:print(i,len(sought),flush=True)
 (output/'mapping.json').write_text(json.dumps(mapping,ensure_ascii=False))
 reports={}
 for directory,rows in manifests.items():
  manifest=directory/'manifest.jsonl';shutil.copy2(manifest,directory/'manifest_before_gnhk_annotation_repair.jsonl')
  kept=[];repaired=0;removed=0
  for row in rows:
   old=row['path']
   if 'real-handwriting-words-v5' in old or 'real-handwriting-lines-v5' in old:
    result=mapping.get(old)
    if result is None:removed+=1;continue
    assert row['text']==result['source_label'],(old,row['text'],result['source_label'])
    row.update(result);repaired+=1
   kept.append(row)
  manifest.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in kept))
  for split in ['train','val','test']:(directory/(split+'.txt')).write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in kept if r['split']==split))
  provenance=directory/'provenance.json';metadata=json.loads(provenance.read_text()) if provenance.exists() else {};metadata.update(gnhk_annotation_rectified=True,previous_manifest_sha256=hashlib.sha256((directory/'manifest_before_gnhk_annotation_repair.jsonl').read_bytes()).hexdigest(),drive_testdata_used=False)
  provenance.write_text(json.dumps(metadata,indent=2));reports[directory.name]=dict(repaired=repaired,removed=removed,retained=len(kept))
 report=dict(directories=reports,unique_repaired=len(mapping),rejected=dict(rejected),drive_testdata_used=False,source_images_unchanged=True,source_geometry_only=True)
 (output/'report.json').write_text(json.dumps(report,indent=2));print(report,flush=True)
if __name__=='__main__':main()
