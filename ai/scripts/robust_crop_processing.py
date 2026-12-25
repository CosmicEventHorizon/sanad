#!/usr/bin/env python3
"""Camera degradations and conservative, non-generative OCR crop preprocessing."""
from __future__ import annotations

import cv2
import numpy as np


def recolor_handwriting(image: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Training-only paper/pen variation, preserving source stroke opacity."""
    pixels=image.astype(np.float32)
    if np.median(np.max(pixels,axis=2)-np.min(pixels,axis=2))>8:return image
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY).astype(np.float32)
    paper=float(np.percentile(gray,90));ink=float(np.percentile(gray,1))
    if paper<120 or paper-ink<20:return image
    opacity=np.clip((paper-gray)/max(60.,paper-ink),0.,1.)
    papers=np.float32([[247,247,247],[230,210,245],[235,225,250],[235,244,249]])
    background=np.clip(papers[int(rng.integers(len(papers)))]+rng.uniform(-8,8,3),0,255)
    if rng.random()<.6:pen=np.float32([rng.uniform(135,195),rng.uniform(25,105),rng.uniform(10,85)])
    else:pen=np.full(3,rng.uniform(15,95),np.float32)
    layer=np.broadcast_to(background,image.shape).copy()
    if rng.random()<.2:
        y=int(rng.uniform(.8,1.05)*image.shape[0])
        cv2.line(layer,(0,y),(image.shape[1]-1,y),tuple(float(v) for v in np.full(3,rng.uniform(65,145))),int(rng.integers(1,3)))
    return np.clip(layer*(1-opacity[:,:,None])+pen*opacity[:,:,None],0,255).astype(np.uint8)


def rotate_expanded(image: np.ndarray, angle: float, return_matrix: bool = False):
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    cosine, sine = abs(matrix[0, 0]), abs(matrix[0, 1])
    nw, nh = int(np.ceil(w * cosine + h * sine)), int(np.ceil(h * cosine + w * sine))
    matrix[:, 2] += np.array([(nw - w) / 2, (nh - h) / 2])
    result=cv2.warpAffine(image, matrix, (nw, nh), borderValue=(255, 255, 255))
    return (result,np.vstack([matrix,[0.,0.,1.]])) if return_matrix else result


def augment_crop(image: np.ndarray, rng: np.random.Generator, severity: float = 1., return_transform: bool = False):
    """Keep the complete label visible; quarter turns belong to page orientation."""
    image = image.copy()
    h, w = image.shape[:2]
    pad = max(4, round(h * rng.uniform(.08, .38)))
    image = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255,255,255))
    transform=np.float64([[1,0,pad],[0,1,pad],[0,0,1]])
    if rng.random() < .8:
        image,rotation = rotate_expanded(image, float(rng.uniform(-6, 6) * severity),return_matrix=True)
        transform=rotation@transform
    h, w = image.shape[:2]
    if rng.random() < .65:
        corners = np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]])
        # Inset corners preserve all ink while changing perspective.
        inset = min(h * .14 * severity, h * .23)
        target = corners + np.float32([[rng.uniform(0,inset),rng.uniform(0,inset)],
                                      [-rng.uniform(0,inset),rng.uniform(0,inset)],
                                      [-rng.uniform(0,inset),-rng.uniform(0,inset)],
                                      [rng.uniform(0,inset),-rng.uniform(0,inset)]])
        perspective=cv2.getPerspectiveTransform(corners,target)
        image = cv2.warpPerspective(image,perspective,(w,h),borderValue=(255,255,255))
        transform=perspective@transform
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    illumination = np.ones((h,w), np.float32) * rng.uniform(.8,1.12)
    illumination += (xx / max(w,1) - .5) * rng.uniform(-.4,.4) * severity
    if rng.random() < .75:
        cx, cy = rng.uniform(0,w), rng.uniform(0,h)
        shadow = np.exp(-((xx-cx)/max(w*.5,1))**2-((yy-cy)/max(h*.9,1))**2)
        illumination *= 1 - shadow * rng.uniform(.12,.45) * min(severity,1.4)
    image = np.clip(image.astype(np.float32)*illumination[:,:,None]*rng.uniform(.92,1.08,3),0,255).astype(np.uint8)
    if rng.random() < .5:
        scale = float(rng.uniform(.48,.9)) if severity <= 1 else float(rng.uniform(.35,.65))
        small = cv2.resize(image,(max(16,round(w*scale)),max(10,round(h*scale))),interpolation=cv2.INTER_AREA)
        image = cv2.resize(small,(w,h),interpolation=cv2.INTER_LINEAR)
    if rng.random() < .3:
        kernel = np.zeros((3,3),np.float32)
        kernel[1,:] = 1/3
        image = cv2.filter2D(image,-1,kernel)
    if rng.random() < .35:
        image = cv2.GaussianBlur(image,(3,3),float(rng.uniform(.3,.8)*severity))
    noise = rng.normal(0,rng.uniform(0,3.5)*severity,image.shape)
    image = np.clip(image.astype(np.float32)+noise,0,255).astype(np.uint8)
    ok, encoded = cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,int(rng.integers(48,94))])
    result=cv2.imdecode(encoded,cv2.IMREAD_COLOR) if ok else image
    return (result,transform) if return_transform else result


def normalize_crop(image: np.ndarray) -> np.ndarray:
    """Flatten low-frequency illumination without erasing thin handwriting."""
    lab = cv2.cvtColor(image,cv2.COLOR_BGR2LAB)
    light = lab[:,:,0]
    background = cv2.GaussianBlur(light,(0,0),max(6.,image.shape[0]/3))
    lab[:,:,0] = cv2.divide(light,np.maximum(background,1),scale=240)
    return cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)


def tight_crop(image: np.ndarray) -> np.ndarray:
    """Remove empty field whitespace; prefer chromatic ink where available.

    Black handwriting falls back to local contrast. Long printed rules are
    excluded only for estimating bounds, never painted out of the OCR image.
    """
    h,w = image.shape[:2]
    if h < 8 or w < 8:
        return image
    b,g,r = cv2.split(image.astype(np.int16))
    blue = ((b-r)>22)&((b-g)>9)&(r<195)
    if np.count_nonzero(blue) > max(12,h*w*.0015):
        mask = blue.astype(np.uint8)*255
    else:
        gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        background = cv2.GaussianBlur(gray,(0,0),max(5.,h/4))
        mask = ((background.astype(np.int16)-gray)>25).astype(np.uint8)*255
    long_lines = cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((1,max(25,round(w*.35))),np.uint8))
    mask = cv2.subtract(mask,long_lines)
    count,labels,stats,_ = cv2.connectedComponentsWithStats(mask,8)
    parts=[]
    for index in range(1,count):
        x,y,bw,bh,area=stats[index]
        if area >= max(2,h*w*.00002) and bh >= max(2,h*.06) and bw < w*.9:
            parts.append((x,y,x+bw,y+bh))
    if not parts:
        return image
    x1,y1,x2,y2=np.array(parts).min(axis=0)[:2].tolist()+np.array(parts).max(axis=0)[2:].tolist()
    ink_h=y2-y1
    pad=max(3,round(ink_h*.22))
    cropped=image[max(0,y1-pad):min(h,y2+pad),max(0,x1-pad):min(w,x2+pad)]
    # Avoid trusting a single speck as the whole handwritten line.
    return cropped if cropped.shape[1] >= min(w*.12,ink_h) else image


def preprocess_crop(image: np.ndarray, mode: str) -> np.ndarray:
    if mode in {'raw','none'}:
        return image
    if mode == 'tight':
        return tight_crop(image)
    if mode == 'normalized_tight':
        return tight_crop(normalize_crop(image))
    if mode in {'canonical','canonical_deskew'}:
        return canonical_crop(image,deskew=mode=='canonical_deskew')
    if mode in {'deskew','deskew_tight'}:
        straight = straighten_crop(image)
        return tight_crop(straight) if mode=='deskew_tight' else straight
    if mode=='protected_deskew':
        return straighten_crop(image,protect_center=.8)
    if mode=='detector_deskew':
        return straighten_crop(image,protect_center=.6)
    if mode=='body_deskew':
        return normalize_line_body(straighten_crop(image,protect_center=.8))
    if mode=='body_normalized':
        return normalize_line_body(straighten_crop(image,protect_center=.6),preserve_body_aspect=True)
    if mode=='body_only':
        return normalize_line_body(image,preserve_body_aspect=True)
    raise ValueError(mode)


def normalize_line_body(image: np.ndarray, preserve_body_aspect: bool = False) -> np.ndarray:
    """Experimental three-zone x-height normalization without deleting pixels.

    Dense writing rows receive more output height; sparse ascenders/descenders
    are compressed with a monotone map covering the entire source image.
    """
    h,w=image.shape[:2]
    if h<12 or w<h*2: return image
    smooth=cv2.GaussianBlur(image,(3,3),.6).astype(np.int16)
    b,g,r=cv2.split(smooth)
    blue=((b-r)>30)&((b-g)>12)&(r<190)
    if np.count_nonzero(blue)>max(25,h*w*.002): mask=blue.astype(np.uint8)
    else:
        gray=cv2.cvtColor(normalize_crop(image),cv2.COLOR_BGR2GRAY)
        background=cv2.GaussianBlur(gray,(0,0),max(4.,h/5))
        mask=((background.astype(np.int16)-gray>18)&(gray<225)).astype(np.uint8)
    rules=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((1,max(25,w//3)),np.uint8))
    mask=cv2.subtract(mask,rules)
    margin=min(w//5,max(0,round(h*.2)))
    if margin: mask[:,:margin]=0; mask[:,w-margin:]=0
    profile=mask.sum(axis=1).astype(np.float32)
    profile=cv2.GaussianBlur(profile[:,None],(1,0),1.,sigmaY=max(.8,h*.02)).ravel()
    start,end=max(1,round(h*.15)),min(h-1,round(h*.85))
    if end<=start or profile.max()<2: return image
    peak=start+int(profile[start:end].argmax())
    active=(profile>=profile[peak]*.35).astype(np.uint8)
    active=cv2.morphologyEx(active[:,None],cv2.MORPH_CLOSE,np.ones((3,1),np.uint8)).ravel()
    top,bottom=peak,peak+1
    while top>0 and active[top-1]: top-=1
    while bottom<h and active[bottom]: bottom+=1
    half=max(2,round(h*.06)); top=min(top,peak-half); bottom=max(bottom,peak+half)
    top=max(1,top); bottom=min(h-2,bottom)
    if bottom<=top or bottom-top>h*.65: return image
    source_y=np.interp(np.arange(h,dtype=np.float32),[0,h*.25,h*.85,h-1],[0,top,bottom,h-1]).astype(np.float32)
    map_x=np.broadcast_to(np.arange(w,dtype=np.float32)[None,:],(h,w)).copy()
    map_y=np.broadcast_to(source_y[:,None],(h,w)).copy()
    result=cv2.remap(image,map_x,map_y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
    if preserve_body_aspect:
        factor=float(np.clip(.6*h/max(1,bottom-top),.5,4.))
        output_width=min(4096,max(8,round(w*factor)))
        result=cv2.resize(result,(output_width,h),interpolation=cv2.INTER_LINEAR)
    return result


def canonical_crop(image: np.ndarray, deskew: bool = False) -> np.ndarray:
    """Normalize ink contrast and margins without recognizing or redrawing text.

    Blue ink can be separated from pink form stock and black printed rules.
    Neutral ink uses illumination-normalized grayscale instead. All output
    strokes come from source pixels; no vocabulary or field value is used.
    """
    h,w=image.shape[:2]
    if min(h,w)<4: return image
    b,g,r=cv2.split(image.astype(np.float32))
    blue=np.clip((b-(r+g)*.5-5)*4,0,255)
    blue_mask=(blue>32)&(b-r>6)&(b-g>3)
    fraction=np.count_nonzero(blue_mask)/max(1,h*w)
    if np.count_nonzero(blue_mask)>=16 and .002<fraction<.4:
        ink=blue.astype(np.uint8)
        gray=255-ink
    else:
        gray=cv2.cvtColor(normalize_crop(image),cv2.COLOR_BGR2GRAY)
        ink=255-gray
    if deskew and w>h*2:
        # Optimize the ink projection, not printed page-rule angles. Work on a
        # small mask; rotate the original-resolution grayscale image only once.
        scale=min(1.,512/w)
        small=cv2.resize(ink,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
        def concentration(angle):
            rotated=rotate_expanded(cv2.cvtColor(255-small,cv2.COLOR_GRAY2BGR),angle)
            signal=255-rotated[:,:,0].astype(np.float32)
            profile=signal.sum(axis=1)
            return float(np.sum(profile**2)/max(1.,profile.sum()**2))
        angles=np.arange(-12,12.01,1.)
        scores=[concentration(float(a)) for a in angles]
        angle=float(angles[int(np.argmax(scores))])
        candidates=np.arange(angle-.75,angle+.76,.25)
        angle=float(max(candidates,key=concentration))
        if abs(angle)>.25:
            gray=rotate_expanded(cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR),angle)[:,:,0]
    bounds_mask=(gray<215).astype(np.uint8)*255
    lines=cv2.morphologyEx(bounds_mask,cv2.MORPH_OPEN,np.ones((1,max(25,round(gray.shape[1]*.4))),np.uint8))
    bounds_mask=cv2.subtract(bounds_mask,lines)
    count,_,stats,_=cv2.connectedComponentsWithStats(bounds_mask,8)
    parts=[(x,y,x+bw,y+bh) for x,y,bw,bh,area in stats[1:] if area>=2 and bw<gray.shape[1]*.95]
    if parts:
        coords=np.asarray(parts)
        x1,y1=coords[:,:2].min(axis=0)
        x2,y2=coords[:,2:].max(axis=0)
        pad=max(3,round((y2-y1)*.25))
        gray=gray[max(0,y1-pad):min(gray.shape[0],y2+pad),max(0,x1-pad):min(gray.shape[1],x2+pad)]
    return cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)


def straighten_crop(image: np.ndarray, return_transform: bool = False, protect_center: float = 0.):
    """Correct residual line tilt before resizing a long crop down to 48 pixels."""
    h,w=image.shape[:2]
    transform=np.eye(3)
    def finish(result,matrix=None):
        return (result,transform if matrix is None else matrix) if return_transform else result
    if w<32 or h<10:
        return finish(image)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    edges=cv2.Canny(gray,40,120)
    lines=cv2.HoughLinesP(edges,1,np.pi/180,25,minLineLength=max(25,w*.25),maxLineGap=15)
    angles=[]
    if lines is not None:
        for x1,y1,x2,y2 in lines.reshape(-1,4):
            angle=np.degrees(np.arctan2(y2-y1,x2-x1))
            if abs(angle)<=15:
                angles.append((angle,np.hypot(x2-x1,y2-y1)))
    if angles:
        angle=float(np.average([a for a,_ in angles],weights=[weight for _,weight in angles]))
    else:
        b,g,r=cv2.split(image.astype(np.int16))
        mask=(((b-r)>22)&((b-g)>9)&(r<195)).astype(np.uint8)
        ys,xs=np.nonzero(mask)
        if len(xs)<20 or np.ptp(xs)<w*.15:
            return finish(image)
        rectangle=cv2.minAreaRect(np.float32(np.column_stack([xs,ys])))
        corners=cv2.boxPoints(rectangle)
        vectors=np.roll(corners,-1,axis=0)-corners
        vx,vy=vectors[np.linalg.norm(vectors,axis=1).argmax()]
        angle=float(np.degrees(np.arctan2(vy,vx)))
        angle=(angle+90)%180-90
        if abs(angle)>15:
            return finish(image)
    if abs(angle)>.25:
        straight,transform=rotate_expanded(image,angle,return_matrix=True)
    else: straight=image
    b,g,r=cv2.split(straight.astype(np.int16))
    ink=((b-r)>22)&((b-g)>9)&(r<195)
    # Colored notebook rules can satisfy the blue-pen test. They must not
    # become the only bounds signal and trim away neutral/faint handwriting.
    kernel=np.ones((1,max(25,straight.shape[1]//3)),np.uint8)
    lines=cv2.morphologyEx(ink.astype(np.uint8),cv2.MORPH_OPEN,kernel)
    ink&=lines==0
    if np.count_nonzero(ink)<20:
        normalized=normalize_crop(straight)
        gray=cv2.cvtColor(normalized,cv2.COLOR_BGR2GRAY)
        ink=gray<150
        # Suppress long rules in the bounds mask only.
        lines=cv2.morphologyEx(ink.astype(np.uint8),cv2.MORPH_OPEN,kernel)
        ink&=lines==0
    count=ink.sum(axis=1)
    rows=np.flatnonzero(count>max(1,straight.shape[1]*.001))
    if len(rows)<3:
        return finish(straight)
    top,bottom=int(rows.min()),int(rows.max())+1
    if bottom-top<max(6,straight.shape[0]*.1):
        return finish(straight)
    pad=max(4,round((bottom-top)*.45))
    # Keep the horizontal field context and all ink; only remove vertical padding.
    start=max(0,top-pad); end=min(straight.shape[0],bottom+pad)
    if protect_center:
        # The detector crop already contains the handwriting. A color/contrast
        # mask must not override its central writing region with a paper rule.
        # Transform the protected region along with the expanded rotation.
        radians=np.deg2rad(angle if abs(angle)>.25 else 0.)
        radius=abs(np.sin(radians))*w/2+abs(np.cos(radians))*h*protect_center/2
        protected_top=max(0,int(np.floor(straight.shape[0]/2-radius)))
        protected_bottom=min(straight.shape[0],int(np.ceil(straight.shape[0]/2+radius)))
        start=min(start,protected_top); end=max(end,protected_bottom)
    return finish(straight[start:end],np.float64([[1,0,0],[0,1,-start],[0,0,1]])@transform)
