#!/usr/bin/env python3
"""Export the same recognizer at a measured crop resolution instead of fixed 48 px."""
import argparse
import copy
import sys
from pathlib import Path
import paddle
import yaml

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'.tools/PaddleOCR'))
from ppocr.modeling.architectures import build_model
from ppocr.postprocess import build_post_process


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--checkpoint',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--height',type=int,required=True)
    args=parser.parse_args()
    paddle.set_device('gpu:0')
    config=yaml.safe_load(args.config.read_text())
    if config['Global'].get('d2s_train_image_shape',[3,48,320])[1:]!=[48,320]:
        from paddle_resolution_adapter import install_height_pooling
        install_height_pooling()
    decoder=build_post_process(config['PostProcess'],config['Global'])
    count=len(decoder.character)
    architecture=copy.deepcopy(config['Architecture'])
    architecture['return_all_feats']=False
    architecture['Head']['out_channels_list']={'CTCLabelDecode':count,'SARLabelDecode':count+2,'NRTRLabelDecode':count+3}
    model=build_model(architecture)
    model.set_state_dict(paddle.load(str(args.checkpoint)))
    model.eval()
    args.output.mkdir(parents=True,exist_ok=True)
    static=paddle.jit.to_static(model,input_spec=[paddle.static.InputSpec([None,3,args.height,-1],'float32')],full_graph=True)
    paddle.jit.save(static,str(args.output/'inference'))
    (args.output/'input_configuration.json').write_text(__import__('json').dumps({'height':args.height,'width':'dynamic','color':'BGR','normalization':'x/127.5 - 1'},indent=2)+'\n')
    print(args.output,flush=True)


if __name__=='__main__': main()
