"""Fuse printed labels and observed outlines without using expected field values."""
from dataclasses import replace
import math
import cv2
import numpy as np


def ordered(points):
    points=np.asarray(points,np.float32)
    center=points.mean(0)
    points=points[np.argsort(np.arctan2(points[:,1]-center[1],points[:,0]-center[0]))]
    return np.roll(points,-int(np.argmin(points.sum(1))),axis=0)


def box_from_points(points,confidence=1.,class_id=0):
    from diagnose_android_pipeline import Detection,align_reading_axis
    (x,y),(w,h),degrees=cv2.minAreaRect(np.asarray(points,np.float32))
    if h>w:w,h=h,w;degrees+=90
    angle=(math.radians(degrees)+math.pi/2)%math.pi-math.pi/2
    # A narrow upright number (e.g. two tall digits) must not rotate 90 degrees
    # merely because its ink height exceeds its width.
    return align_reading_axis(Detection(x,y,w,h,angle,confidence,class_id),0.)


class StructureGeometry:
    def __init__(self,layout,observations,anchors,observed_labels,offset=(0,0),registration_confidence=1.):
        from diagnose_android_pipeline import local_corners
        self.offset=np.float32(offset);self.matches={};self.layout=[];self.label_shifts=[];self.registration_confidence=registration_confidence
        refs={a['class_id']:a for a in anchors if a.get('canonical_anchor')}
        for cls,box in observed_labels.items():
            if cls not in refs or box.confidence<.5:continue
            x1,y1,x2,y2=refs[cls]['canonical_anchor'];w=(x2-x1)*1654;h=(y2-y1)*2339
            center=np.float32([(x1+x2)*827,(y1+y2)*1169.5])+self.offset
            shift=np.float32([box.center_x,box.center_y])-center
            if np.linalg.norm(shift)<120 and .4<box.width/max(w,1)<2.5 and .4<box.height/max(h,1)<2.5:
                self.label_shifts.append((center,shift))
        for node in layout['outlines']:
            self.layout.append(dict(class_id=node['class_id'],points=ordered(np.float32(node['points'])+self.offset)))
        actual=[dict(class_id=b.class_id,points=ordered(local_corners(b,[0,0,1,1])),confidence=b.confidence) for b in observations]
        edges=[]
        for i,node in enumerate(self.layout):
            points=node['points'];center=points.mean(0);predicted=center+self.displacement(center)
            shape=np.array([np.linalg.norm(points[1]-points[0]),np.linalg.norm(points[3]-points[0])])
            for j,other in enumerate(actual):
                if other['class_id']!=node['class_id']:continue
                q=other['points'];distance=np.linalg.norm(q.mean(0)-predicted)
                if distance>max(40,min(75,float(shape.min())*1.1)):continue
                dims=np.array([np.linalg.norm(q[1]-q[0]),np.linalg.norm(q[3]-q[0])])
                ratios=dims/np.maximum(shape,1)
                if np.min(ratios)<.45 or np.max(ratios)>2.1:continue
                score=distance/max(18,shape.min())+.6*np.sum(np.abs(np.log(ratios)))+.1*(1-other['confidence'])
                edges.append((score,i,j))
        used=set()
        for cost,i,j in sorted(edges):
            if i in self.matches or j in used:continue
            self.matches[i]=actual[j];used.add(j)

    def displacement(self,point):
        if not self.label_shifts:return np.zeros(2,np.float32)
        candidates=sorted(self.label_shifts,key=lambda row:np.linalg.norm(row[0]-point))[:6]
        shifts=np.array([s for _,s in candidates]);median=np.median(shifts,axis=0)
        # A curved page can displace its header much more than the flat body.
        # Do not discard the closest label as an outlier to distant body labels.
        radius=max(40,float(np.linalg.norm(candidates[0][1]-median))*1.05+1)
        valid=[(p,s) for p,s in candidates if np.linalg.norm(s-median)<radius]
        if not valid:return median
        weights=np.array([1/max(30,np.linalg.norm(p-point))**2 for p,_ in valid])
        return np.average(np.array([s for _,s in valid]),axis=0,weights=weights)

    def region(self,anchor,relative=None,checkbox=False,expand_for_ink=False):
        """Return an observed field rectangle and its geometric witness confidence."""
        from diagnose_android_pipeline import Detection,local_corners
        x1,y1,x2,y2=anchor['canonical_anchor']
        ref=Detection((x1+x2)*827+self.offset[0],(y1+y2)*1169.5+self.offset[1],(x2-x1)*1654,(y2-y1)*2339,0.,1.)
        points=local_corners(ref,relative or anchor['relative_crop']);center=points.mean(0)
        if checkbox:
            candidates=[(np.linalg.norm(node['points'].mean(0)-center),i) for i,node in enumerate(self.layout) if node['class_id']==0]
            if candidates:
                distance,index=min(candidates)
                expected_size=np.linalg.norm(points[1]-points[0])
                if distance<max(10,expected_size*.8) and index in self.matches:
                    found=self.matches[index];q=found['points'];c=q.mean(0)
                    # Retain border and pen strokes slightly outside the square.
                    confidence=min(found['confidence'],self.registration_confidence)
                    return box_from_points(c+(q-c)*1.16,confidence),confidence,'observed_checkbox'
        else:
            # A table field belongs to its actual cell; use the whole cell so a
            # word at an edge or on a second line is not discarded.
            cells=[]
            for i,node in enumerate(self.layout):
                if node['class_id']!=1 or i not in self.matches:continue
                q=node['points']
                if cv2.pointPolygonTest(q,tuple(map(float,center)),False)>=0:
                    area=cv2.contourArea(q)
                    if area>=cv2.contourArea(points)*.35:cells.append((area,i))
            if cells:
                _,index=min(cells);found=self.matches[index];q=found['points'];c=q.mean(0)
                confidence=min(found['confidence'],self.registration_confidence)
                return box_from_points(c+(q-c)*.94,confidence),confidence,'observed_cell'
        shifted=points+self.displacement(np.float32([ref.center_x,ref.center_y]))
        if not checkbox and expand_for_ink:
            u=(shifted[1]-shifted[0]);v=(shifted[3]-shifted[0]);height=np.linalg.norm(v)
            u=u/max(np.linalg.norm(u),1);v=v/max(height,1)
            # Free underline handwriting can overrun the printed rule. Explore
            # the neighbouring whitespace; ownership/checkbox masks decide which
            # actual ink belongs here, rather than clipping at an arbitrary 70 px.
            width=np.linalg.norm(shifted[1]-shifted[0])
            mx=max(70,min(200,max(width*.5,height*3)));my=max(24,min(64,height*1.2))
            shifted=shifted+np.float32([-u*mx-v*my,u*mx-v*my,u*mx+v*my,-u*mx+v*my])
        confidence=min(.5,self.registration_confidence)
        return box_from_points(shifted,confidence),confidence,'label_interpolation'


def relative_box(anchor,relative):
    x=((relative[0]+relative[2])*.5-.5)*anchor.width;y=((relative[1]+relative[3])*.5-.5)*anchor.height
    c,s=math.cos(anchor.angle),math.sin(anchor.angle)
    return replace(anchor,center_x=anchor.center_x+x*c-y*s,center_y=anchor.center_y+x*s+y*c,
                   width=(relative[2]-relative[0])*anchor.width,height=(relative[3]-relative[1])*anchor.height)


def locate_relative_outline(anchor,relative,observations,checkbox=False):
    """Use observed boundaries beside a detected label without page registration."""
    from diagnose_android_pipeline import align_reading_axis
    expected=relative_box(anchor,relative);candidates=[]
    def inside(box,x,y):
        dx=x-box.center_x;dy=y-box.center_y;c,s=math.cos(box.angle),math.sin(box.angle)
        return abs(dx*c+dy*s)<=box.width*.5 and abs(-dx*s+dy*c)<=box.height*.5
    for raw in observations:
        if raw.class_id!=(0 if checkbox else 1):continue
        box=align_reading_axis(raw,anchor.angle);rw=box.width/max(1,expected.width);rh=box.height/max(1,expected.height)
        distance=math.hypot(box.center_x-expected.center_x,box.center_y-expected.center_y)
        if box.confidence<.25 or min(rw,rh)<.4 or max(rw,rh)>(2.5 if checkbox else 3.):continue
        if checkbox:
            if distance>max(10,max(expected.width,expected.height)*.8):continue
        elif not inside(box,expected.center_x,expected.center_y) or inside(box,anchor.center_x,anchor.center_y):continue
        cost=distance/max(8,min(expected.width,expected.height))+.6*(abs(math.log(rw))+abs(math.log(rh)))
        candidates.append((cost,box))
    if not candidates:return None
    box=min(candidates,key=lambda p:p[0])[1];factor=1.16 if checkbox else .94
    return replace(box,width=box.width*factor,height=box.height*factor),min(.5,anchor.confidence,box.confidence),'observed_relative_checkbox' if checkbox else 'observed_relative_cell'


def is_checkbox_mark(box,checkboxes):
    from diagnose_android_pipeline import local_corners
    points=local_corners(box,[0,0,1,1]);area=max(1,cv2.contourArea(points))
    for square in checkboxes:
        if box.width*box.height>square.width*square.height*1.8:continue
        overlap,_=cv2.intersectConvexConvex(points.astype(np.float32),local_corners(square,[0,0,1,1]).astype(np.float32))
        if overlap/area>.65:return True
    return False

def colored_handwriting(source,region,numeric=False,own_strict=None,other_regions=(),excluded_regions=(),neural_support=None,printed_labels=()):
    """Color evidence complements the handwriting YOLO on registered field ROIs.

    This never recognizes text or checks expected values. It uses the original
    RGB pixels and only estimates bounds; no letters are repainted/reconstructed.
    Black ink continues to use the neural detector. Checkbox/presence-only fields
    never use this fallback, preventing a blue tick from selecting `other`.
    """
    from diagnose_android_pipeline import rectify,local_corners
    crop,corners=rectify(source,region,[0,0,1,1]);h,w=crop.shape[:2]
    b,g,r=cv2.split(crop.astype(np.int16))
    strong=(b-r>30)&(b-g>15)&(r<230)
    mask=((b-r>12)&(b-g>6)&(r<245)).astype(np.uint8)
    corroborated=np.zeros(mask.shape,np.uint8)
    if (own_strict is not None and other_regions) or excluded_regions or neural_support is not None or printed_labels:
        yy,xx=np.where(mask)
        if len(xx):
            forward=cv2.getPerspectiveTransform(np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]),corners.astype(np.float32))
            points=cv2.perspectiveTransform(np.float32(np.column_stack([xx,yy]))[None],forward)[0]
            def inside(box):
                delta=points-np.float32([box.center_x,box.center_y]);c,s=math.cos(box.angle),math.sin(box.angle)
                return (np.abs(delta[:,0]*c+delta[:,1]*s)<=box.width/2)&(np.abs(-delta[:,0]*s+delta[:,1]*c)<=box.height/2)
            def distance(box):
                delta=points-np.float32([box.center_x,box.center_y]);c,s=math.cos(box.angle),math.sin(box.angle)
                dx=np.maximum(0,np.abs(delta[:,0]*c+delta[:,1]*s)-box.width/2)
                dy=np.maximum(0,np.abs(-delta[:,0]*s+delta[:,1]*c)-box.height/2)
                return np.hypot(dx,dy)
            reject=np.zeros(len(xx),bool)
            lo,hi=points.min(0),points.max(0)
            from diagnose_android_pipeline import local_corners
            for box in excluded_regions:reject|=inside(box)
            # Faint colour fringes around black printed labels must not grow
            # into the pen mask. Preserve strong actual pen over a printed label.
            for box in printed_labels:
                q=local_corners(box,[0,0,1,1])
                if np.any(q.max(0)<lo) or np.any(q.min(0)>hi):continue
                reject|=inside(box)&~strong[yy,xx]
            mask[yy[reject],xx[reject]]=0
            if neural_support is not None and neural_support.confidence>=.75:
                corroborated[yy,xx]=inside(neural_support)
    count,labels,stats,centers=cv2.connectedComponentsWithStats(mask,8)
    seeds=np.bincount(labels.ravel(),weights=strong.ravel(),minlength=count)
    witnesses=np.bincount(labels.ravel(),weights=corroborated.ravel(),minlength=count)
    owned=np.ones(count,bool)
    if own_strict is not None:
        forward=cv2.getPerspectiveTransform(np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]),corners.astype(np.float32))
        locations=cv2.perspectiveTransform(centers.astype(np.float32)[None],forward)[0]
        def distance_to(box):
            delta=locations-np.float32([box.center_x,box.center_y]);c,s=math.cos(box.angle),math.sin(box.angle)
            return np.hypot(np.maximum(0,np.abs(delta[:,0]*c+delta[:,1]*s)-box.width/2),np.maximum(0,np.abs(-delta[:,0]*s+delta[:,1]*c)-box.height/2))
        own_distance=distance_to(own_strict)
        for box in other_regions:owned&=distance_to(box)+1>=own_distance
        delta=locations-np.float32([own_strict.center_x,own_strict.center_y]);c,s=math.cos(own_strict.angle),math.sin(own_strict.angle)
        owned&=np.abs(-delta[:,0]*s+delta[:,1]*c)<=max(8,own_strict.height*.85)
        if neural_support is not None and neural_support.confidence>=.75 and own_strict.height<=neural_support.height*2:
            # A confident single-line detector supplies a vertical witness.
            # Colour recovery may extend the word horizontally, but must not
            # pull in a descender from the adjacent handwritten line.
            delta=locations-np.float32([neural_support.center_x,neural_support.center_y]);c,s=math.cos(neural_support.angle),math.sin(neural_support.angle)
            owned&=np.abs(-delta[:,0]*s+delta[:,1]*c)<=max(8,neural_support.height*.75)
    kept=np.zeros(mask.shape,np.uint8)
    for i in range(1,count):
        x,y,cw,ch,area=stats[i]
        pen_body=ch>=max(3,min(8,h*.07)) or (cw>=8 and area>=8)
        supported=seeds[i]>=2 or witnesses[i]>=area*.65
        if owned[i] and supported and area>=max(3,h*w*.00003) and pen_body and cw<.98*w and ch<.98*h:
            kept[labels==i]=1
    yy,xx=np.where(kept)
    if len(xx)<max(10,h*w*.00025):return None
    left,right=int(xx.min()),int(xx.max());top,bottom=int(yy.min()),int(yy.max())
    if right-left<2 or (bottom-top<3 and right-left<8):return None
    # Do not magnify a thin minus/dash into a full-height black rectangle.
    # The shared rectify_detection stage adds the final OCR margin. Avoid
    # padding twice and bringing the writing on neighbouring lines back in.
    px=max(2,(bottom-top)*.04);py=max(2,(bottom-top)*.04)
    py=max(py,(min(22,h*.6)-(bottom-top))/2)
    rect=np.float32([[left-px,top-py],[right+px,top-py],[right+px,bottom+py],[left-px,bottom+py]])
    matrix=cv2.getPerspectiveTransform(np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]),corners.astype(np.float32))
    points=cv2.perspectiveTransform(rect[None],matrix)[0]
    return box_from_points(points,.65)
