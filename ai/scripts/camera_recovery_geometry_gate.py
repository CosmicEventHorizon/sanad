#!/usr/bin/env python3
"""Independent organizer/synthetic-camera upstream check; never reads Drive testdata."""
import argparse,json,time
from pathlib import Path
import cv2
import numpy as np
from dayone_ocr import session
from diagnose_android_pipeline import run_detector,Detection,match_handwriting,canonical_anchor_geometry
from document_standardization import register_from_template,standardize_initial,transform_points,CANONICAL_CORNERS

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon')
FORMS=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']

def main():
    cv2.setNumThreads(2)
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'ai/runs/camera-recovery-v2/upstream');p.add_argument('--assets',type=Path,default=ROOT/'ai/runs/camera-recovery-v2/assets');args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    truths=[json.loads(x) for x in (SOURCE/'data/processed/organizer_test/labels.jsonl').read_text().splitlines()]
    results=[];started=time.time()
    for number,form in enumerate(FORMS,1):
        truth=next(x for x in truths if x['pdf_page']==number)
        image=cv2.imread(str(SOURCE/truth['image']));image=cv2.resize(image,(1654,2339))
        folder=args.assets/'forms'/form;anchors=json.loads((folder/'anchors.json').read_text())['classes'];spec=json.loads((folder/'spec.json').read_text());template=cv2.imread(str(folder/'registration_template.jpg'))
        detector=session(args.assets/spec['pipeline']['anchor_detection']['model']);hand_detector=session(args.assets/spec['pipeline']['handwriting_detection']['model'])
        for variant in ['reference','perspective','borderless']:
            if variant=='perspective':
                dst=np.float32([[150,115],[1750,60],[1800,2500],[90,2470]])
                matrix=cv2.getPerspectiveTransform(CANONICAL_CORNERS,dst);frame=cv2.warpPerspective(image,matrix,(1900,2600),borderValue=(82,96,108))
                frame=np.clip(frame.astype(np.float32)*np.linspace(.78,1.02,1900)[None,:,None],0,255).astype(np.uint8)
            elif variant=='borderless':
                matrix=np.float64([[1,0,-45],[0,1,-65],[0,0,1]]);frame=image[65:-60,45:-40]
            else:matrix=np.eye(3);frame=image
            registration=register_from_template(frame,template,return_matrix=True,return_geometry=True)
            if registration is not None:
                page,mode,inliers,registration_matrix,offset=registration
                retained=transform_points(transform_points(CANONICAL_CORNERS,matrix),registration_matrix)
                corner_error=float(np.mean(np.linalg.norm(retained-(CANONICAL_CORNERS+offset),axis=1)))
                height,width=frame.shape[:2]
                visible=transform_points(np.float32([[0,0],[width-1,0],[width-1,height-1],[0,height-1]]),registration_matrix)
                coverage=bool(np.all(visible>=-.01) and np.all(visible[:,0]<=page.shape[1]-1+.01) and np.all(visible[:,1]<=page.shape[0]-1+.01))
            else:
                page,mode=standardize_initial(frame);inliers=0;corner_error=None;coverage=False;offset=(0,0)
            detections,_,_=run_detector(page,detector,spec['pipeline']['anchor_detection'],max(a['class_id'] for a in anchors)+1)
            observed={}
            for d in detections:
                if d.class_id not in observed or observed[d.class_id].confidence<d.confidence:observed[d.class_id]=d
            mapped=canonical_anchor_geometry(observed,anchors,offset=offset) if mode=='template_homography' else observed
            hand,_,_=run_detector(page,hand_detector,spec['pipeline']['handwriting_detection'],1)
            matches,_=match_handwriting(mapped,anchors,hand)
            out=args.output/form/variant;out.mkdir(parents=True,exist_ok=True)
            cv2.imwrite(str(out/'standardized.jpg'),page,[cv2.IMWRITE_JPEG_QUALITY,85])
            row=dict(form=form,variant=variant,mode=mode,inliers=inliers,corner_error_px=corner_error,visible_frame_retained=coverage,canonical_offset=list(offset),output_size=[page.shape[1],page.shape[0]],labels=len(observed),handwriting=len(hand),matched=len(matches))
            results.append(row);print(json.dumps(row),flush=True)
        del detector,hand_detector
    passed=all(r['mode']=='template_homography' and r['corner_error_px']<35 and r['labels']>=10 and r['visible_frame_retained'] for r in results)
    report=dict(passed=passed,scope='24 organizer development pages; perspective, illumination and clipped borders; not Drive testdata or a real-camera accuracy estimate',elapsed=time.time()-started,results=results)
    (args.output/'gate.json').write_text(json.dumps(report,indent=2))
    return 0 if passed else 2

if __name__=='__main__':raise SystemExit(main())
