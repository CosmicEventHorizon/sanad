#!/usr/bin/env python3
"""Run PaddleOCR training while retaining just best weights and its metrics.

Exploratory runs do not need optimizer resumption or duplicate epoch snapshots.
This wrapper leaves the checked-out PaddleOCR implementation unmodified.
"""
import runpy
import sys
from pathlib import Path
import paddle
import yaml

ROOT=Path(__file__).resolve().parents[2]
original_save=paddle.save


def save_best_weights(value,path,*args,**kwargs):
    destination=Path(path)
    if destination.suffix=='.pdopt' or destination.parent.name=='best_model':
        return
    if destination.suffix=='.pdparams' and destination.stem!='best_accuracy':
        return
    return original_save(value,path,*args,**kwargs)


if __name__=='__main__':
    # DataLoader workers already run in parallel. Nested OpenCV thread pools
    # made illumination augmentation 3.5x slower in the four-worker benchmark.
    import cv2
    cv2.setNumThreads(1)
    paddle.save=save_best_weights
    script=ROOT/'.tools/PaddleOCR/tools/train.py'
    sys.path.insert(0,str(script.parent.parent))
    config_index=next((i for i,value in enumerate(sys.argv) if value in ['-c','--config']),None)
    config=yaml.safe_load(Path(sys.argv[config_index+1]).read_text()) if config_index is not None else {}
    if config.get('Global',{}).get('freeze_batch_norm_statistics'):
        original_bn_forward=paddle.nn.BatchNorm2D.forward
        def frozen_bn_forward(self,value):
            training=self.training
            self.training=False
            try:return original_bn_forward(self,value)
            finally:self.training=training
        paddle.nn.BatchNorm2D.forward=frozen_bn_forward
    if config.get('Global',{}).get('pipeline_crop_augmentation'):
        import numpy as np
        from ppocr.data.imaug.rec_img_aug import RecAug
        from robust_crop_processing import augment_crop,preprocess_crop,normalize_crop,recolor_handwriting
        def production_augmentation(self,data):
            if np.random.random()<config.get('Global',{}).get('pipeline_ink_recolor_probability',0):
                data['image']=recolor_handwriting(data['image'],np.random.default_rng(int(np.random.randint(0,2**32-1))))
            if np.random.random()<.7:
                rng=np.random.default_rng(int(np.random.randint(0,2**32-1)))
                image=augment_crop(data['image'],rng,float(rng.uniform(.3,1.7)))
                mode=config.get('Global',{}).get('ocr_preprocessing','deskew')
                data['image']=image if mode in ('raw','none') else preprocess_crop(image,mode)
            if np.random.random()<config.get('Global',{}).get('training_ink_view_probability',0):
                # Train illumination invariance without changing the transcription
                # or forcing colour-based foreground extraction on black ink.
                data['image']=normalize_crop(data['image'])
            return data
        RecAug.__call__=production_augmentation
    if config.get('Global',{}).get('ocr_resize_mode')=='stretch':
        from ppocr.data.simple_dataset import MultiScaleDataSet
        original_resize=MultiScaleDataSet.resize_norm_img
        def stretch_resize(self,data,imgW,imgH,padding=True):
            return original_resize(self,data,imgW,imgH,padding=False)
        MultiScaleDataSet.resize_norm_img=stretch_resize
    if config.get('Global',{}).get('d2s_train_image_shape',[3,48,320])[1:]!=[48,320]:
        from paddle_resolution_adapter import install_height_pooling
        install_height_pooling()
    if config.get('Global',{}).get('ctc_only_pilot'):
        from ppocr.losses.rec_multi_loss import MultiLoss
        def ctc_loss_forward(self,predicts,batch):
            return self.loss_funcs['CTCLoss'](predicts['ctc'],batch[:2]+batch[3:])
        MultiLoss.forward=ctc_loss_forward
        from ppocr.modeling.heads.rec_multi_head import MultiHead
        original_init=MultiHead.__init__
        def ctc_init(self,*args,**kwargs):
            original_init(self,*args,**kwargs)
            for name in ['gtc_head','before_gtc','sar_head']:
                layer=getattr(self,name,None)
                if hasattr(layer,'parameters'):
                    for parameter in layer.parameters(): parameter.stop_gradient=True
        def ctc_forward(self,x,targets=None):
            if self.use_pool:
                x=self.pool(x.reshape([0,3,-1,self.in_channels]).transpose([0,3,1,2]))
            encoded=self.ctc_encoder(x)
            output=self.ctc_head(encoded,targets)
            return {'ctc':output,'ctc_neck':encoded} if self.training else output
        MultiHead.__init__=ctc_init
        MultiHead.forward=ctc_forward
    sys.argv=[str(script),*sys.argv[1:]]
    runpy.run_path(str(script),run_name='__main__')
