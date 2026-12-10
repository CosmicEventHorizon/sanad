#!/usr/bin/env python3
"""Recover generated cases without dropping them when orientation fallback improves."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_document_orientation import DocumentOrientation
from document_standardization import register_from_template, transform_points
from prepare_camera_form1_v2 import quarter_turn, rectangle, obb_line, W, H
from diagnose_android_pipeline import load_image

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'
BACKUP=Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')


def recover(dataset, source):
    report=json.loads((dataset/'report.json').read_text())
    if not report['upstream_failures']:return
    old=[json.loads(x.replace('/home/anon/Games/windowsdisk/sanad-ocr-recovery',str(BACKUP)))
         for x in (source/'annotations.jsonl').read_text().splitlines()]
    reference={r['name']:r for r in old}
    rows=[json.loads(x) for x in (dataset/'annotations.jsonl').read_text().splitlines()]
    current={r['name']:r for r in rows}
    template=cv2.imread(str(WORK/'upstream_assets/forms/pregnancy_monitoring/registration_template.jpg'))
    anchors=json.loads((WORK/'upstream_assets/forms/pregnancy_monitoring/anchors.json').read_text())['classes']
    orientation=DocumentOrientation(WORK/'upstream_assets/models/document_orientation.onnx')
    recovered=[]
    for failure in report['upstream_failures']:
        name=failure['name']; original=reference[name]
        paired=name.replace('_partial','_full')
        if paired not in current or current[paired]['fields']!=reference[paired]['fields']:
            raise ValueError('Cannot prove the same generation seed and field values: '+name)
        current_sources=current[paired].get('real_handwriting_sources',{})
        original_sources=reference[paired].get('real_handwriting_sources',{})
        if {k:r['sample_id'] for k,r in current_sources.items()}!={k:r['sample_id'] for k,r in original_sources.items()}:
            raise ValueError('Real handwriting source samples changed')
        raw_path=dataset/'raw'/original['split']/(name+'.jpg')
        raw=load_image(raw_path)
        if raw.shape!=load_image(Path(original['raw'])).shape:
            raise ValueError('Capture dimensions changed')
        prediction,_=orientation.predict(raw)
        oriented,oriented_matrix=quarter_turn(raw,np.float64(original['capture_matrix']),prediction)
        result=register_from_template(oriented,template,return_matrix=True)
        if result is None:raise RuntimeError('Registration still fails: '+name)
        image,mode,inliers,matrix=result
        label_matrix=matrix@oriented_matrix
        inverse=np.linalg.inv(np.float64(original['transform_for_labels']))
        hands=[{**item,'polygon':transform_points(transform_points(item['polygon'],inverse),label_matrix).tolist()}
               for item in original['handwriting']]
        row={**original,'raw':str(raw_path.resolve()),'handwriting':hands,
             'orientation_prediction':prediction,'oriented_capture_matrix':oriented_matrix.tolist(),
             'registration_matrix':matrix.tolist(),'transform_for_labels':label_matrix.tolist(),
             'inliers':inliers,'recovered_from_same_seed_visible_labels':str(source.resolve())}
        def inside(points):return bool(np.all(points>=0)&np.all(points[:,0]<W)&np.all(points[:,1]<H))
        labels=[obb_line(0,np.float32(item['polygon'])) for item in hands if inside(np.float32(item['polygon']))]
        anchor_labels=[]
        for anchor in anchors:
            canonical=rectangle(anchor['canonical_anchor'])
            captured=transform_points(canonical,np.float64(row['capture_matrix']))
            rh,rw=raw.shape[:2]
            if not (np.all(captured[:,0]>=1)&np.all(captured[:,0]<rw-1)&np.all(captured[:,1]>=1)&np.all(captured[:,1]<rh-1)):continue
            points=transform_points(canonical,label_matrix)
            if inside(points):anchor_labels.append(obb_line(anchor['class_id'],points))
        for kind,values in [('handwriting',labels),('anchors',anchor_labels)]:
            path=dataset/kind/'images'/row['split']/(name+'.jpg');path.parent.mkdir(parents=True,exist_ok=True)
            if kind=='handwriting':
                if not cv2.imwrite(str(path),image,[cv2.IMWRITE_JPEG_QUALITY,92]):raise OSError(path)
            else:path.hardlink_to(dataset/'handwriting/images'/row['split']/(name+'.jpg'))
            path=dataset/kind/'labels'/row['split']/(name+'.txt');path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text('\n'.join(values)+'\n')
        rows.append(row); recovered.append(name)
    rows.sort(key=lambda r:r['name'])
    (dataset/'annotations.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    report['recovered_registration_failures']=recovered
    report['upstream_failures']=[]
    report['prepared_pages']=len(rows)
    report['registration_success_rate']=len(rows)/report['raw_pages']
    (dataset/'report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'recovered':recovered,'prepared_pages':len(rows)}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',type=Path,required=True);parser.add_argument('--source',type=Path,required=True)
    args=parser.parse_args();recover(args.dataset,args.source)
