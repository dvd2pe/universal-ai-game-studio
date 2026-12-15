"""Independent CPU prototypes, not upstream 2DGS, SuGaR, SHARP or Street Gaussians."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter
from skimage.measure import marching_cubes
from numba import njit

def estimate_normals(p,k=12):
    ds,ids=cKDTree(p).query(p,k=k,workers=2); q=p[ids]-p[ids].mean(1,keepdims=True)
    _,v=np.linalg.eigh(np.einsum('nki,nkj->nij',q,q)/k)
    return v[:,:,0],np.maximum(ds[:,3],1e-5)

@njit
def disc_depth(q,n,s,K,H,W,factor):
    depth=np.full((H,W),np.inf,np.float32); fx,fy,cx,cy=K[0,0],K[1,1],K[0,2],K[1,2]
    for i in range(len(q)):
        x,y,z=q[i]
        if z<=.01:continue
        u=x/z*fx+cx; v=y/z*fy+cy; rad=min(12.,max(1.,factor*s[i]*fx/z)); size=factor*s[i]
        nx,ny,nz=n[i]; d=nx*x+ny*y+nz*z
        for yy in range(max(0,int(v-rad)),min(H,int(v+rad)+2)):
            for xx in range(max(0,int(u-rad)),min(W,int(u+rad)+2)):
                rx=(xx-cx)/fx; ry=(yy-cy)/fy; denom=nx*rx+ny*ry+nz
                if abs(denom)<1e-6:continue
                zz=d/denom
                if zz<=.01 or zz>=depth[yy,xx] or abs(zz-z)>.15*z:continue
                if (rx*zz-x)**2+(ry*zz-y)**2+(zz-z)**2<=size*size:depth[yy,xx]=zz
    return depth

def density_mesh(p,grid=96,sigma=1.1,level=.12):
    lo,hi=np.quantile(p,[.01,.99],axis=0); step=max(hi-lo)/(grid-5); lo=lo-2*step
    shape=np.ceil((hi-lo)/step).astype(int)+3; coords=np.rint((p-lo)/step).astype(int); ok=np.all((coords>=0)&(coords<shape),axis=1)
    vox=np.zeros(tuple(shape),np.float32); np.add.at(vox,tuple(coords[ok].T),1); dens=gaussian_filter(vox,sigma)
    cut=np.quantile(dens[tuple(coords[ok].T)],.9)*level
    v,f,_,_=marching_cubes(dens,float(cut),spacing=(step,step,step)); return v+lo,f

def backproject_depth(depth,K,R,t,mask=None,stride=2):
    h,w=depth.shape; yy,xx=np.indices((h,w)); good=np.isfinite(depth)&(depth>0)&(xx%stride==0)&(yy%stride==0)
    if mask is not None:good &= mask
    rays=np.stack([(xx-K[0,2])/K[0,0],(yy-K[1,2])/K[1,1],np.ones_like(xx)],-1)
    return (rays[good]*depth[good,None]-t)@R,good
