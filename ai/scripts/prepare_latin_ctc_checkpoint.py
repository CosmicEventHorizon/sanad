#!/usr/bin/env python3
"""Retain a pretrained CTC encoder and its Latin output weights exactly."""
import argparse
import hashlib
import json
import unicodedata
from pathlib import Path
import numpy as np
import paddle
import yaml


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--checkpoint',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--dictionary',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();paddle.set_device('cpu')
    args.output.mkdir(parents=True,exist_ok=False)
    rows=[json.loads(x) for x in args.manifest.read_text().splitlines()]
    required=set(''.join(r['text'] for r in rows if r['split']=='train'))
    symbols=set('€£°…—–‘’‚“”„«»±×÷µ²³©®™')
    characters=['']+args.dictionary.read_text().splitlines()+[' ']
    selected=[i for i,text in enumerate(characters) if i==0 or text==' ' or
        (text and all(ord(c)<128 or 'LATIN' in unicodedata.name(c,'') or c in required|symbols for c in text))]
    new=[characters[i] for i in selected]
    if new[0]!='' or new[-1]!=' ':raise ValueError('Unexpected CTC special-token layout')
    if required-set(new):raise ValueError('Training characters unavailable in source dictionary')
    state=paddle.load(str(args.checkpoint))
    key='head.ctc_head.fc.weight';bias='head.ctc_head.fc.bias'
    if list(state[key].shape)!=[192,len(characters)]:raise ValueError('Unexpected CTC output matrix')
    state[key]=paddle.to_tensor(state[key].numpy()[:,selected])
    state[bias]=paddle.to_tensor(state[bias].numpy()[selected])
    # These auxiliary attention layers are frozen and unused by CTC-only
    # training/export. Their old vocabulary must not be loaded into new rows.
    state={k:v for k,v in state.items() if not k.startswith(('head.gtc_head.','head.before_gtc.','head.sar_head.'))}
    paddle.save(state,str(args.output/'initial.pdparams'))
    dictionary=args.output/'ppocrv6_dict.txt'
    dictionary.write_text('\n'.join(new[1:-1])+'\n')
    config=yaml.safe_load(args.config.read_text())
    config['Global']['character_dict_path']=str(dictionary.resolve())
    (args.output/'input_config.yml').write_text(yaml.safe_dump(config,sort_keys=False))
    report={'method':'Copy existing CTC columns; preserve every encoder weight; no field-value replacements',
        'base_checkpoint':str(args.checkpoint.resolve()),'source_classes':len(characters),'classes':len(new),
        'old_indices_in_new_order':selected,'training_characters_covered':True,
        'uncovered_evaluation_characters':sorted(set(''.join(r['text'] for r in rows if r['split']!='train'))-set(new)),
        'source_dictionary_sha256':hashlib.sha256(args.dictionary.read_bytes()).hexdigest(),
        'dictionary_sha256':hashlib.sha256(dictionary.read_bytes()).hexdigest()}
    (args.output/'vocabulary_mapping.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='old_indices_in_new_order'},indent=2),flush=True)


if __name__=='__main__':main()
