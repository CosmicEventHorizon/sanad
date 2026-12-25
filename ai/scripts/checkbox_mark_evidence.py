"""Interior stroke evidence prevents paper texture being classified as a tick."""
import cv2
import numpy as np


def evidence(crop):
    h,w=crop.shape[:2]
    if min(h,w)<6:return True
    image=cv2.GaussianBlur(crop,(3,3),.45)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    background=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    top,bottom=round(h*.25),round(h*.75);left,right=round(w*.25),round(w*.75)
    core=gray[top:bottom,left:right]
    delta=background[top:bottom,left:right].astype(float)-core
    b,g,r=cv2.split(image.astype(np.float32));chroma=b-(r+g)*.5
    paper=gray>=np.percentile(gray,85)
    blue=chroma[top:bottom,left:right]-np.median(chroma[paper])
    mask=((delta>20)|(blue>22)).astype(np.uint8)
    count,_,stats,_=cv2.connectedComponentsWithStats(mask)
    # Dust and paper compression can make a handful of dark pixels. A pen mark
    # must also span a meaningful part of the interior, independently of its colour.
    strokes=any(stats[i,cv2.CC_STAT_AREA]>=max(3,core.size*.018) and
                max(stats[i,cv2.CC_STAT_WIDTH]/core.shape[1],
                    stats[i,cv2.CC_STAT_HEIGHT]/core.shape[0])>=.45
                for i in range(1,count))
    filled=float(core.mean())<float(np.percentile(gray,90))*.65
    return bool(strokes or filled)

def colored_pen_evidence(crop):
    h,w=crop.shape[:2]
    if min(h,w)<6:return False
    image=cv2.GaussianBlur(crop,(3,3),.45).astype(np.float32)
    b,g,r=cv2.split(image);gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    chroma=b-(r+g)*.5;paper=gray>=np.percentile(gray,85)
    delta=chroma-np.median(chroma[paper])
    core=delta[round(h*.25):round(h*.75),round(w*.25):round(w*.75)]
    count,_,stats,_=cv2.connectedComponentsWithStats((core>22).astype(np.uint8))
    return any(stats[i,cv2.CC_STAT_AREA]>=max(5,core.size*.04) and
               max(stats[i,cv2.CC_STAT_WIDTH]/core.shape[1],stats[i,cv2.CC_STAT_HEIGHT]/core.shape[0])>=.45 for i in range(1,count))


def refine_probability(crop,probability):
    # Disagreement remains reviewable rather than turning into confident absence.
    if probability>=.5 and not evidence(crop):return .49
    if probability<.5 and colored_pen_evidence(crop):return .51
    return probability
def has_visible_pixels(image):
    """Uniform white warp padding supplies no checkbox-state evidence."""
    return bool(np.any(image<248))
