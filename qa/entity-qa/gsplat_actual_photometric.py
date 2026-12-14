"""Photometric reconstruction of the actual observed sequence, not a synthetic fixture.
Fit only training RGB; fixed DA3 relative cameras/depth jointly inferred earlier.
Validation selects checkpoint; all other observed RGB remains held out.
No engine promotion, no claim of game-state equivalence."""
import io,json,time,zipfile,tempfile,hashlib,subprocess
from pathlib import Path
import numpy as np
def run(original,priors):
 import cv2,torch,gsplat
 from gsplat import rasterization
 from scipy.spatial.transform import Rotation,Slerp
 from scipy.ndimage import binary_erosion
 from skimage.metrics import structural_similarity
 torch.manual_seed(42);rng=np.random.default_rng(42);torch.set_num_threads(2);cv2.setNumThreads(2)
 assert torch.cuda.is_available()
 start=time.monotonic()
 a=np.load(io.BytesIO(priors),allow_pickle=False);ids=a["frame_ids"];D=a["depth"];K=a["K"];E=a["E"];H,W=D.shape[1:];N=24
 assert list(ids)==[0,3,6,9,13,16,19,23]
 train=[0,3,6,13,16,19];val=9;test=[i for i in range(N) if i not in train+[val]]
 R=Slerp(ids,Rotation.from_matrix(E[:,:,:3]))(np.arange(N)).as_matrix()
 t=np.stack([np.interp(np.arange(N),ids,E[:,i,3]) for i in range(3)],axis=1)
 intr=np.stack([np.interp(np.arange(N),ids,K[:,i,j]) for i in range(3) for j in range(3)],axis=1).reshape(N,3,3)
 ext=np.tile(np.eye(4),(N,1,1));ext[:,:3,:3]=R;ext[:,:3,3]=t
 with tempfile.TemporaryDirectory() as td:
  p=Path(td)
  with zipfile.ZipFile(io.BytesIO(original)) as z:
   rep=json.loads(z.read("report.json"));v=z.read("video/"+rep["video"]["name"])
  assert hashlib.sha256(v).hexdigest()==rep["video"]["sha256"]=="649b97ac00df3edc5c43475f6aff70e679d9835574c721f7c08db8f18087c1f5"
  (p/"source.webm").write_bytes(v)
  subprocess.run(["ffmpeg","-v","error","-ss","234.48","-i",str(p/"source.webm"),"-t","24","-vf","select=not(mod(n\\,25)),crop=960:490:0:0","-vsync","0","-q:v","2",str(p/"%05d.jpg")],check=True)
  frames=sorted(p.glob("*.jpg"));assert len(frames)==24
  refs=np.stack([cv2.cvtColor(cv2.resize(cv2.imread(str(f)),(W,H),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB) for f in frames])
 masks=np.stack([cv2.resize(m.astype(np.uint8),(W,H),interpolation=cv2.INTER_NEAREST)>0 for m in a["vehicle_masks"]])
 good=[]
 for m in masks:
  g=~cv2.dilate(m.astype(np.uint8),np.ones((9,9),np.uint8)).astype(bool)
  g[:int(H*.23),:int(W*.30)]=False;g[:int(H*.25),int(W*.38):]=False;g[int(H*.70):,:int(W*.20)]=False
  good.append(g)
 good=np.stack(good)
 # Fuse training depth into a single spatial field. Never initialize from validation/test RGB.
 P=[];C=[];S=[]
 yy,xx=np.mgrid[:H,:W]
 for i in train:
  j=int(np.where(ids==i)[0][0]);z=D[j];g=good[i]&np.isfinite(z)&(z>.05)&(z<8)
  er=cv2.erode(z,np.ones((3,3),np.uint8));di=cv2.dilate(z,np.ones((3,3),np.uint8));g&=(di-er)/np.maximum(z,1e-6)<.12
  q=np.c_[(xx[g]+.5-intr[i,0,2])*z[g]/intr[i,0,0],(yy[g]+.5-intr[i,1,2])*z[g]/intr[i,1,1],z[g]]
  P.append((q-t[i])@R[i]);C.append(refs[i][g]/255.);S.append(z[g]/intr[i,0,0])
 P=np.concatenate(P);C=np.concatenate(C);S=np.concatenate(S)
 cells,ix=np.unique(np.floor(P/.006).astype(np.int32),axis=0,return_inverse=True);cnt=np.bincount(ix)
 pos=np.stack([np.bincount(ix,weights=P[:,j])/cnt for j in range(3)],1)
 color=np.stack([np.bincount(ix,weights=C[:,j])/cnt for j in range(3)],1)
 scale=np.bincount(ix,weights=S)/cnt
 if len(pos)>160000:
  sel=rng.choice(len(pos),160000,replace=False);pos,color,scale=pos[sel],color[sel],scale[sel]
 n=len(pos);assert n>10000
 T=lambda x:torch.as_tensor(x,device="cuda",dtype=torch.float32)
 base=T(pos);means=torch.nn.Parameter(base.clone());ls=torch.nn.Parameter(T(np.log(np.clip(scale*1.35,.001,.025)))[:,None].repeat(1,3))
 q=torch.nn.Parameter(torch.zeros(n,4,device="cuda"));q.data[:,0]=1
 logits=torch.nn.Parameter(torch.logit(T(color).clamp(.015,.985)));op=torch.nn.Parameter(torch.full((n,),1.5,device="cuda"))
 Kt=T(intr);Et=T(ext);target=T(refs)/255.;mask=T(good)[...,None]
 opt=torch.optim.Adam([{"params":[means],"lr":.0005},{"params":[ls],"lr":.008},{"params":[q],"lr":.001},{"params":[logits],"lr":.025},{"params":[op],"lr":.008}])
 def render(i,mode="RGB"):
  return rasterization(means,q,ls.clamp(-8,-2.8).exp(),op.sigmoid(),logits.sigmoid(),Et[i:i+1],Kt[i:i+1],W,H,packed=True,render_mode=mode)
 def image(i):
  with torch.no_grad():x,alpha,_=render(i)
  return np.round(x[0].clamp(0,1).cpu().numpy()*255).astype(np.uint8),alpha[0,:,:,0].cpu().numpy()
 # Fixed reference ROI, independent of candidate coverage; uncovered pixels count as error.
 def score(i,r):
  s,m=structural_similarity(refs[i],r,channel_axis=2,data_range=255,gaussian_weights=True,sigma=1.5,use_sample_covariance=False,full=True)
  g=binary_erosion(good[i],iterations=5);return {"whole_static_only":float(s),"static":float(m.mean(2)[g].mean()),"valid_pixels":int(g.sum())}
 init={i:score(i,image(i)[0]) for i in test};check=[];winner=None;best=-1
 import torch.nn.functional as F
 def snapshot():return [v.detach().cpu().clone() for v in (means,ls,q,logits,op)]
 for step in range(601):
  if step%100==0:
   im,_=image(val);s=score(val,im)["static"];check.append({"step":step,"validation_static_ssim":s})
   if s>best:best=s;winner=snapshot();win=step
   if step==600:break
  i=train[step%len(train)];j=int(np.where(ids==i)[0][0])
  opt.zero_grad()
  pred,alpha,_=render(i,"RGB+ED")
  rgb=pred[0,:,:,:3];depth=pred[0,:,:,3];g=mask[i]
  photo=((rgb-target[i]).abs()*g).sum()/(g.sum()*3)
  # Local structural term computed only on fully valid static windows.
  x=rgb.permute(2,0,1)[None];y=target[i].permute(2,0,1)[None]
  avg=lambda a:F.avg_pool2d(a,7,1,3)
  mx,my=avg(x),avg(y);vx=(avg(x*x)-mx*mx).clamp_min(0);vy=(avg(y*y)-my*my).clamp_min(0);cov=avg(x*y)-mx*my
  ssim=((2*mx*my+.0001)*(2*cov+.0009))/((mx.square()+my.square()+.0001)*(vx+vy+.0009))
  gm=(avg(g.permute(2,0,1)[None])>.999).float()
  structure=((1-ssim)*gm).sum()/(gm.sum()*3).clamp_min(1)
  z=T(D[j]);dg=(g[:,:,0]>0)&(alpha[0,:,:,0]>.7)&(z>.05)&(z<8)
  geo=((depth[dg]-z[dg]).abs()/z[dg]).mean() if dg.any() else torch.tensor(0.,device="cuda")
  loss=.8*photo+.2*structure+.035*geo+5*(means-base).square().mean()
  assert torch.isfinite(loss)
  loss.backward();opt.step()
  with torch.no_grad():means.copy_(base+(means-base).clamp(-.04,.04))
  if step%100==99:print("PHOTOMETRIC_TRAIN",step+1,float(loss),flush=True)
 with torch.no_grad():
  for v,c in zip((means,ls,q,logits,op),winner):v.copy_(c.to("cuda"))
 rows=[];buf=io.BytesIO()
 with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
  for i in range(N):
   im,alpha=image(i);sc=score(i,im);sc.update(frame=i,split="train" if i in train else "validation" if i==val else "test",alpha_coverage=float((alpha[good[i]]>.5).mean()))
   if i in test:sc["initial_static"]=init[i]["static"];rows.append(sc)
   ok,png=cv2.imencode(".png",cv2.cvtColor(im,cv2.COLOR_RGB2BGR));assert ok;z.writestr(f"render-{i:02}.png",png.tobytes())
  arr=io.BytesIO();np.savez_compressed(arr,means=means.detach().cpu().numpy(),quats=q.detach().cpu().numpy(),scales=ls.detach().clamp(-8,-2.8).exp().cpu().numpy(),colors=logits.detach().sigmoid().cpu().numpy(),opacity=op.detach().sigmoid().cpu().numpy(),K=intr,E=ext)
  z.writestr("field.npz",arr.getvalue())
  r={"scope":"actual gsplat CUDA static photometric fit on observed video; relative DA3 cameras, not synchronized gameplay, no mesh or engine certification","source_sha256":rep["video"]["sha256"],"gaussians":n,"train_observations":len(P),"train":train,"validation":val,"test":test,"steps":600,"selected_step":win,"validation_history":check,"test_initial_static_mean":float(np.mean([x["initial_static"] for x in rows])),"test_final_static_mean":float(np.mean([x["static"] for x in rows])),"test_full_static_only_mean":float(np.mean([x["whole_static_only"] for x in rows])),"test_regressions":sum(x["static"]<x["initial_static"] for x in rows),"rows":rows,"gpu":torch.cuda.get_device_name(0),"seconds":time.monotonic()-start,"peak_memory_bytes":torch.cuda.max_memory_allocated(),"native_promoted":False}
  z.writestr("report.json",json.dumps(r,indent=2))
 return r,buf.getvalue()
