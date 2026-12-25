"""Optional opponent-colour OCR view; the original crop remains available."""
import cv2
import numpy as np

def ink_view(image):
    pixels=image.astype(np.float32);b,g,r=cv2.split(pixels)
    gray=cv2.cvtColor(pixels,cv2.COLOR_BGR2GRAY)
    paper=gray>=np.percentile(gray,85)
    opponent=b-(r+g)*.5
    delta=opponent-np.median(opponent[paper])
    dark=gray<np.percentile(gray,90)-30
    blue=(delta>18)&(gray<235)
    yy,xx=np.where(blue)
    # Printed black rules can be darker than a pale blue pen. Assess coherent
    # coloured strokes directly instead of treating those rules as handwriting.
    if len(xx)>=max(12,gray.size*.015) and np.ptp(yy)>=image.shape[0]*.15:
        normalized=np.clip(255-delta*6,0,255).astype(np.uint8)
        return cv2.cvtColor(normalized,cv2.COLOR_GRAY2BGR),True
    return image,False
