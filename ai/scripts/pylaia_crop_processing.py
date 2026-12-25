"""Dedicated black-on-white input view for the original French optical reader."""
import cv2,numpy as np
from ocr_ink_view import ink_view

def prepare_pylaia_crop(image):
 converted,blue=ink_view(image)
 if blue:return converted
 gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);size=max(9,round(min(image.shape[:2])*.4))|1
 background=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,np.ones((size,size),np.uint8))
 contrast=np.maximum(0,background.astype(np.float32)-gray)
 gray=np.clip(255-contrast*255/max(35,float(np.percentile(contrast,99))),0,255).astype(np.uint8)
 return cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
