"""Image-only word proposals inside an already assigned handwriting line."""
import cv2
import numpy as np
from robust_crop_processing import straighten_crop


def word_crops(image):
    image=straighten_crop(image)
    h,w=image.shape[:2]
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    background=np.percentile(gray,90,axis=0).astype(np.float32)[None,:]
    mask=((background-gray.astype(np.float32))>20).astype(np.uint8)*255
    horizontal=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((1,max(25,round(w*.35))),np.uint8))
    mask=cv2.subtract(mask,horizontal)
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    cleaned=np.zeros_like(mask)
    parts=[]
    for index,(x,y,bw,bh,area) in enumerate(stats[1:],1):
        if area<2 or (bw>bh*15 and bh<max(3,h*.1)): continue
        if y+bh<h*.16 or y>h*.84: continue
        cleaned[labels==index]=255
        parts.append((x,y,bw,bh))
    if not parts: return [('line',image)]
    glyph_height=max(y+bh for x,y,bw,bh in parts)-min(y for x,y,bw,bh in parts)
    occupied=np.flatnonzero(cleaned.sum(axis=0)>0)
    if not len(occupied): return [('line',image)]
    breaks=np.flatnonzero(np.diff(occupied)>max(2,glyph_height*.17))
    groups=np.split(occupied,breaks+1)
    result=[]
    for index,columns in enumerate(groups):
        x1,x2=int(columns[0]),int(columns[-1])+1
        ys=np.flatnonzero(cleaned[:,x1:x2].sum(axis=1)>0)
        if not len(ys): continue
        y1,y2=int(ys[0]),int(ys[-1])+1
        if x2-x1<max(2,glyph_height*.08): continue
        pad=max(3,round((y2-y1)*.25))
        crop=image[max(0,y1-pad):min(h,y2+pad),max(0,x1-pad):min(w,x2+pad)]
        result.append((f'word_{index}',crop))
    return result or [('line',image)]
