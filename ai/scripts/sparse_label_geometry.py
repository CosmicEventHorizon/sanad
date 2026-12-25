"""Robust layout-to-photo similarities; mirrors Android SparseLabelGeometry."""
from dataclasses import dataclass
import math
import cv2
import numpy as np


@dataclass
class SparseFit:
    a: float
    b: float
    tx: float
    ty: float
    inlier_ids: set
    confidence: float

    @property
    def inverse(self):
        d=self.a*self.a+self.b*self.b
        return np.array([[self.a/d,self.b/d,(-self.a*self.tx-self.b*self.ty)/d],
                         [-self.b/d,self.a/d,(self.b*self.tx-self.a*self.ty)/d],[0,0,1]],np.float64)


def estimate_sparse_labels(references,observed):
    from diagnose_android_pipeline import align_reading_axis
    pairs=[]
    for key,raw in observed.items():
        ref=references.get(key)
        if ref is None:continue
        box=align_reading_axis(raw,0.)
        if box.confidence<.45 or not all(math.isfinite(x) for x in [box.center_x,box.center_y,box.width,box.height,box.angle]):continue
        if min(ref.width,ref.height,box.width,box.height)<=1:continue
        pairs.append((key,ref,box))
    pairs=sorted(pairs,key=lambda p:-p[2].confidence)[:48]
    if not pairs:return None
    def support(fit):
        scale=math.hypot(fit.a,fit.b)
        if not math.isfinite(scale) or not .05<=scale<=16:return []
        return [p for p in pairs if math.hypot(fit.a*p[1].center_x-fit.b*p[1].center_y+fit.tx-p[2].center_x,
                    fit.b*p[1].center_x+fit.a*p[1].center_y+fit.ty-p[2].center_y)<=max(12,p[2].height*1.5)
                and .4<=p[2].width/(p[1].width*scale)<=2.5 and .4<=p[2].height/(p[1].height*scale)<=2.5]
    def residual(fit,points):
        return sum(math.hypot(fit.a*r.center_x-fit.b*r.center_y+fit.tx-q.center_x,
            fit.b*r.center_x+fit.a*r.center_y+fit.ty-q.center_y)/max(12,q.height) for _,r,q in points)/max(1,len(points))
    best=None;inliers=[];error=float('inf')
    for i,(_,r,q) in enumerate(pairs):
        for _,s,t in pairs[i+1:]:
            dx=s.center_x-r.center_x;dy=s.center_y-r.center_y;ux=t.center_x-q.center_x;uy=t.center_y-q.center_y
            d=dx*dx+dy*dy
            if d<32*32 or math.hypot(ux,uy)<8:continue
            a=(ux*dx+uy*dy)/d;b=(uy*dx-ux*dy)/d
            candidate=SparseFit(a,b,q.center_x-a*r.center_x+b*r.center_y,q.center_y-b*r.center_x-a*r.center_y,set(),0)
            selected=support(candidate);cost=residual(candidate,selected)
            if len(selected)>len(inliers) or len(selected)==len(inliers) and cost<error:best=candidate;inliers=selected;error=cost
    if best is not None and len(inliers)>=2:
        total=sum(p[2].confidence for p in inliers)
        px,py,qx,qy=[sum(getattr(p[which],axis)*p[2].confidence for p in inliers)/total for which,axis in [(1,'center_x'),(1,'center_y'),(2,'center_x'),(2,'center_y')]]
        dot=cross=norm=0.
        for _,r,q in inliers:
            x,y=r.center_x-px,r.center_y-py;u,v=q.center_x-qx,q.center_y-qy;w=q.confidence
            dot+=w*(x*u+y*v);cross+=w*(x*v-y*u);norm+=w*(x*x+y*y)
        if norm>1:
            a=dot/norm;b=cross/norm;refined=SparseFit(a,b,qx-a*px+b*py,qy-b*px-a*py,set(),0)
            selected=support(refined)
            if len(selected)>=len(inliers) and residual(refined,selected)<=error+.1:best=refined;inliers=selected
        best.inlier_ids={p[0] for p in inliers};best.confidence=min(.55,.30+.025*len(inliers));return best
    key,r,q=pairs[0];rw=q.width/r.width;rh=q.height/r.height
    if not .5<=rw/rh<=2:return None
    scale=math.sqrt(rw*rh)
    if not .05<=scale<=16:return None
    a=scale*math.cos(q.angle);b=scale*math.sin(q.angle)
    return SparseFit(a,b,q.center_x-a*r.center_x+b*r.center_y,q.center_y-b*r.center_x-a*r.center_y,{key},.2)


def transform_box(box,matrix):
    from diagnose_android_pipeline import Detection,local_corners
    q=cv2.perspectiveTransform(local_corners(box,[0,0,1,1]).astype(np.float64)[None],np.asarray(matrix,np.float64))[0]
    return Detection(*q.mean(0),float(np.linalg.norm(q[1]-q[0])),float(np.linalg.norm(q[3]-q[0])),
                     math.atan2(q[1,1]-q[0,1],q[1,0]-q[0,0]),box.confidence,box.class_id)


def references_from_anchors(anchors):
    from diagnose_android_pipeline import Detection
    return {a['class_id']:Detection((c[0]+c[2])*827,(c[1]+c[3])*1169.5,(c[2]-c[0])*1654,(c[3]-c[1])*2339,0.,1.,a['class_id'])
            for a in anchors if (c:=a.get('canonical_anchor')) is not None}
