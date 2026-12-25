"""Conservative stroke evidence for rejecting empty paper/rule detections."""
import cv2,numpy as np

def has_ink(image):
 h,w=image.shape[:2]
 if min(h,w)<3:return False
 b,g,r=cv2.split(image.astype(np.int16))
 if np.count_nonzero((b-r>30)&(b-g>15)&(r<230))>=max(3,h*w*.0002):return True
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
 threshold=min(190.,float(np.percentile(gray,85))-20.)
 # Dense printed shading needs stronger local evidence than light paper noise.
 # Keep the blue-ink path above unchanged, including faint blue writing.
 interior=gray[round(h*.12):max(round(h*.12)+1,round(h*.88)),round(w*.08):max(round(w*.08)+1,round(w*.92))]
 mask=(gray<threshold).astype(np.uint8)
 q25,q75,q90=np.percentile(interior,[25,75,90])
 chroma=np.median(image.max(axis=2).astype(np.int16)-image.min(axis=2).astype(np.int16))
 shaded=q90<180 and q75-q25<20 and chroma<18
 if shaded:
  size=max(7,min(15,round(min(h,w)*.2)))|1
  background=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,np.ones((size,size),np.uint8))
  contrast=background.astype(np.int16)-gray.astype(np.int16)
  mask &= (contrast>35).astype(np.uint8)
 # Slanted/blurred dotted rules can contain letter-sized connected blobs.
 # Remove their long border alignment only in the evidence mask, not OCR pixels.
 lines=cv2.HoughLinesP(mask,1,np.pi/180,max(8,round(w*.1)),minLineLength=max(24,w*.6),maxLineGap=max(4,w*.1))
 if lines is not None:
  for x1,y1,x2,y2 in lines.reshape(-1,4):
   if abs(y2-y1)>abs(x2-x1)*.22:continue
   if min(y1,y2)>h*.65 or max(y1,y2)<h*.35:
    cv2.line(mask,(int(x1),int(y1)),(int(x2),int(y2)),0,max(5,round(h*.18)))
 count,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
 for x,y,cw,ch,area in stats[1:]:
  if area<max(6,h*w*.0002):continue
  if ch>=max(4,min(8,h*.16)):return True
  if cw>=8 and cw<.7*w and .3*h<y+ch*.5<.7*h:return True
 return False
