#!/usr/bin/env python3
"""Stage a complete, reviewable asset bundle without changing Android assets."""
import argparse
import json
import hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--recognizer',type=Path,required=True)
    p.add_argument('--handwriting',type=Path,required=True)
    p.add_argument('--dictionary',type=Path)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--padding',type=float,default=.75)
    p.add_argument('--preprocessing',choices=['raw','deskew','protected_deskew','detector_deskew'],default='deskew')
    p.add_argument('--checkbox-threshold',type=float)
    p.add_argument('--field-refinement',action='store_true')
    p.add_argument('--local-confidence',type=float,default=.5)
    p.add_argument('--checkbox-alignment',action='store_true')
    args=p.parse_args()
    source=ROOT/'app/src/main/assets'; output=args.output.resolve()
    if output.exists(): raise SystemExit(f'Refusing to overwrite {output}')
    profile=args.recognizer.parent/'input_configuration.json'
    if not profile.exists(): raise SystemExit('Candidate must have an explicit input_configuration.json')
    configuration=json.loads(profile.read_text()); configuration['preprocessing']=args.preprocessing
    dictionary=args.dictionary or args.recognizer.parent/'ppocrv6_dict.txt'
    if args.dictionary and not dictionary.exists():raise FileNotFoundError(dictionary)
    if configuration.get('dictionary_sha256'):
        if not dictionary.exists() or hashlib.sha256(dictionary.read_bytes()).hexdigest()!=configuration['dictionary_sha256']:
            raise ValueError('Candidate dictionary does not match the trained output vocabulary')
    for path in source.rglob('*'):
        if path.is_file():
            target=output/path.relative_to(source); target.parent.mkdir(parents=True,exist_ok=True)
            target.symlink_to(path.resolve())
    def replace(path,*,content=None,link=None):
        path.unlink(missing_ok=True); path.parent.mkdir(parents=True,exist_ok=True)
        if link is not None: path.symlink_to(link.resolve())
        else: path.write_text(json.dumps(content,indent=2)+'\n')
    spec_path=output/'forms/pregnancy_monitoring/spec.json'
    spec=json.loads(spec_path.read_text())
    spec['pipeline']['handwriting_detection']['crop_padding']=args.padding
    spec['pipeline']['handwriting_detection']['field_refinement']=args.field_refinement
    spec['pipeline']['handwriting_detection']['local_confidence_threshold']=args.local_confidence
    spec['pipeline']['handwriting_detection']['local_presence_confidence_threshold']=.5
    spec['pipeline']['checkbox_recognition']['template_alignment']=args.checkbox_alignment
    replace(spec_path,content=spec)
    if args.checkbox_threshold is not None:
        descriptor=output/spec['pipeline']['checkbox_recognition']['model']
        classifier=json.loads(descriptor.read_text()); classifier['threshold']=args.checkbox_threshold
        replace(descriptor,content=classifier)
    replace(output/spec['pipeline']['handwriting_detection']['model'],link=args.handwriting)
    for directory in {spec['pipeline'][name]['model_directory'] for name in ['handwriting_recognition','numeric_recognition']}:
        replace(output/directory/'recognizer.onnx',link=args.recognizer)
        replace(output/directory/'input_configuration.json',content=configuration)
        if dictionary.exists():replace(output/directory/'ppocrv6_dict.txt',link=dictionary)
    replace(output/'candidate_provenance.json',content={'recognizer':str(args.recognizer.resolve()),
            'handwriting':str(args.handwriting.resolve()),'input_configuration':configuration,
            'dictionary':str(dictionary.resolve()) if dictionary.exists() else 'Existing application dictionary',
            'padding':args.padding,'android_assets_modified':False})
    print(output,flush=True)


if __name__=='__main__': main()
