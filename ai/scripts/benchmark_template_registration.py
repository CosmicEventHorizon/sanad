#!/usr/bin/env python3
"""Measure alternative registration on fixed images; truth is evaluation only."""
import argparse
import json
import time
from pathlib import Path
import cv2
import numpy as np


def sift_correction(source,template):
    scale=min(1.,1800/max(template.shape[:2]))
    a=cv2.cvtColor(cv2.resize(source,None,fx=scale,fy=scale),cv2.COLOR_BGR2GRAY)
    b=cv2.cvtColor(cv2.resize(template,None,fx=scale,fy=scale),cv2.COLOR_BGR2GRAY)
    detector=cv2.SIFT_create(nfeatures=7000,contrastThreshold=.025)
    ka,da=detector.detectAndCompute(a,None); kb,db=detector.detectAndCompute(b,None)
    if da is None or db is None: return None,0
    matches=[x for x,y in cv2.BFMatcher().knnMatch(da,db,k=2) if x.distance<.7*y.distance]
    if len(matches)<18: return None,len(matches)
    points=np.float32([ka[m.queryIdx].pt for m in matches])/scale
    targets=np.float32([kb[m.trainIdx].pt for m in matches])/scale
    matrix,mask=cv2.findHomography(points,targets,cv2.RANSAC,3.)
    return matrix,int(mask.sum()) if mask is not None else 0


def ecc_correction(source,template):
    scale=.5
    def prepare(image):
        gray=cv2.cvtColor(cv2.resize(image,None,fx=scale,fy=scale),cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(gray,(5,5),1.2).astype(np.float32)/255
    a,b=prepare(source),prepare(template)
    mask=(a<.99).astype(np.uint8)*255
    mask=cv2.erode(mask,np.ones((9,9),np.uint8))
    try:
        score,warp=cv2.findTransformECC(b,a,np.eye(3,dtype=np.float32),cv2.MOTION_HOMOGRAPHY,
            (cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,100,1e-5),mask,5)
        resize=np.diag([scale,scale,1.])
        return np.linalg.inv(resize)@np.linalg.inv(warp)@resize,float(score)
    except cv2.error:
        return None,0.


def alignment_score(source,template):
    """High-frequency print correlation, independent of field ground truth."""
    def detail(image):
        gray=cv2.cvtColor(cv2.resize(image,(827,1170),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY).astype(np.float32)
        return cv2.GaussianBlur(gray,(3,3),.65)-cv2.GaussianBlur(gray,(0,0),3.)
    a,b=detail(source),detail(template)
    return float(np.sum(a*b)/max(1e-8,np.sqrt(np.sum(a*a)*np.sum(b*b))))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--template',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--pages',nargs='+')
    p.add_argument('--methods',nargs='+',choices=['sift','ecc','production_sift'],default=['sift','ecc'])
    args=p.parse_args(); cv2.setNumThreads(2)
    template=cv2.imread(str(args.template))
    points=np.float32([[[180,1360],[815,1360],[180,1510],[815,1510],[175,1230],[500,400]]])
    results=[]
    for line in (args.dataset/'annotations.jsonl').read_text().splitlines():
        record=json.loads(line)
        if args.pages and record['name'] not in args.pages: continue
        source=cv2.imread(str(args.dataset/'handwriting/images'/record['split']/(record['name']+'.jpg')))
        truth=np.asarray(record['transform_for_labels'])
        before=np.linalg.norm(cv2.perspectiveTransform(points,truth)[0]-points[0],axis=1)
        for method in args.methods:
            started=time.perf_counter()
            if method=='production_sift':
                from document_standardization import estimate_sift_correction
                result=estimate_sift_correction(source,template)
                correction,score=result if result is not None else (None,0)
            else:
                correction,score=(sift_correction if method=='sift' else ecc_correction)(source,template)
            after=np.linalg.norm(cv2.perspectiveTransform(points,correction@truth)[0]-points[0],axis=1) if correction is not None else before
            row={'page':record['name'],'method':method,'score':score,'before':before.tolist(),
                'after':after.tolist(),'seconds':time.perf_counter()-started,
                'correction':correction.tolist() if correction is not None else None}
            row['correlation_before']=alignment_score(source,template)
            row['correlation_after']=alignment_score(cv2.warpPerspective(source,correction,
                (template.shape[1],template.shape[0]),borderValue=(255,255,255)),template) if correction is not None else row['correlation_before']
            results.append(row); print(json.dumps(row),flush=True)
    args.output.write_text(json.dumps(results,indent=2)+'\n')


if __name__=='__main__': main()
