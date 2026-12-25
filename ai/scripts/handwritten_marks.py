"""High-precision recognition of isolated pen marks, independent of field values."""
import math
import cv2
import numpy as np

def cross2(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]

def stroke_endpoints(mask):
    """Zhang–Suen skeleton topology distinguishes a Y/T from a four-arm cross."""
    image=(mask>0).astype(np.uint8)
    for _ in range(64):
        changed=False
        for phase in (0,1):
            p=[np.roll(image,shift,axis) for shift,axis in [(1,0),(1,1),(-1,0),(-1,1)]]
            north,east,south,west=p[0],p[3],p[2],p[1]
            ring=[north,np.roll(north,-1,1),east,np.roll(south,-1,1),south,np.roll(south,1,1),west,np.roll(north,1,1)]
            count=sum(ring);transitions=sum((ring[i]==0)&(ring[(i+1)%8]==1) for i in range(8))
            first=north*east*(south if phase==0 else west)
            second=(east if phase==0 else north)*south*west
            remove=(image==1)&(count>=2)&(count<=6)&(transitions==1)&(first==0)&(second==0)
            if np.any(remove):image[remove]=0;changed=True
        if not changed:break
    neighbors=sum(np.roll(np.roll(image,dy,0),dx,1) for dy,dx in [(-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1)])
    endpoints=((image==1)&(neighbors==1)).astype(np.uint8)
    # Nearest-neighbour resizing can split one diagonal tip into two adjacent
    # skeleton tips. Count endpoint clusters, not those rasterization pixels.
    return cv2.connectedComponents(cv2.dilate(endpoints,np.ones((9,9),np.uint8)))[0]-1

def recognize_mark(image):
    result=_recognize_mark(image,64)
    if result is not None:return result
    # Skeleton topology can change by one pixel when a camera stroke is
    # resampled. Accept a recovery only when two independent grids agree.
    smaller=_recognize_mark(image,56)
    if smaller is None:return None
    larger=_recognize_mark(image,72)
    if larger is None or smaller[0]!=larger[0]:return None
    return smaller[0],min(.9,smaller[1],larger[1])

def _recognize_mark(image,target_size):
    h,w=image.shape[:2]
    if min(h,w)<4:return None
    b,g,r=cv2.split(image.astype(np.int16))
    blue=((b-r>30)&(b-g>15)&(r<230));colored=np.count_nonzero(blue)>=3
    if colored:
        mask=((b-r>12)&(b-g>6)&(r<245)).astype(np.uint8)*255
    else:
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        background=cv2.GaussianBlur(gray,(0,0),max(3,min(h,w)*.12))
        mask=((background.astype(np.int16)-gray>25)&(gray<190)).astype(np.uint8)*255
        margin=max(1,round(h*.14));mask[:margin]=0;mask[-margin:]=0
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    seeds=np.bincount(labels.ravel(),weights=blue.ravel(),minlength=count) if colored else None
    good=np.zeros(mask.shape,np.uint8)
    components=0
    for i in range(1,count):
        if stats[i,cv2.CC_STAT_AREA]>=max(3,h*w*.0003) and (not colored or seeds[i]>=2):
            good[labels==i]=255;components+=1
    yy,xx=np.where(good)
    if len(xx)<10 or components>4:return None
    # A few highly coloured pixels can belong to just one letter in a word.
    # Require the proposed mark to explain the remaining visible foreground,
    # excluding long rules at crop edges. Otherwise defer to text recognition.
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    foreground=(gray<min(220,float(np.percentile(gray,85))-18)).astype(np.uint8)
    rules=cv2.morphologyEx(foreground,cv2.MORPH_OPEN,np.ones((1,max(12,round(w*.6))),np.uint8))
    rules[round(h*.15):round(h*.85)]=0
    foreground=cv2.subtract(foreground,cv2.dilate(rules,np.ones((3,1),np.uint8)))
    explained=cv2.dilate(good,np.ones((3,3),np.uint8))>0
    if np.count_nonzero((foreground>0)&~explained)>max(8,np.count_nonzero(foreground)*.2):return None
    left,right=xx.min(),xx.max();top,bottom=yy.min(),yy.max()
    bw,bh=right-left+1,bottom-top+1
    if bw/max(bh,1)>1.6:
        points=np.column_stack([xx,yy]).astype(np.float32)
        covariance=np.cov(points.T);eigen,vectors=np.linalg.eigh(covariance)
        direction=vectors[:,-1]
        # Use stroke orientation rather than axis-aligned height: a slanted
        # dash naturally has a taller bounding box without becoming a letter.
        residual=np.abs((points-points.mean(0))@vectors[:,0])
        corridor=np.mean(residual<=max(2.5,bw*.03))
        if eigen[0]/max(eigen[1],1)<.035 and abs(direction[1])<.5 and corridor>=.95:return '-',.96
    if not .35<=bw/max(bh,1)<=2.4:return None
    target=cv2.copyMakeBorder(good[top:bottom+1,left:right+1],3,3,3,3,cv2.BORDER_CONSTANT)
    scale=target_size/max(target.shape);target=cv2.resize(target,None,fx=scale,fy=scale,interpolation=cv2.INTER_NEAREST)
    contours,hierarchy=cv2.findContours(target,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is not None and any(h[3]>=0 and cv2.contourArea(c)>max(3,target.size*.003) for c,h in zip(contours,hierarchy[0])):return None
    endpoints=stroke_endpoints(target)
    points=np.column_stack(np.where(target>0)[::-1]).astype(float)
    lines=cv2.HoughLinesP(target,1,np.pi/180,threshold=8,minLineLength=max(target.shape)*.22,maxLineGap=5)
    if lines is None:return None
    lines=lines.reshape(-1,4)[:24].astype(float);candidates=[]
    for i,a in enumerate(lines):
        u=a[2:]-a[:2];norm=np.linalg.norm(u)
        if norm<1:continue
        angle_a=math.atan2(u[1],u[0])
        da=np.abs(cross2(u,points-a[:2])/norm)
        for other in lines[i+1:]:
            v=other[2:]-other[:2];nv=np.linalg.norm(v)
            if nv<1:continue
            cross=float(cross2(u,v))
            if abs(cross)/(norm*nv)<.65:continue
            intersection=a[:2]+u*(float(cross2(other[:2]-a[:2],v))/cross)
            ih,iw=target.shape
            if not .15*iw<intersection[0]<.85*iw or not .15*ih<intersection[1]<.92*ih:continue
            db=np.abs(cross2(v,points-other[:2])/nv)
            coverage=float(np.mean(np.minimum(da,db)<max(2.,min(iw,ih)*.09)))
            # Cross arms can bow slightly. Four separate endpoints and ink in
            # every quadrant still distinguish them from letters and ticks.
            if coverage<.83:continue
            angle_b=math.atan2(v[1],v[0])
            def axis(angle):return abs(math.sin(2*angle))
            if axis(angle_a)+axis(angle_b)<1.2:
                # Curved f/t hooks can leave four raster skeleton tips. A plus
                # needs nearly all ink on its two straight axes.
                if endpoints==4 and coverage>=.94 and .25*ih<intersection[1]<.75*ih:candidates.append((coverage,'+'))
            else:
                # A cross has ink on all four sides of its intersection. A tick
                # instead joins at the bottom and has two upper arms.
                q=points-intersection
                quadrants=[np.mean((q[:,0]*sx>1)&(q[:,1]*sy>1)) for sx,sy in [(1,1),(1,-1),(-1,1),(-1,-1)]]
                if endpoints==4 and min(quadrants)>.04 and .25*iw<intersection[0]<.75*iw and .25*ih<intersection[1]<.75*ih:candidates.append((coverage,'X'))
                elif coverage>=.85 and endpoints==2 and intersection[1]>.58*ih and np.mean(q[:,1]>3)<.12 and np.mean((q[:,0]<-2)&(q[:,1]<-2))>.12 and np.mean((q[:,0]>2)&(q[:,1]<-2))>.12:
                    # An ordinary V is text; a check has a shorter left arm.
                    left_height=float(np.max(-q[q[:,0]<-2,1]));right_height=float(np.max(-q[q[:,0]>2,1]))
                    if left_height<right_height*.75:candidates.append((coverage,'V'))
    if not candidates:return None
    coverage,symbol=max(candidates)
    return symbol,min(.98,.90+(coverage-.87)*.5)
