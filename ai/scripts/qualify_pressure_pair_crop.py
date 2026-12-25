#!/usr/bin/env python3
"""Geometry qualification on independently generated pressure text and controls."""
import json,sys,os
from pathlib import Path
import cv2,numpy as np
from pressure_pair_crop import split_pressure_pair
ROOT=Path(__file__).resolve().parents[2]
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 rng=np.random.default_rng(51772);positive=negative=hit=false=0;examples=[]
 for i in range(4096):
  font=int(rng.integers(0,8));size=float(rng.uniform(.75,1.6));thickness=int(rng.integers(1,3));a=str(rng.integers(80,220));b=str(rng.integers(35,140));slash=i%2==0
  text=a+('/' if slash else '')+b
  (w,h),base=cv2.getTextSize(text,font,size,thickness)
  image=np.full((h+base+18,w+18,3),230,np.uint8);color=(155,70,50) if i%3 else (30,30,30)
  cv2.putText(image,text,(9,h+8),font,size,color,thickness,cv2.LINE_AA)
  detected=split_pressure_pair(image) is not None
  if slash:positive+=1;hit+=detected
  else:negative+=1;false+=detected
 report=dict(positive=positive,detected=hit,negative=negative,false_split=false,drive_testdata_used=False)
 (ROOT/'ai/runs/production-completion/pressure_pair_geometry.json').write_text(json.dumps(report,indent=2));print(report)
if __name__=='__main__':main()
