"""Optional removal of long neutral printed rules at a crop boundary."""
import cv2,numpy as np

def without_border_rules(image):
 h,w=image.shape[:2]
 if h<12 or w<24:return image
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);b,g,r=cv2.split(image.astype(np.int16))
 blue=((b-r>12)&(b-g>6)&(r<245)).astype(np.uint8)
 neutral=(image.max(2).astype(np.int16)-image.min(2).astype(np.int16)<24)
 dark=((gray<min(195,np.percentile(gray,85)-30))&neutral&~blue.astype(bool)).astype(np.uint8)
 lines=cv2.HoughLinesP(dark,1,np.pi/180,max(10,round(w*.2)),minLineLength=max(24,w*.6),maxLineGap=max(4,w*.08))
 mask=np.zeros((h,w),np.uint8)
 if lines is None:return image
 for x1,y1,x2,y2 in lines.reshape(-1,4):
  if abs(y2-y1)>abs(x2-x1)*.2:continue
  if max(y1,y2)<h*.2 or min(y1,y2)>h*.8:
   cv2.line(mask,(int(x1),int(y1)),(int(x2),int(y2)),255,max(3,round(h*.07)))
 mask[cv2.dilate(blue,np.ones((3,3),np.uint8))>0]=0
 if not np.any(mask):return image
 return cv2.inpaint(image,mask,3,cv2.INPAINT_TELEA)
