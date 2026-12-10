"""Photometric screen/print interference; image geometry is unchanged."""
import cv2
import numpy as np


def camera_grid(image, rng):
    height,width=image.shape[:2]
    yy,xx=np.mgrid[:height,:width].astype(np.float32)
    angle=float(rng.uniform(-.32,.32))
    u=xx*np.cos(angle)+yy*np.sin(angle)
    v=-xx*np.sin(angle)+yy*np.cos(angle)
    first=2*np.pi*u/float(rng.uniform(1.9,6.5))
    second=2*np.pi*v/float(rng.uniform(2.,7.5))
    # Slowly changing phase creates broad moire bands after resizing/warping.
    first+=float(rng.uniform(-.04,.04))*xx*yy/max(height,1)
    amplitude=float(rng.uniform(5.,24.))
    blurred=cv2.GaussianBlur(image,(3,3),float(rng.uniform(.25,.7))).astype(np.float32)
    for channel in range(3):
        phase=float(rng.uniform(-.6,.6))
        signal=np.sin(first+phase)+np.sin(second-phase)
        blurred[:,:,channel]+=signal*amplitude*float(rng.uniform(.65,1.3))
    return np.clip(blurred,0,255).astype(np.uint8)
