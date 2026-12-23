"""Android-parity separation of clearly separated lines in an OCR handwriting crop."""
import numpy as np
def split_text_lines(crop):
    b,g,r=crop.astype(np.int16).transpose(2,0,1)
    blue=(b-r>25)&(b-g>12)
    mask=blue if blue.sum()>=20 else (.299*r+.587*g+.114*b<110)
    rows=mask.sum(1);active=rows>=max(2,crop.shape[1]//150)
    bands=[];start=None
    for y in range(len(rows)+1):
        value=y<len(rows) and active[y]
        if value and start is None:start=y
        if not value and start is not None:bands.append((start,y-1));start=None
    substantial=[b-a+1 for a,b in bands if b-a+1>=4]
    if len(substantial)<2:return [crop]
    gap=max(4,sorted(substantial)[len(substantial)//2]//2);merged=[]
    for a,b in bands:
        if merged and a-merged[-1][1]-1<=gap:merged[-1]=(merged[-1][0],b)
        else:merged.append((a,b))
    if not 2<=len(merged)<=4 or any(b-a+1<8 for a,b in merged):return [crop]
    boundaries=[0]+[(merged[i-1][1]+merged[i][0])//2 for i in range(1,len(merged))]+[len(rows)]
    return [crop[a:b] for a,b in zip(boundaries,boundaries[1:])]
