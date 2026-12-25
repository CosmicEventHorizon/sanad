"""Android-parity separation of clearly separated lines in an OCR handwriting crop."""
import numpy as np
import cv2

def valley_ranges(rows,mask):
    """A few descender pixels may bridge two otherwise separated text lines."""
    threshold=max(2,float(np.max(rows))*.20);bands=[];start=None
    for y in range(len(rows)+1):
        active=y<len(rows) and rows[y]>=threshold
        if active and start is None:start=y
        if not active and start is not None:bands.append((start,y-1));start=None
    merged=[]
    for a,b in bands:
        if merged and a-merged[-1][1]-1<=2:merged[-1]=(merged[-1][0],b)
        else:merged.append((a,b))
    merged=[(a,b) for a,b in merged if b-a+1>=8 and sum(rows[a:b+1])>=sum(rows)*.25]
    if len(merged)!=2:return None
    overall=np.where(mask)[1]
    if len(overall)==0:return None
    span=max(1,int(np.ptp(overall)))
    for a,b in merged:
        xs=np.where(mask[a:b+1])[1]
        if len(xs)==0 or np.ptp(xs)<span*.6:return None
        # A thick printed rule is not a second line of handwriting.
        if np.count_nonzero(mask[a:b+1])/((b-a+1)*(np.ptp(xs)+1))>.65:return None
        n,_,components,_=cv2.connectedComponentsWithStats(mask[a:b+1].astype(np.uint8))
        if not any(s[cv2.CC_STAT_HEIGHT]>=(b-a+1)*.5 and s[cv2.CC_STAT_WIDTH]<=s[cv2.CC_STAT_HEIGHT]*8 and
                   s[cv2.CC_STAT_AREA]>=max(4,sum(rows[a:b+1])*.02) for s in components[1:n]):return None
    boundaries=[0]+[(merged[i-1][1]+merged[i][0])//2 for i in range(1,len(merged))]+[len(rows)]
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    total=max(1,int(mask.sum()))
    for boundary in boundaries[1:-1]:
        bridged=0
        for i in range(1,count):
            x,y,w,h,area=stats[i]
            if y>=boundary or y+h<=boundary:continue
            before=np.count_nonzero(labels[y:boundary,x:x+w]==i)
            if min(before,area-before)>=max(3,area*.05):bridged+=area
        if bridged>total*.12:return None
    return list(zip(boundaries,boundaries[1:]))

def split_text_lines(crop):
    b,g,r=crop.astype(np.int16).transpose(2,0,1)
    gray=.299*r+.587*g+.114*b
    paper=gray>=np.percentile(gray,85)
    blue=(b-r-np.median((b-r)[paper])>25)&(b-g-np.median((b-g)[paper])>12)
    mask=blue if blue.sum()>=20 else gray<min(170,np.percentile(gray,85)-35)
    rows=mask.sum(1);active=rows>=max(2,crop.shape[1]//150)
    bands=[];start=None
    for y in range(len(rows)+1):
        value=y<len(rows) and active[y]
        if value and start is None:start=y
        if not value and start is not None:bands.append((start,y-1));start=None
    substantial=[b-a+1 for a,b in bands if b-a+1>=4]
    if len(substantial)<2:
        ranges=valley_ranges(rows,mask)
        return [crop[a:b] for a,b in ranges] if ranges else [crop]
    gap=max(4,sorted(substantial)[len(substantial)//2]//2);merged=[]
    for a,b in bands:
        if merged and a-merged[-1][1]-1<=gap:merged[-1]=(merged[-1][0],b)
        else:merged.append((a,b))
    if not 2<=len(merged)<=4 or any(b-a+1<8 for a,b in merged):
        ranges=valley_ranges(rows,mask)
        return [crop[a:b] for a,b in ranges] if ranges else [crop]
    boundaries=[0]+[(merged[i-1][1]+merged[i][0])//2 for i in range(1,len(merged))]+[len(rows)]
    return [crop[a:b] for a,b in zip(boundaries,boundaries[1:])]
