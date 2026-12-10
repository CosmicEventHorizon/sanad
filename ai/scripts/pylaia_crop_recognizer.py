"""Minimal tensor-only PyLaia RIMES reader, preserving the upstream layout.

Adapted from https://github.com/jpuigcerver/PyLaia (MIT).
Copyright (c) 2017 Joan Puigcerver. License: ../third_party/PyLaia_LICENSE.txt
The published model uses grayscale, height 128, aspect ratio preserved.
"""
import collections
import itertools
import math
import pickle
import types
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn


class MetadataUnpickler(pickle.Unpickler):
    """Read old training metadata without installing its training framework."""
    def find_class(self,module,name):
        if module=='jsonargparse.typing':
            if name in {'PositiveInt','NonNegativeInt'}: return int
            if name in {'NonNegativeFloat','ClosedUnitInterval'}: return float
        if module=='laia.common.arguments' and name=='Monitor': return str
        if (module,name) in {
            ('pytorch_lightning.callbacks.model_checkpoint','ModelCheckpoint'),
            ('pytorch_lightning.callbacks.early_stopping','EarlyStopping')}:
            return type(name,(),{})
        allowed={('torch._utils','_rebuild_tensor_v2'),('torch','FloatStorage'),
            ('torch','LongStorage'),('collections','OrderedDict'),
            ('torch.nn.modules.activation','LeakyReLU'),('torch.nn.modules.rnn','LSTM')}
        if (module,name) not in allowed:
            raise pickle.UnpicklingError('Unsupported checkpoint global: '+module+'.'+name)
        return super().find_class(module,name)


def legacy_load(path):
    module=types.ModuleType('sanad_legacy_metadata')
    module.Unpickler=MetadataUnpickler
    return torch.load(path,map_location='cpu',weights_only=False,pickle_module=module)


class ConvBlock(nn.Module):
    def __init__(self,inputs,outputs,pool):
        super().__init__()
        self.conv=nn.Conv2d(inputs,outputs,3,padding=1,bias=False)
        self.batchnorm=nn.BatchNorm2d(outputs)
        self.activation=nn.LeakyReLU()
        self.pool=nn.MaxPool2d(2) if pool else nn.Identity()

    def forward(self,x):
        return self.pool(self.activation(self.batchnorm(self.conv(x))))


class RimesCRNN(nn.Module):
    def __init__(self,channels=1,labels=100):
        super().__init__()
        self.conv=nn.Sequential(ConvBlock(channels,12,True),ConvBlock(12,24,True),
            ConvBlock(24,48,False),ConvBlock(48,48,True))
        self.rnn=nn.LSTM(48*16,256,3,dropout=.5,bidirectional=True)
        self.linear=nn.Linear(512,labels)

    def forward(self,x,lengths=None):
        x=self.conv(x)
        n,c,h,w=x.shape
        x=x.permute(3,0,1,2).contiguous().view(w,n,h*c)
        x=nn.functional.dropout(x,p=.5,training=self.training)
        if lengths is not None:
            x=nn.utils.rnn.pack_padded_sequence(x,lengths.cpu(),enforce_sorted=False)
        x,_=self.rnn(x)
        if lengths is not None:
            x,_=nn.utils.rnn.pad_packed_sequence(x)
        x=nn.functional.dropout(x,p=.5,training=self.training)
        return self.linear(x)


def prepare_rgb_input(image,max_width=2048):
    """Candidate training/inference input; OpenCV resize matches Android."""
    width=max(32,min(max_width,math.ceil(128*image.shape[1]/image.shape[0])))
    rgb=cv2.cvtColor(cv2.resize(image,(width,128),interpolation=cv2.INTER_LINEAR),cv2.COLOR_BGR2RGB)
    return torch.from_numpy((1-rgb.astype(np.float32)/255).transpose(2,0,1).copy())


class PylaiaRecognizer:
    def __init__(self,path,device=None):
        torch.set_num_threads(4)
        self.device=device or ('cuda' if torch.cuda.is_available() else 'cpu')
        path=Path(path)
        self.candidate=(path/'best.pt').exists()
        if self.candidate:
            saved=torch.load(path/'best.pt',map_location='cpu',weights_only=True)
            self.characters=dict(enumerate(saved['characters']))
            self.model=RimesCRNN(channels=3,labels=len(self.characters))
            self.model.load_state_dict(saved['state_dict'],strict=True)
            self.model.to(self.device).eval()
            return
        self.characters={int(index):(' ' if symbol=='<space>' else '' if symbol=='<ctc>' else symbol)
            for symbol,index in [line.rsplit(' ',1) for line in (path/'syms.txt').read_text().splitlines()]}
        state=legacy_load(path/'weights.ckpt')['state_dict']
        state={key.removeprefix('model.'):value for key,value in state.items()}
        self.model=RimesCRNN()
        self.model.load_state_dict(state,strict=True)
        self.model.to(self.device).eval()

    def prepare(self,image):
        if self.candidate:return prepare_rgb_input(image)[None].to(self.device)
        from PIL import Image,ImageOps
        gray=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)).convert('L')
        gray=ImageOps.invert(gray)
        width=max(8,128*gray.width//gray.height)
        gray=gray.resize((width,128),Image.Resampling.LANCZOS)
        return torch.from_numpy(np.asarray(gray).astype(np.float32)/255)[None,None].to(self.device)

    @torch.inference_mode()
    def recognize(self,image):
        ids=self.model(self.prepare(image))[:,0].argmax(-1).cpu().tolist()
        return ''.join(self.characters[index] for index,group in itertools.groupby(ids) if index).strip()
