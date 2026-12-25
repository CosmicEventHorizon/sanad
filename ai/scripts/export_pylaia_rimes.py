#!/usr/bin/env python3
"""Export the MIT PyLaia/RIMES optical reader to the existing mobile CTC interface.

Architecture follows jpuigcerver/PyLaia (MIT, Joan Puigcerver and contributors).
Model: https://huggingface.co/Teklia/pylaia-rimes . Source notice is copied into
its model bundle. No downloaded model Python is executed.
"""
import argparse,json,hashlib,os,shutil
from pathlib import Path
import torch
from torch import nn
ROOT=Path(__file__).resolve().parents[2]
class Block(nn.Module):
 def __init__(self,ni,no,pool):
  super().__init__();self.conv=nn.Conv2d(ni,no,3,padding=1,bias=False);self.batchnorm=nn.BatchNorm2d(no);self.activation=nn.LeakyReLU();self.pool=nn.MaxPool2d(pool) if pool[0]>0 else nn.Identity()
 def forward(self,x):return self.pool(self.activation(self.batchnorm(self.conv(x))))
class Optical(nn.Module):
 def __init__(self):
  super().__init__();self.conv=nn.Sequential(Block(1,12,[2,2]),Block(12,24,[2,2]),Block(24,48,[0,0]),Block(48,48,[2,2]));self.rnn=nn.LSTM(48*16,256,3,bidirectional=True,dropout=.5);self.linear=nn.Linear(512,100)
 def forward(self,pixels):
  # Input is the app's BGR [-1,1] tensor. PyLaia expects inverted greyscale [0,1].
  gray=(pixels*torch.tensor([.114,.587,.299],device=pixels.device)[None,:,None,None]).sum(1,keepdim=True)
  features=self.conv((1-gray)*.5);sequence=features.permute(3,0,1,2).flatten(2)
  sequence,_=self.rnn(sequence)
  return self.linear(sequence).softmax(-1).permute(1,0,2)
def main():
 p=argparse.ArgumentParser();p.add_argument('--source',type=Path,default=ROOT/'.tools/pylaia-rimes');p.add_argument('--out',type=Path,default=ROOT/'ai/runs/production-completion/pylaia_rimes');a=p.parse_args()
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 torch.set_num_threads(2);a.out.mkdir(exist_ok=False)
 config=json.loads((a.source/'configuration.json').read_text())['kwargs']
 assert config['cnn_num_features']==[12,24,48,48] and config['rnn_layers']==3 and config['image_sequencer']=='none-16' and config['num_output_labels']==100
 state=torch.load(a.source/'state_dict.pt',map_location='cpu',weights_only=True);model=Optical().eval();model.load_state_dict({k.removeprefix('model.'):v for k,v in state.items()},strict=True)
 torch.onnx.export(model,torch.zeros(1,3,128,512),a.out/'recognizer.onnx',input_names=['pixels'],output_names=['probabilities'],dynamic_axes={'pixels':{3:'width'},'probabilities':{1:'time'}},opset_version=17,dynamo=False)
 tokens=(a.source/'tokens.txt').read_text().splitlines();assert tokens[0]=='<ctc>' and tokens[-1]=='<space>' and len(tokens)==100
 (a.out/'ppocrv6_dict.txt').write_text('\n'.join('�' if s=='<unk>' else s for s in tokens[1:-1])+'\n')
 (a.out/'input_configuration.json').write_text(json.dumps(dict(height=128,width=1024,resize_mode='aspect',preprocessing='none',color='BGR',dynamic_width=True,padding_value=1.),indent=2))
 shutil.copy2(a.source/'LICENSE',a.out/'LICENSE.txt');shutil.copy2(a.source/'README.md',a.out/'MODEL_CARD.md')
 (a.out/'source.json').write_text(json.dumps(dict(model=json.loads((a.source/'source.json').read_text()),checkpoint_sha256=hashlib.sha256((a.source/'weights.ckpt').read_bytes()).hexdigest()),indent=2))
 import onnxruntime as ort,numpy as np
 options=ort.SessionOptions();options.intra_op_num_threads=2;session=ort.InferenceSession(str(a.out/'recognizer.onnx'),options,providers=['CPUExecutionProvider']);errors=[]
 for width in [128,512,1024]:
  pixels=np.random.default_rng(width).uniform(-1,1,(1,3,128,width)).astype(np.float32)
  with torch.no_grad():expected=model(torch.from_numpy(pixels)).numpy()
  actual=session.run(None,{'pixels':pixels})[0];difference=float(np.max(np.abs(expected-actual)));assert difference<.001,difference;errors.append(dict(width=width,max_difference=difference))
 (a.out/'parity.json').write_text(json.dumps(errors,indent=2));print(json.dumps(dict(bytes=(a.out/'recognizer.onnx').stat().st_size,parity=errors)),flush=True)
if __name__=='__main__':main()
