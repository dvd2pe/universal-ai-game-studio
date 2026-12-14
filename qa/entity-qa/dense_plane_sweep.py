"""Calibrated multiview plane-sweep depth on CUDA. Independent static geometry hypothesis."""
import json,struct,zipfile,subprocess,hashlib,io,tempfile,time
from pathlib import Path
import numpy as np
def model(z):
 n,cid,typ,w,h,fx,fy,cx,cy=struct.unpack("<QiiQQdddd",z.read("models/0/cameras.bin"))
 assert n==1 and typ==1 and (w,h)==(960,490)
 K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1]],dtype=float)
 raw=z.read("models/0/images.bin");n=struct.unpack_from("<Q",raw)[0];off=8;cams={}
 for _ in range(n):
  v=struct.unpack_from("<i7di",raw,off);off+=64
  iid,a,b,c,d,tx,ty,tz,cam=v;assert cam==cid
  R=np.array([[1-2*(c*c+d*d),2*(b*c-a*d),2*(b*d+a*c)],[2*(b*c+a*d),1-2*(b*b+d*d),2*(c*d-a*b)],[2*(b*d-a*c),2*(c*d+a*b),1-2*(b*b+c*c)]])
  t=np.array([tx,ty,tz]);end=raw.index(b"\0",off);name=raw[off:end].decode();off=end+1
  count=struct.unpack_from("<Q",raw,off)[0];off+=8
  obs=np.frombuffer(raw,dtype=np.dtype([("x","<f8"),("y","<f8"),("pid","<i8")]),count=count,offset=off).copy();off+=24*count
  cams[name]=(R,t,obs,set(map(int,obs["pid"][obs["pid"]>=0])))
 assert off==len(raw)
 raw=z.read("models/0/points3D.bin");n=struct.unpack_from("<Q",raw)[0];off=8;points={}
 for _ in range(n):
  v=struct.unpack_from("<Q3d3BdQ",raw,off);off+=51;points[int(v[0])]=np.asarray(v[1:4]);off+=8*v[-1]
 assert off==len(raw)
 return K,cams,points
def reconstruct(original,geometry):
 import cupy as cp,cv2
 from cupyx.scipy.ndimage import map_coordinates,uniform_filter
 start=time.perf_counter();cv2.setNumThreads(1)
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/"frames").mkdir()
  with zipfile.ZipFile(io.BytesIO(original)) as z:
   r=json.loads(z.read("report.json"));v=z.read("video/"+r["video"]["name"]);(p/"source.webm").write_bytes(v)
  with zipfile.ZipFile(io.BytesIO(geometry)) as z:
   receipt=json.loads(z.read("geometry-receipt.json"));K,cams,points=model(z)
  assert hashlib.sha256(v).hexdigest()==r["video"]["sha256"]==receipt["video_sha256"]
  s,e=receipt["window_seconds"]
  subprocess.run(["ffmpeg","-v","error","-ss",str(s),"-i",str(p/"source.webm"),"-t",str(e-s),"-vf","fps=1.5,crop=960:490:0:0","-threads","2",str(p/"frames/%04d.png")],check=True)
  imgs={}
  for name in sorted(cams):
   im=cv2.imread(str(p/"frames"/name));assert im is not None and im.shape[:2]==(490,960)
   g=cv2.resize(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),(480,245),interpolation=cv2.INTER_AREA).astype(np.float32)/255
   imgs[name]=g
 # Scale pinhole to half-resolution pixel center coordinates.
 K=K.copy();K[:2,:]*=.5;K[0,2]-=.25;K[1,2]-=.25
 names=sorted(cams);centers={n:-cams[n][0].T@cams[n][1] for n in names}
 anchors=[names[i] for i in np.linspace(5,len(names)-6,6,dtype=int)]
 H,W=245,480;xx,yy=np.meshgrid(np.arange(W),np.arange(H))
 ray=np.stack([(xx-K[0,2])/K[0,0],(yy-K[1,2])/K[1,1],np.ones_like(xx)],axis=0).astype(np.float32)
 validmask=np.ones((H,W),bool)
 for x0,y0,x1,y1 in [(0,0,265,105),(385,0,600,60),(700,0,959,135),(0,340,170,489),(740,365,959,489),(245,245,650,489)]:validmask[y0//2:y1//2+1,x0//2:x1//2+1]=False
 rays=cp.asarray(ray.reshape(3,-1));static=cp.asarray(validmask);gimgs={n:cp.asarray(im) for n,im in imgs.items()}
 depths={};masks={};rows=[]
 for name in anchors:
  R,t,obs,tracks=cams[name]
  # Deterministic support selection by shared observations and nonzero parallax.
  candidates=[]
  for n in names:
   if n==name:continue
   common=len(tracks&cams[n][3]);base=float(np.linalg.norm(centers[n]-centers[name]))
   if common>=15 and base>1e-4:candidates.append((common*min(base,.5),n,base,common))
  support=sorted(candidates,reverse=True)[:4];assert len(support)>=2,(name,len(support))
  pids=sorted(tracks&points.keys());P=np.stack([points[i] for i in pids]);z=(P@R.T+t)[:,2];z=z[z>0]
  assert len(z)>=20
  lo=max(.01,float(np.quantile(z,.05))*.7);hi=float(np.quantile(z,.95))*1.5
  assert hi>lo
  planes=np.linspace(1/hi,1/lo,80,dtype=np.float32);planes=1/planes
  ref=gimgs[name];ref_hp=ref-uniform_filter(ref,size=5);vol=[]
  transforms=[]
  for _,n,base,common in support:
   Q,u,*_=cams[n];A=Q@R.T;B=u-A@t
   transforms.append((cp.asarray(A.astype(np.float32))@rays,cp.asarray(B.astype(np.float32))[:,None],gimgs[n],gimgs[n]-uniform_filter(gimgs[n],size=5)))
  for depth in planes:
   costs=[]
   for Ar,B,source,source_hp in transforms:
    xyz=Ar*depth+B;z=xyz[2];safe=cp.maximum(z,1e-6)
    u=xyz[0]/safe*K[0,0]+K[0,2];v=xyz[1]/safe*K[1,1]+K[1,2]
    ok=((z>0)&(u>=2)&(u<W-3)&(v>=2)&(v<H-3)).reshape(H,W)
    coord=cp.stack([v,u]);sample=map_coordinates(source,coord,order=1,mode="nearest").reshape(H,W);hp=map_coordinates(source_hp,coord,order=1,mode="nearest").reshape(H,W)
    cost=cp.minimum(cp.abs(ref-sample),.25)*.35+cp.minimum(cp.abs(ref_hp-hp),.15)
    costs.append(uniform_filter(cp.where(ok,cost,1.),size=5))
   costs=cp.sort(cp.stack(costs),axis=0);vol.append((costs[0]+costs[1])*.5)
  V=cp.stack(vol);best=cp.argmin(V,axis=0);bestcost=cp.take_along_axis(V,best[None],axis=0)[0]
  far=cp.abs(cp.arange(len(planes))[:,None,None]-best[None])>=3;second=cp.min(cp.where(far,V,cp.inf),axis=0)
  texture=uniform_filter(cp.abs(ref_hp),size=5)
  conf=(second-bestcost)/cp.maximum(second,1e-6)
  mask=static&(texture>.008)&(bestcost<.07)&(conf>.06)&(best>0)&(best<len(planes)-1)
  depth=cp.asarray(planes)[best];depths[name]=cp.asnumpy(depth);masks[name]=cp.asnumpy(mask)
  rows.append({"anchor":name,"support":[{"view":n,"baseline_arbitrary_units":b,"shared_sparse_tracks":c} for _,n,b,c in support],"depth_range":[lo,hi],"raw_confident_pixels":int(mask.sum()),"static_pixels":int(validmask.sum())})
  del V,vol,far,best,bestcost,second,conf,texture,depth,mask
  cp.get_default_memory_pool().free_all_blocks()
 # Multiview depth consistency using only measured camera transforms, no frame alignment.
 cloud=[];agreements=[];verified_counts=[]
 for name in anchors:
  R,t,*_=cams[name];depth=depths[name];mask=masks[name];pix=np.flatnonzero(mask.ravel())
  if not len(pix):verified_counts.append(0);continue
  X=(ray.reshape(3,-1)[:,pix]*depth.ravel()[pix][None,:]-t[:,None]);world=R.T@X
  vote=np.zeros(len(pix),int)
  for n in anchors:
   if n==name:continue
   Q,u,*_=cams[n];xyz=Q@world+u[:,None];z=xyz[2];positive=z>0
   uu=np.rint(xyz[0]/np.maximum(z,1e-6)*K[0,0]+K[0,2]).astype(int);vv=np.rint(xyz[1]/np.maximum(z,1e-6)*K[1,1]+K[1,2]).astype(int)
   inside=positive&(uu>=0)&(uu<W)&(vv>=0)&(vv<H)
   idx=np.flatnonzero(inside);idx=idx[masks[n][vv[idx],uu[idx]]]
   if len(idx):
    other=depths[n][vv[idx],uu[idx]];err=np.abs(z[idx]-other)/np.maximum(z[idx],1e-6);ok=err<=.08;vote[idx[ok]]+=1;agreements.extend(err[ok].tolist())
  good=vote>=1;cloud.append(world[:,good].T);verified_counts.append(int(good.sum()))
 cloud=np.concatenate(cloud) if cloud else np.empty((0,3));assert np.isfinite(cloud).all()
 # Deduplicate using a scale-relative grid; preserve arbitrary SfM units.
 if len(cloud):
  extent=np.linalg.norm(np.ptp(cloud,axis=0));voxel=max(extent/1000,1e-6);_,idx=np.unique(np.floor(cloud/voxel).astype(np.int64),axis=0,return_index=True);cloud=cloud[idx]
 r={"scope":"actual CUDA dense multiview static depth candidate, arbitrary scale; no mesh or full-game parity","device":subprocess.check_output(["nvidia-smi","--query-gpu=name","--format=csv,noheader"],text=True).strip(),"video_sha256":receipt["video_sha256"],"anchors":rows,"planes_per_anchor":80,"resolution":[W,H],"raw_confident_pixels":sum(r["raw_confident_pixels"] for r in rows),"cross_view_consistent_points_before_dedup":sum(verified_counts),"dense_points_deduplicated":len(cloud),"median_consistent_relative_depth_error":float(np.median(agreements)) if agreements else None,"elapsed_s":time.perf_counter()-start,"dense_candidate_pass":bool(len(cloud)>1619 and sum(verified_counts)>0),"full_geometry_parity":False}
 out=io.BytesIO();np.save(out,cloud.astype(np.float32),allow_pickle=False)
 return r,out.getvalue()
