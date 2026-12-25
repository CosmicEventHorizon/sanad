"""Training-source annotation geometry. Never used on production/Drive photos."""
import json
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[2]
ARCH=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')

def rectify_annotation(image,quad):
 q=np.float32(quad)
 if q.shape!=(4,2) or not cv2.isContourConvex(q):raise ValueError('Invalid annotated polygon')
 w=round((np.linalg.norm(q[1]-q[0])+np.linalg.norm(q[2]-q[3]))*.5);h=round((np.linalg.norm(q[3]-q[0])+np.linalg.norm(q[2]-q[1]))*.5)
 if min(w,h)<4 or max(w,h)>8192:raise ValueError('Invalid annotated dimensions')
 matrix=cv2.getPerspectiveTransform(q,np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]))
 pixels=cv2.warpPerspective(image,matrix,(w,h),borderValue=(255,255,255));pad=max(3,round(h*.15))
 return cv2.copyMakeBorder(pixels,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=(255,255,255)),matrix

class GnhkAnnotationCrops:
 def __init__(self):
  self.output=ROOT/'ai/runs/production-completion/gnhk_annotation_rectified';self.output.mkdir(parents=True,exist_ok=True)
  self.path=self.output/'mapping.json';self.mapping=json.loads(self.path.read_text()) if self.path.exists() else {};self.annotations={}
 def repair(self,row):
  if row.get('annotation_rectified'):return row
  kind=next((k for k in ['real-handwriting-words-v5','real-handwriting-lines-v5'] if k in row['path']),None)
  if kind is None:return row
  source=ARCH/kind/'images'/row['split']/Path(row['path']).name
  assert source.stat().st_dev==ROOT.stat().st_dev
  key=str(source)
  if key not in self.mapping:
   if kind not in self.annotations:
    self.annotations[kind]={}
    for line in (ARCH/kind/'manifest.jsonl').open():
     a=json.loads(line);self.annotations[kind][(a['split'],Path(a['path']).name)]=a
   a=self.annotations[kind][(row['split'],source.name)];assert a['text'].strip()==row['text']
   image=cv2.imread(str(source));assert image is not None
   pixels,matrix=rectify_annotation(image,a['glyph_polygon_in_crop']);destination=self.output/kind/row['split']/source.name;destination.parent.mkdir(parents=True,exist_ok=True);cv2.imwrite(str(destination),pixels)
   self.mapping[key]=dict(path=str(destination),annotation_rectified=True,annotation_source=key,annotation_polygon=a['glyph_polygon_in_crop'],annotation_transform=matrix.tolist(),source_document=a.get('source_document'),source_label=a['text'].strip())
  result=self.mapping[key];assert result['source_label']==row['text']
  return dict(row,**result)
 def flush(self):self.path.write_text(json.dumps(self.mapping,ensure_ascii=False))
