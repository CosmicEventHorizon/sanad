"""Use identical stride/height pooling in training, evaluation and export."""
import paddle.nn.functional as F


def install_height_pooling():
    from ppocr.modeling.backbones.rec_lcnetv3 import PPLCNetV3
    from ppocr.modeling.backbones.rec_lcnetv4 import PPLCNetV4
    def make_forward(original):
        def forward(self,x):
            if self.det: return original(self,x)
            for name in ['conv1','blocks2','blocks3','blocks4','blocks5','blocks6']:
                x=getattr(self,name)(x)
            x=F.avg_pool2d(x,[1,2])
            return x.mean(axis=2,keepdim=True)
        return forward
    for cls in [PPLCNetV3,PPLCNetV4]:
        if getattr(cls,'_sanad_consistent_pooling',False): continue
        # The upstream train path fixes sequence width at 40, whereas its
        # eval path scales width with input resolution. Preserve stride 8
        # in both paths: 320 -> 40 steps, 640 -> 80 steps.
        cls.forward=make_forward(cls.forward)
        cls._sanad_consistent_pooling=True
