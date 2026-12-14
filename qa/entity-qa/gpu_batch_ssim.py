"""GPU video metric: batched exact SSIM, tile reduction on GPU, bounded VRAM.
Use approximate FP32 only for exploration after explicit parity qualification.
"""
import numpy as np
W,H=960,490
def gpu_scores(a,b,batch=8,dtype="float64"):
 import cupy as cp
 from cupyx.scipy.ndimage import gaussian_filter
 assert a.shape==b.shape and a.ndim==4 and a.shape[1:]==(H,W,3)
 assert batch in (1,2,4,8,16) and dtype in ("float32","float64")
 frames=[];tiles=[]
 for i in range(0,len(a),batch):
  x=cp.asarray(a[i:i+batch],dtype=dtype);y=cp.asarray(b[i:i+batch],dtype=dtype)
  g=lambda z:gaussian_filter(z,sigma=(0,1.5,1.5,0),truncate=5/1.5,mode="reflect")
  u,v=g(x),g(y)
  va=cp.maximum(0,g(x*x)-u*u);vb=cp.maximum(0,g(y*y)-v*v);cov=g(x*y)-u*v
  m=((2*u*v+6.5025)*(2*cov+58.5225)/((u*u+v*v+6.5025)*(va+vb+58.5225))).mean(axis=3)
  n=len(m)
  # Only aggregate values leave the GPU; no full 960x490 maps transferred.
  t=cp.concatenate([m[:,:480].reshape(n,15,32,30,32).mean(axis=(2,4)).reshape(n,450),m[:,480:].reshape(n,10,30,32).mean(axis=(1,3))],axis=1)
  frames.append(cp.asnumpy(m.mean(axis=(1,2))));tiles.append(cp.asnumpy(t))
  del x,y,u,v,va,vb,cov,m,t
 return np.concatenate(frames),np.concatenate(tiles)
def cpu_scores(a,b):
 import cv2
 cv2.setNumThreads(1)
 f=[];t=[]
 for x,y in zip(a,b):
  x=x.astype(np.float64);y=y.astype(np.float64)
  g=lambda z:cv2.GaussianBlur(z,(11,11),1.5,borderType=cv2.BORDER_REFLECT)
  u,v=g(x),g(y);va,vb=np.maximum(0,g(x*x)-u*u),np.maximum(0,g(y*y)-v*v);cov=g(x*y)-u*v
  m=((2*u*v+6.5025)*(2*cov+58.5225)/((u*u+v*v+6.5025)*(va+vb+58.5225))).mean(2)
  f.append(m.mean());t.append(np.concatenate([m[:480].reshape(15,32,30,32).mean((1,3)).ravel(),m[480:].reshape(10,30,32).mean((0,2))]))
 return np.asarray(f),np.stack(t)
def bands(t):return np.where(t<.8,0,np.where(t<.9,1,2))
def qualify():
 import time,cupy as cp,subprocess
 rng=np.random.default_rng(42);n=24
 a=rng.integers(0,256,(n,H,W,3),dtype=np.uint8)
 a[:,0:100]=90;a[:,100:180]=np.arange(W,dtype=np.uint16)[None,None,:,None]%256
 b=np.clip(a.astype(np.int16)+rng.integers(-18,19,a.shape,dtype=np.int16),0,255).astype(np.uint8)
 b[::3,:,0:240]=a[::3,:,0:240];b[1::3,200:300]=255-b[1::3,200:300]
 t=time.perf_counter();cf,ct=cpu_scores(a,b);cpu=time.perf_counter()-t
 gpu_scores(a[:2],b[:2]);cp.cuda.Stream.null.synchronize()
 rows=[]
 for dtype in ("float64","float32"):
  for batch in (1,4,8,16):
   times=[]
   for _ in range(2):
    t=time.perf_counter();f,v=gpu_scores(a,b,batch,dtype);cp.cuda.Stream.null.synchronize();times.append(time.perf_counter()-t)
   err=float(max(np.max(np.abs(f-cf)),np.max(np.abs(v-ct))))
   mismatches=int((bands(v)!=bands(ct)).sum())
   exact=dtype=="float64" and err<1e-8 and mismatches==0
   rows.append(dict(dtype=dtype,batch=batch,seconds=float(np.median(times)),fps=float(n/np.median(times)),max_abs_error=err,band_mismatches=mismatches,exact_gate_eligible=exact))
   cp.get_default_memory_pool().free_all_blocks()
 valid=[r for r in rows if r["exact_gate_eligible"]]
 assert len(valid)==4
 best=min(valid,key=lambda r:r["seconds"])
 return dict(scope="independent 24-frame RGB fixture; transfers included; not real video",frames=n,tiles=n*480,cpu_seconds=cpu,gpu_device=subprocess.check_output(["nvidia-smi","--query-gpu=name","--format=csv,noheader"],text=True).strip(),results=rows,winner=best,cpu_speedup=cpu/best["seconds"],output_bytes_per_frame=(1+480)*8,full_map_bytes_per_frame=H*W*8)
