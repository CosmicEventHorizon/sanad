#!/usr/bin/env python3
"""Replay stored raw captures and rebuild every transformed detector label."""
import argparse
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from benchmark_document_orientation import DocumentOrientation
from diagnose_android_pipeline import load_image
from document_standardization import register_from_template,transform_points
from prepare_camera_form1_v2 import rectangle,obb_line,W,H


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--assets',type=Path,required=True)
    args=p.parse_args();cv2.setNumThreads(2)
    if args.output.exists(): raise SystemExit('Refusing to overwrite '+str(args.output))
    args.output.mkdir(parents=True)
    template_path=args.assets/'forms/pregnancy_monitoring/registration_template.jpg'
    template=cv2.imread(str(template_path))
    anchors=json.loads((args.assets/'forms/pregnancy_monitoring/anchors.json').read_text())['classes']
    orientation=DocumentOrientation(args.assets/'models/document_orientation.onnx')
    rows=[json.loads(x) for x in (args.dataset/'annotations.jsonl').read_text().splitlines()]
    updated=[]
    for index,row in enumerate(rows):
        raw=load_image(Path(row['raw']))
        predicted,_=orientation.predict(raw)
        if predicted!=row['orientation_prediction']:
            raise ValueError('Orientation changed; label transform needs a new orientation composition')
        oriented=np.ascontiguousarray(np.rot90(raw,predicted))
        result=register_from_template(oriented,template,return_matrix=True)
        if result is None: raise ValueError('Production registration failed: '+row['name'])
        standardized,mode,inliers,registration=result
        label_matrix=registration@np.asarray(row['oriented_capture_matrix'])
        old_inverse=np.linalg.inv(np.asarray(row['transform_for_labels']))
        hands=[]
        for item in row['handwriting']:
            original=transform_points(item['polygon'],old_inverse)
            mapped=transform_points(original,label_matrix)
            hands.append({**item,'polygon':mapped.tolist()})
        row={**row,'handwriting':hands,'transform_for_labels':label_matrix.tolist(),
            'registration_matrix':registration.tolist(),'inliers':inliers}
        height,width=raw.shape[:2]
        def visible(points):
            q=transform_points(points,np.asarray(row['capture_matrix']))
            return bool(np.all(q[:,0]>=1)&np.all(q[:,0]<width-1)&np.all(q[:,1]>=1)&np.all(q[:,1]<height-1))
        def inside(points):
            return bool(np.all(points>=0)&np.all(points[:,0]<W)&np.all(points[:,1]<H))
        hand_labels=[obb_line(0,np.asarray(item['polygon'],np.float32)) for item in hands if inside(np.asarray(item['polygon']))]
        anchor_labels=[]
        for anchor in anchors:
            points=rectangle(anchor['canonical_anchor'])
            if not visible(points): continue
            mapped=transform_points(points,label_matrix)
            if inside(mapped): anchor_labels.append(obb_line(anchor['class_id'],mapped))
        for kind,labels in [('handwriting',hand_labels),('anchors',anchor_labels)]:
            image=args.output/kind/'images'/row['split']/(row['name']+'.jpg')
            image.parent.mkdir(parents=True,exist_ok=True)
            if not cv2.imwrite(str(image),standardized,[cv2.IMWRITE_JPEG_QUALITY,92]): raise OSError(image)
            label=args.output/kind/'labels'/row['split']/(row['name']+'.txt')
            label.parent.mkdir(parents=True,exist_ok=True)
            label.write_text('\n'.join(labels)+'\n')
        updated.append(row)
        if (index+1)%10==0: print(f'{index+1}/{len(rows)} raw captures replayed and relabeled',flush=True)
    (args.output/'annotations.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in updated))
    previous=json.loads((args.dataset/'report.json').read_text())
    report={**previous,'raw_captures_reused':True,'source_dataset':str(args.dataset.resolve()),
        'all_detector_labels_rebuilt':True,'standardizer_sha256':hashlib.sha256(Path(__file__).with_name('document_standardization.py').read_bytes()).hexdigest(),
        'template_sha256':hashlib.sha256(template_path.read_bytes()).hexdigest()}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    import yaml
    for kind in ['anchors','handwriting']:
        config=yaml.safe_load((args.dataset/(kind+'.yaml')).read_text())
        config['path']=str((args.output/kind).resolve())
        (args.output/(kind+'.yaml')).write_text(yaml.safe_dump(config,sort_keys=False))
    print(json.dumps({'captures':len(updated),'all_detector_labels_rebuilt':True}),flush=True)


if __name__=='__main__':main()
