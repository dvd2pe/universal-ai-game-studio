"""Qualify MapAnything's Apache checkpoint and its actual geometry output.
Owned procedural multiview fixture; not a GTA calibration acceptance test."""
import tempfile,time
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
def run():
 import torch
 from mapanything.models import MapAnything
 from mapanything.utils.image import load_images
 assert torch.cuda.is_available()
 # Render a non-planar independently authored scene with an exact pinhole camera.
 from scipy.ndimage import gaussian_filter
 with tempfile.TemporaryDirectory() as td:
  rng=np.random.default_rng(42);tex=gaussian_filter(rng.random((128,128)),1)
  yy,xx=np.mgrid[:336,:448];paths=[]
  for i,t in enumerate([-.18,0,.18]):
   x=(xx-224)/390;y=(yy-168)/390
   z=np.where((abs(x*2.7+t)<.55)&(abs(y*2.7)<.45),2.7,4.1)
   X=x*z+t;Y=y*z
   u=np.floor((X+3)*60).astype(int)%128;v=np.floor((Y+3)*60).astype(int)%128
   c=tex[v,u];rgb=np.stack([.3+.6*c,.2+.65*c,.15+.7*c],-1)
   rgb=np.where((z<3)[...,None],rgb*np.array([1,.65,.45]),rgb)
   p=Path(td)/f"{i:02}.png";Image.fromarray((rgb*255).astype(np.uint8)).save(p);paths.append(str(p))
  model=MapAnything.from_pretrained("facebook/map-anything-apache").to("cuda").eval()
  views=load_images(paths)
  torch.cuda.synchronize();start=time.monotonic()
  with torch.inference_mode():
   pred=model.infer(views,memory_efficient_inference=True,minibatch_size=1,use_amp=True,amp_dtype="bf16",apply_mask=True,mask_edges=True)
  torch.cuda.synchronize();elapsed=time.monotonic()-start
  rows=[]
  for p in pred:
   z=p["depth_z"].detach().float().cpu().numpy();k=p["intrinsics"].detach().float().cpu().numpy();c=p["camera_poses"].detach().float().cpu().numpy();m=p["mask"].detach().cpu().numpy().astype(bool)
   assert k.shape==(1,3,3) and c.shape==(1,4,4) and m.shape==z.shape
   assert np.isfinite(k).all() and np.isfinite(c).all() and np.isfinite(z[m]).all() and (z[m]>0).mean()>.95 and m.sum()>100
   rows.append({"valid_pixels":int(m.sum()),"depth_median":float(np.median(z[m])),"focal_ratio":float(k[0,0,0]/k[0,1,1]),"pose_translation":c[0,:3,3].tolist()})
  assert len(rows)==3
  return {"scope":"actual Apache model inference on owned synthetic multiview fixture; absolute scale and original gameplay not certified","views":rows,"gpu":torch.cuda.get_device_name(0),"seconds":elapsed,"peak_memory_bytes":torch.cuda.max_memory_allocated()}
