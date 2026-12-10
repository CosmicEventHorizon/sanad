"""Refine a registered checkbox position using its printed template border."""
from __future__ import annotations

import cv2
import numpy as np


def checkbox_translation(source, template, corners, radius=18):
    """Return a local translation; never inspect a checkbox's expected state.

    The center is masked so a handwritten tick cannot determine alignment.
    Low-confidence/flat matches retain the registered position.
    """
    corners=np.asarray(corners,np.float32)
    width=max(4,round(float(np.linalg.norm(corners[1]-corners[0]))))
    height=max(4,round(float(np.linalg.norm(corners[3]-corners[0]))))
    center=tuple(map(float,corners.mean(axis=0)))
    margin=7
    patch_size=(width+2*margin,height+2*margin)
    reference=cv2.getRectSubPix(template,patch_size,center)
    search=cv2.getRectSubPix(source,(patch_size[0]+2*radius,patch_size[1]+2*radius),center)
    def edges(image):
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY).astype(np.float32)
        gray=cv2.GaussianBlur(gray,(3,3),.6)
        return cv2.magnitude(cv2.Sobel(gray,cv2.CV_32F,1,0),cv2.Sobel(gray,cv2.CV_32F,0,1))
    reference=edges(reference); search=edges(search)
    mask=np.ones(reference.shape,np.uint8)
    x1,x2=margin+round(width*.22),margin+round(width*.78)
    y1,y2=margin+round(height*.22),margin+round(height*.78)
    mask[y1:y2,x1:x2]=0
    if float(np.sum(reference*mask))<10: return (0.,0.),0.
    scores=cv2.matchTemplate(search,reference,cv2.TM_CCORR_NORMED,mask=mask)
    scores=np.nan_to_num(scores,nan=0.,posinf=0.,neginf=0.)
    yy,xx=np.mgrid[:scores.shape[0],:scores.shape[1]]
    penalized=scores-.0004*((xx-radius)**2+(yy-radius)**2)
    y,x=np.unravel_index(int(penalized.argmax()),scores.shape)
    confidence=float(scores[y,x])
    if confidence<.45 or penalized[y,x]<penalized[radius,radius]+.015:
        return (0.,0.),confidence
    return (float(x-radius),float(y-radius)),confidence
