"""Experimental conservative suppression of periodic camera interference.

Only isolated high-frequency spectral peaks are attenuated. No glyphs are
generated, recognized, thresholded away, or spatially cropped.
"""
import cv2
import numpy as np


def suppress_periodic_noise(image, *, maximum_pairs=12, radius=1.8, prominence=3.5):
    h,w=image.shape[:2]
    if min(h,w)<16: return image.copy(),[]
    pad=16
    padded=cv2.copyMakeBorder(image,pad,pad,pad,pad,cv2.BORDER_REFLECT_101).astype(np.float32)
    ph,pw=padded.shape[:2]
    window=np.outer(np.hanning(ph),np.hanning(pw)).astype(np.float32)
    spectra=np.stack([np.fft.fftshift(np.fft.fft2((padded[:,:,c]-padded[:,:,c].mean())*window)) for c in range(3)])
    power=np.log1p(np.mean(np.abs(spectra)**2,axis=0)).astype(np.float32)
    background=cv2.medianBlur(power,5)
    excess=power-background
    yy,xx=np.mgrid[:ph,:pw]
    fy=(yy-ph//2)/ph; fx=(xx-pw//2)/pw
    high=np.hypot(fx,fy)>.16
    peaks=(excess==cv2.dilate(excess,np.ones((5,5),np.uint8)))&high&(excess>prominence)
    candidates=np.column_stack(np.nonzero(peaks))
    candidates=sorted(candidates,key=lambda p:float(excess[tuple(p)]),reverse=True)
    selected=[]; filtering=np.ones((ph,pw),np.float32)
    for py,px in candidates:
        if len(selected)>=maximum_pairs*2: break
        if any((py-y)**2+(px-x)**2<(radius*3)**2 for y,x in selected): continue
        opposite=((2*(ph//2)-py)%ph,(2*(pw//2)-px)%pw)
        selected.append((int(py),int(px))); selected.append(tuple(map(int,opposite)))
        for cy,cx in [(py,px),opposite]:
            filtering*=1-.95*np.exp(-((yy-cy)**2+(xx-cx)**2)/(2*radius**2))
    if not selected: return image.copy(),[]
    # Filter the unwindowed source. Reflection padding keeps wraparound
    # changes outside the returned crop; DC and broad stroke spectra survive.
    result=padded.copy()
    for c in range(3):
        spectrum=np.fft.fftshift(np.fft.fft2(padded[:,:,c]))
        result[:,:,c]=np.fft.ifft2(np.fft.ifftshift(spectrum*filtering)).real
    result=np.clip(result[pad:pad+h,pad:pad+w],0,255).astype(np.uint8)
    return result,[{'frequency_y':float((y-ph//2)/ph),'frequency_x':float((x-pw//2)/pw)} for y,x in selected]
