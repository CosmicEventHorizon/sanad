#!/usr/bin/env python3
"""Evaluation-only camera replay with immutable assets and actual reader inputs.

The fixture manifest is kept outside production inference. No expected readings,
form identities or photo filenames enter any production cropping/OCR decision.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[2]


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--forms',nargs='+');p.add_argument('--upstream-only',action='store_true');p.add_argument('--latin-model',type=Path);a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
    def source_hashes():
        names=['diagnose_android_pipeline.py','document_standardization.py','dayone_ocr.py','form_configured_ocr.py','dayone_field_parsing.py',
               'structure_geometry.py','handwritten_marks.py','checkbox_mark_evidence.py','numeric_ctc_constraint.py','ocr_text_lines.py','camera_audit_trace.py',
               'ink_presence.py','pressure_pair_crop.py','pylaia_crop_processing.py','ocr_ink_view.py','latin_handwriting_policy.py','robust_crop_processing.py','ctc_prefix_decode.py','character_language_model.py','dayone_unit_grammar.py','benchmark_mobile_ocr.py','sparse_label_geometry.py','form_title_evidence.py','form_title_classifier.py']
        paths=[ROOT/'ai/scripts'/name for name in names]+[ROOT/'app/src/main/java/com/sanad/app/infrastructure/ocr/FormOcrConfig.kt']
        return {str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    source_before=source_hashes()
    sys.path.insert(0,str(ROOT/'ota'))
    from build_release import asset_sources
    source=ROOT/'ai/runs/structure-label-recovery/training/candidate_assets'
    assets=out/'assets';files={}
    for relative,current in asset_sources().items():
        candidate=source/relative
        chosen=candidate if relative.endswith('/dayone_anchors.onnx') and candidate.exists() else current
        target=assets/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if chosen.suffix=='.onnx':target.hardlink_to(chosen)
        else:shutil.copy2(chosen,target)
        files[relative]=dict(source=str(chosen),sha256=hashlib.sha256(chosen.read_bytes()).hexdigest())
    if a.latin_model:
        directory=a.latin_model.resolve()
        assert directory.is_relative_to(ROOT) and directory.stat().st_dev==ROOT.stat().st_dev
        for name in ['recognizer.onnx','ppocrv6_dict.txt','input_configuration.json']:
            target=assets/'models/ppocrv5_latin'/name;chosen=directory/name
            target.unlink()
            if name.endswith('.onnx'):target.hardlink_to(chosen)
            else:shutil.copy2(chosen,target)
            files['models/ppocrv5_latin/'+name]=dict(source=str(chosen),sha256=hashlib.sha256(chosen.read_bytes()).hexdigest())
    baseline=ROOT/'ai/runs/real-camera-diagnosis'
    inputs=json.loads((baseline/'input-manifest.json').read_text())
    routes=json.loads((baseline/'routing.json').read_text())
    rows=[(item,r['expected']) for item,r in zip(inputs,routes) if not a.forms or r['expected'] in a.forms]
    for item,_ in rows:item['local']=str((ROOT/item['local']).resolve())
    (out/'input-manifest.json').write_text(json.dumps([r[0] for r in rows],indent=2))
    provenance=dict(scope='Drive testdata evaluation only; never training',neural_ocr_enabled=not a.upstream_only,assets=files,python_sources=source_before)
    (out/'provenance.json').write_text(json.dumps(provenance,indent=2))
    helper=ROOT/'ai/scripts/camera_audit_trace.py'
    spec=importlib.util.spec_from_file_location('camera_trace_adapter',helper)
    replay=importlib.util.module_from_spec(spec);spec.loader.exec_module(replay)
    if a.upstream_only:
        class CropOnly(replay.TracedOCR):
            def recognize_for_field(self,crop,route,anchor):
                return dict(text='',confidence=0.,route='upstream_only',tokens=[],pieces=[],ocr_input=crop.copy())
        replay.TracedOCR=CropOnly
    replay.OUT=out;replay.ASSETS=assets;replay.EXPECTED=[r[1] for r in rows]
    replay.main()
    provenance['source_unchanged_during_replay']=source_before==source_hashes()
    (out/'provenance.json').write_text(json.dumps(provenance,indent=2))


if __name__=='__main__':main()
