import cv2
import numpy as np

CM_PER_PIXEL = 0.025

def analyze_fibroid(mask):

    mask = (mask > 0.5).astype(np.uint8) * 255

    contours,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)

    if len(contours)==0:
        return None

    cnt = max(contours,key=cv2.contourArea)

    if len(cnt)<5:
        return None

    ellipse = cv2.fitEllipse(cnt)

    (cx,cy),(major_axis,minor_axis),angle = ellipse

    length_cm = major_axis * CM_PER_PIXEL
    width_cm  = minor_axis * CM_PER_PIXEL
    area_cm2 = length_cm * width_cm
    x,y,w,h = cv2.boundingRect(cnt)
    
    return x,y,w,h,length_cm,width_cm,area_cm2