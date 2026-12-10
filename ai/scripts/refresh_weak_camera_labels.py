#!/usr/bin/env python3
"""Reproject labels after improving weak registration on generated Form 1 data."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_document_orientation import DocumentOrientation
from document_standardization import register_from_template,template_alignment_score,transform_points
from prepare_camera_form1_v2 import quarter_turn,rectangle,obb_line,W,H
from diagnose_android_pipeline import load_image

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',type=Path,required=True);args=p.parse_args()
    dataset=args.dataset.resolve()
    if dataset.parent!=WORK or not dataset.name.startswith('clean_'):
        raise ValueError('Only newly generated local SANAD cohorts may be updated')
    report=json.loads((dataset/'report.json').read_text())
    if report.get('blank_reference_version')!='paper_restored_fields_v2':raise ValueError('Unexpected dataset')
    template=cv2.imread(str(WORK/'upstream_assets/forms/pregnancy_monitoring/registration_template.jpg'))
    definitions=json.loads((WORK/'upstream_assets/forms/pregnancy_monitoring/anchors.json').read_text())['classes']
    orientation=DocumentOrientation(WORK/'upstream_assets/models/document_orientation.onnx')
    rows=[json.loads(x) for x in (dataset/'annotations.jsonl').read_text().splitlines()]
    previously_weak={r['page'] for r in report.get('weak_registrations_refreshed',[])}|set(report.get('recovered_registration_failures',[]))
    refreshed=[]
    cv2.setNumThreads(2)
    for row in rows:
        image_path=dataset/'handwriting/images'/row['split']/(row['name']+'.jpg')
        score=template_alignment_score(cv2.imread(str(image_path)),template)
        if score>=.30 and row['name'] not in previously_weak:continue
        raw=load_image(Path(row['raw']));prediction,_=orientation.predict(raw)
        oriented,oriented_matrix=quarter_turn(raw,np.float64(row['capture_matrix']),prediction)
        registered=register_from_template(oriented,template,return_matrix=True)
        if registered is None:raise RuntimeError('No registration for '+row['name'])
        image,mode,inliers,matrix=registered
        label_matrix=matrix@oriented_matrix
        inverse=np.linalg.inv(np.float64(row['transform_for_labels']))
        hands=[{**h,'polygon':transform_points(transform_points(h['polygon'],inverse),label_matrix).tolist()}
               for h in row['handwriting']]
        def inside(points):return bool(np.all(points>=0)&np.all(points[:,0]<W)&np.all(points[:,1]<H))
        labels=[obb_line(0,np.float32(h['polygon'])) for h in hands if inside(np.float32(h['polygon']))]
        anchor_labels=[]
        for anchor in definitions:
            canonical=rectangle(anchor['canonical_anchor']);captured=transform_points(canonical,np.float64(row['capture_matrix']))
            rh,rw=raw.shape[:2]
            if not (np.all(captured[:,0]>=1)&np.all(captured[:,0]<rw-1)&np.all(captured[:,1]>=1)&np.all(captured[:,1]<rh-1)):continue
            points=transform_points(canonical,label_matrix)
            if inside(points):anchor_labels.append(obb_line(anchor['class_id'],points))
        if not cv2.imwrite(str(image_path),image,[cv2.IMWRITE_JPEG_QUALITY,92]):raise OSError(image_path)
        anchor_image=dataset/'anchors/images'/row['split']/(row['name']+'.jpg')
        anchor_image.unlink();anchor_image.hardlink_to(image_path)
        for kind,values in [('handwriting',labels),('anchors',anchor_labels)]:
            (dataset/kind/'labels'/row['split']/(row['name']+'.txt')).write_text('\n'.join(values)+'\n')
        row.update(handwriting=hands,orientation_prediction=prediction,
            oriented_capture_matrix=oriented_matrix.tolist(),registration_matrix=matrix.tolist(),
            transform_for_labels=label_matrix.tolist(),inliers=inliers)
        refreshed.append(dict(page=row['name'],old_score=score,new_score=template_alignment_score(image,template)))
        print(json.dumps(refreshed[-1]),flush=True)
    (dataset/'annotations.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    report['weak_registrations_refreshed']=refreshed
    report['registration_retry_uses_printed_alignment_not_ground_truth']=True
    (dataset/'report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'refreshed':len(refreshed)}),flush=True)


if __name__=='__main__':main()
