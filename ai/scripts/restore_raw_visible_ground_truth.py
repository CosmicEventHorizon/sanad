#!/usr/bin/env python3
"""Keep raw-visible writing in evaluation even when estimated rectification loses it."""
import json
from pathlib import Path
import cv2
import numpy as np
from document_standardization import transform_points
from prepare_camera_form1_v2 import obb_line

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'ai/runs/arch_recovery'


if __name__=='__main__':
    summary={}
    for split in ['train','val']:
        for cohort in ['grid','real','target']:
            dataset=WORK/('clean_'+cohort+'_'+split)
            rows=[json.loads(x) for x in (dataset/'annotations.jsonl').read_text().splitlines()]
            restored=[]
            for row in rows:
                size=cv2.imread(row['raw']).shape[:2]
                height,width=size
                visible=[]
                old={h['field'] for h in row['handwriting']}
                for label in row['canonical_handwriting']:
                    captured=transform_points(label['polygon'],np.float64(row['capture_matrix']))
                    if not (np.all(captured[:,0]>=1)&np.all(captured[:,0]<width-1)&np.all(captured[:,1]>=1)&np.all(captured[:,1]<height-1)):continue
                    field=label['field'];presence=field=='health_facility_type'
                    polygon=transform_points(label['polygon'],np.float64(row['transform_for_labels']))
                    visible.append(dict(field=field,text=label['text'],polygon=polygon.tolist(),
                        consumption='presence_only' if presence else 'ocr',
                        **({'semantic_value':'other'} if presence else {})))
                    if field not in old:restored.append(dict(page=row['name'],field=field))
                    row['expectations'][field]=dict(value='other' if presence else label['text'],
                        kind='checkbox_group' if presence else 'text')
                row['handwriting']=visible
                label_lines=[obb_line(0,np.float32(h['polygon'])) for h in visible
                    if np.all(np.float64(h['polygon'])>=0) and np.all(np.float64(h['polygon'])[:,0]<1654)
                    and np.all(np.float64(h['polygon'])[:,1]<2339)]
                (dataset/'handwriting/labels'/split/(row['name']+'.txt')).write_text('\n'.join(label_lines)+'\n')
                row['global_detector_training_eligible']=all(
                    np.all(np.float64(h['polygon'])>=0) and np.all(np.float64(h['polygon'])[:,0]<1654)
                    and np.all(np.float64(h['polygon'])[:,1]<2339) for h in visible)
            (dataset/'annotations.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
            report=json.loads((dataset/'report.json').read_text())
            report['evaluation_labels_depend_on_raw_visibility_not_registration_success']=True
            report['restored_raw_visible_fields']=restored
            report['global_detector_training_ambiguous_pages']=sum(not r['global_detector_training_eligible'] for r in rows)
            (dataset/'report.json').write_text(json.dumps(report,indent=2))
            summary[dataset.name]={'restored_fields':restored,'ambiguous_global_training_pages':report['global_detector_training_ambiguous_pages']}
    (WORK/'raw_visible_ground_truth_audit.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
