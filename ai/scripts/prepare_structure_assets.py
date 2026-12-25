#!/usr/bin/env python3
"""Export fixed form topology from organizer vectors; no evaluation photos."""
import json
from pathlib import Path
import fitz
from prepare_structure_training import FORMS,PDF,ROOT,outlines


def main():
    doc=fitz.open(PDF)
    for i,form in enumerate(FORMS):
        folder=ROOT/'app/src/main/assets/forms'/form
        value=dict(width=1654,height=2339,outlines=[dict(class_id=cls,points=p.tolist()) for cls,p in outlines(doc[i])])
        (folder/'structure.json').write_text(json.dumps(value,separators=(',',':')))
        spec=json.loads((folder/'spec.json').read_text())
        spec['pipeline']['structure_detection']=dict(model='models/structure_outline.onnx',layout=f'forms/{form}/structure.json',input=dict(width=1600,height=1600),confidence_threshold=.25,iou_threshold=.45,maximum_detections=650)
        (folder/'spec.json').write_text(json.dumps(spec,indent=2,ensure_ascii=False)+'\n')
    weights=ROOT/'ai/runs/structure-label-recovery/training/shared/long/weights/best.onnx'
    target=ROOT/'app/src/main/assets/models/structure_outline.onnx'
    assert weights.is_file()
    if target.exists():target.unlink()
    target.hardlink_to(weights)


if __name__=='__main__':main()
