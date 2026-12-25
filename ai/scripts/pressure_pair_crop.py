"""Split a visibly written pressure pair at a detached slash stroke.

No digit pattern or expected pressure value is used. Ambiguous geometry abstains.
"""
import cv2,numpy as np

def split_pressure_pair(image):
 h,w=image.shape[:2]
 if h<12 or w<35:return None
 b,g,r=cv2.split(image.astype(np.int16));blue=((b-r>30)&(b-g>15)&(r<230))
 if np.count_nonzero(blue)>=8:
  mask=((b-r>12)&(b-g>6)&(r<245)).astype(np.uint8)
 else:
  gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
  bg=cv2.GaussianBlur(gray,(0,0),max(3,min(h,w)*.12))
  mask=((bg.astype(np.int16)-gray>25)&(gray<190)).astype(np.uint8)
  mask[:max(1,round(h*.12))]=0;mask[-max(1,round(h*.12)):]=0
 n,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
 yy,xx=np.where(mask)
 if len(xx)<25:return None
 ink_h=yy.max()-yy.min()+1;ink_w=xx.max()-xx.min()+1;candidates=[]
 for i,(x,y,cw,ch,area) in enumerate(stats[1:],1):
  if area<5 or ch<ink_h*.5 or cw>ink_w*.24 or not .22*w<x+cw*.5<.78*w:continue
  sy,sx=np.where(labels==i);points=np.column_stack([sx,sy]).astype(float)
  vals,vectors=np.linalg.eigh(np.cov(points.T));v=vectors[:,-1]
  if v[0]<0:v=-v
  angle=np.degrees(np.arctan2(v[1],v[0]))
  if not -80<=angle<=-45 or vals[0]/max(vals[1],1)>.03:continue
  # Two separated groups must remain; a stroke inside a digit is not a delimiter.
  left=(xx<x-1);right=(xx>x+cw)
  if left.sum()<10 or right.sum()<10:continue
  if np.ptp(xx[left])<ink_w*.18 or np.ptp(xx[right])<ink_w*.12:continue
  candidates.append((i,x,cw))
 if len(candidates)!=1:return None
 delimiter,x,cw=candidates[0]
 center=x+cw*.5
 groups=[[],[]]
 for j,(gx,gy,gw,gh,ga) in enumerate(stats[1:],1):
  if j==delimiter or ga<max(5,h*w*.001):continue
  groups[int(gx+gw*.5>center)].append(j)
 if any(not g for g in groups):return None
 cleaned=image.copy();cleaned[labels==delimiter]=np.median(image.reshape(-1,3),axis=0).astype(np.uint8)
 result=[]
 for group in groups:
  selected=np.isin(labels,group);ys,xs=np.where(selected)
  if len(xs)<10:return None
  pad=max(3,round(h*.08));left=max(0,int(xs.min())-pad);right=min(w,int(xs.max())+1+pad)
  result.append(cleaned[:,left:right].copy())
 return tuple(result)
