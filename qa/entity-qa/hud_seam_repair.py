"""Candidate-only HUD exclusion seam repair. Never use target pixels at inference.
Qualified only on a decoded V6 comparison, not native renderer output.
"""
import numpy as np
import cv2

def repair(rgb,threshold=18,radius=6,dilate=1):
    if rgb.shape!=(252,504,3) or rgb.dtype!=np.uint8:
        raise ValueError("This experimental geometry is qualified only at 504x252 RGB")
    y,x=np.mgrid[:252,:504]
    radar=(x-43)**2+(y-210)**2<=30**2
    bottom=(y>=171)&(x<112)&~radar
    upper=((x>=200)&(x<=503)&(y>=55)&(y<=72))|((x>=198)&(x<=220)&(y<=62))
    protected=((x>=209)&(x<=300)&(y>=7)&(y<=28))|((x>=367)&(y<=55))
    domain=bottom|(upper&~protected)
    mask=((rgb.max(2)<threshold)&domain).astype(np.uint8)
    if dilate:
        mask=cv2.dilate(mask,np.ones((3,3),np.uint8),iterations=dilate)*domain
    if not mask.any():
        return rgb.copy()
    result=cv2.inpaint(rgb,mask.astype(np.uint8)*255,radius,cv2.INPAINT_TELEA)
    assert np.array_equal(result[~mask.astype(bool)],rgb[~mask.astype(bool)])
    return result

def self_test():
    rgb=np.full((252,504,3),120,dtype=np.uint8)
    rgb[190:220,75:80]=0
    rgb[207:213,40:47]=0
    output=repair(rgb)
    assert output[200,77].mean()>70
    assert np.array_equal(output[207:213,40:47],rgb[207:213,40:47])
    assert np.array_equal(repair(np.full_like(rgb,120)),np.full_like(rgb,120))
    assert np.array_equal(rgb[190:220,75:80],np.zeros((30,5,3),np.uint8))
    print("HUD_SEAM_REPAIR_SELF_TEST_PASS")

if __name__=="__main__":
    self_test()
