#!/usr/bin/env python3
"""Compare feature-only smoothing on a weak camera registration; preserve raw pixels."""
import json
from pathlib import Path
import cv2
import numpy as np
from document_standardization import normalize_illumination,template_alignment_score,estimate_sift_correction
from diagnose_android_pipeline import load_image

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


if __name__=='__main__':
    cv2.setNumThreads(2)
    records=[json.loads(x) for x in (WORK/'clean_grid_val/annotations.jsonl').read_text().splitlines()]
    record=next(r for r in records if r['name']=='camera_70005_full')
    raw=load_image(Path(record['raw']))
    image=np.ascontiguousarray(np.rot90(raw,record['orientation_prediction']))
    template=cv2.imread(str(WORK/'upstream_assets/forms/pregnancy_monitoring/registration_template.jpg'))
    template_scale=min(1.,1800/max(template.shape[:2]));source_scale=min(1.,1800/max(image.shape[:2]))
    target=cv2.cvtColor(cv2.resize(template,None,fx=template_scale,fy=template_scale),cv2.COLOR_BGR2GRAY)
    detector=cv2.ORB_create(nfeatures=7000,scaleFactor=1.2,nlevels=8,edgeThreshold=19,fastThreshold=10)
    results=[];best_score=-1;best=None
    for normalized in [False,True]:
        feature_image=normalize_illumination(image) if normalized else image
        for sigma in [.6,1.,1.5,2.]:
            source=cv2.cvtColor(cv2.resize(feature_image,None,fx=source_scale,fy=source_scale),cv2.COLOR_BGR2GRAY)
            source=cv2.GaussianBlur(source,(0,0),sigma)
            target_blur=cv2.GaussianBlur(target,(0,0),sigma)
            sk,sd=detector.detectAndCompute(source,None);tk,td=detector.detectAndCompute(target_blur,None)
            pairs=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(sd,td,k=2)
            good=[a for a,b in pairs if a.distance<.74*b.distance]
            if len(good)<18:continue
            points=np.float32([sk[m.queryIdx].pt for m in good])/source_scale
            targets=np.float32([tk[m.trainIdx].pt for m in good])/template_scale
            matrix,mask=cv2.findHomography(points,targets,cv2.RANSAC,5.)
            if matrix is None or mask is None or mask.sum()<18 or mask.mean()<.28:continue
            output=cv2.warpPerspective(image,matrix,(1654,2339),borderValue=(255,255,255))
            correction=estimate_sift_correction(normalize_illumination(output),template)
            if correction is not None:
                candidate_matrix=correction[0]@matrix
                candidate=cv2.warpPerspective(image,candidate_matrix,(1654,2339),borderValue=(255,255,255))
                if template_alignment_score(candidate,template)>template_alignment_score(output,template)+.003:
                    output=candidate;matrix=candidate_matrix
            score=template_alignment_score(normalize_illumination(output),template)
            row=dict(feature_normalized=normalized,sigma=sigma,inliers=int(mask.sum()),score=score)
            results.append(row);print(json.dumps(row),flush=True)
            if score>best_score:best_score=score;best=output
    (WORK/'registration_feature_probe.json').write_text(json.dumps(results,indent=2))
    if best is not None:cv2.imwrite(str(WORK/'registration_feature_probe_best.jpg'),normalize_illumination(best))
