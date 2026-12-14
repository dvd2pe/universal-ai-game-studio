"""Experimental geometry-first reconstruction on real frames (not CUDA-qualified).
No original pixels pasted into candidate; only training RGB contributes to learned field.
Development scores are repeatedly audited, not final unseen test certification."""
import io,json,time,zipfile,tempfile,hashlib,subprocess
from pathlib import Path
import numpy as np
def run(original,priors,field,poses,generation=0,resume=None):
 import cv2,torch
 from gsplat import rasterization
 from scipy.spatial.transform import Rotation
 from scipy.ndimage import distance_transform_edt,binary_erosion
 from skimage.metrics import structural_similarity
 from autonomous_vector_hud import State,render_hud
 import torch.nn.functional as F
 start=time.monotonic();torch.manual_seed(42+generation);rng=np.random.default_rng(42);cv2.setNumThreads(1);torch.set_num_threads(2)
 assert torch.cuda.is_available()
 a=np.load(io.BytesIO(priors),allow_pickle=False);b=np.load(io.BytesIO(field),allow_pickle=False)
 ids=a["frame_ids"];D=a["depth"];H,W=D.shape[1:];K=b["K"];E=b["E"];N=24
 train=[0,3,6,13,16,19];val=9;dev=[i for i in range(N) if i not in train+[val]]
 assert K.shape==(N,3,3) and E.shape==(N,4,4) and len(poses)==N
 poses=np.asarray(poses,float);assert poses.shape==(N,4)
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
 good=[];hud=np.zeros((H,W),bool);hud[8:64,2:121]=True;hud[8:64,369:489]=True;hud[7:31,205:300]=True;hud[182:238,15:72]=True
 for m in masks:
  g=~cv2.dilate(m.astype(np.uint8),np.ones((9,9),np.uint8)).astype(bool)
  g[:int(H*.23),:int(W*.30)]=False;g[:int(H*.25),int(W*.38):]=False;g[int(H*.70):,:int(W*.20)]=False
  good.append(g)
 good=np.stack(good);stat_roi=np.stack([binary_erosion(g,iterations=5) for g in good]);car_roi=np.stack([binary_erosion(m,iterations=5) for m in masks])
 R=Rotation.from_euler("y",poses[:,3]).as_matrix();yy,xx=np.mgrid[:H,:W];P=[];C=[];S=[]
 # Construct canonical vehicle from independent training depth/color observations.
 for i in train:
  j=int(np.where(ids==i)[0][0]);z=D[j];g=binary_erosion(masks[i],iterations=2)&np.isfinite(z)&(z>.05)&(z<8)
  xyz=np.c_[(xx[g]+.5-K[i,0,2])*z[g]/K[i,0,0],(yy[g]+.5-K[i,1,2])*z[g]/K[i,1,1],z[g]]
  world=(xyz-E[i,:3,3])@E[i,:3,:3]
  P.append((world-poses[i,:3])@R[i]);C.append(refs[i][g]/255.);S.append(z[g]/K[i,0,0])
 P=np.concatenate(P);C=np.concatenate(C);S=np.concatenate(S)
 # Reject gross depth outliers in canonical space, retain measured samples.
 med=np.median(P,axis=0);radius=np.linalg.norm(P-med,axis=1);keep=radius<=np.quantile(radius,.96);P,C,S=P[keep],C[keep],S[keep]
 cells,ix=np.unique(np.floor(P/.003).astype(np.int32),axis=0,return_inverse=True);cnt=np.bincount(ix)
 pos=np.stack([np.bincount(ix,weights=P[:,j])/cnt for j in range(3)],1)
 color=np.stack([np.bincount(ix,weights=C[:,j])/cnt for j in range(3)],1);scale=np.bincount(ix,weights=S)/cnt
 if len(pos)>40000:
  sel=rng.choice(len(pos),40000,replace=False);pos,color,scale=pos[sel],color[sel],scale[sel]
 n=len(pos);assert n>100
 T=lambda x:torch.as_tensor(x,device="cuda",dtype=torch.float32)
 param=lambda x:torch.nn.Parameter(T(x).clone())
 logit=lambda x:torch.logit(T(x).clamp(.015,.985))
 sm=param(b["means"]);sq=param(b["quats"]);sl=param(np.log(np.maximum(b["scales"],1e-6)));sc=torch.nn.Parameter(logit(b["colors"]));so=torch.nn.Parameter(logit(b["opacity"]))
 cm=param(pos);cq=param(np.tile([1.,0.,0.,0.],(n,1)));cl=param(np.repeat(np.log(np.clip(scale*1.35,.0008,.025))[:,None],3,1));cc=torch.nn.Parameter(logit(color));co=param(np.full(n,1.5))
 static=[sm,sq,sl,sc,so];car=[cm,cq,cl,cc,co];allp=static+car
 sm0=sm.detach().clone();cm0=cm.detach().clone()
 Kt=T(K);Et=T(E);target=T(refs)/255
 # Only training anchors are optimized. Validation/development poses interpolate
 # corrections without fitting their RGB. Keep first camera anchor fixed.
 anchors=np.asarray(train,float)
 weights=np.stack([np.interp(np.arange(N),anchors,np.eye(len(train))[j]) for j in range(len(train))],axis=1)
 wt=T(weights);cam=param(np.zeros((len(train),6)));veh=param(np.zeros((len(train),4)))
 allp.extend([cam,veh])
 base_yaw=T(poses[:,3]);base_pos=T(poses[:,:3])
 anchor_mask=T(np.r_[0.,np.ones(len(train)-1)])[:,None]
 def camera(i):
  d=wt[i]@(cam*anchor_mask);u,v,w=d[:3].unbind()
  z=u*0
  skew=torch.stack((z,-w,v,w,z,-u,-v,u,z)).reshape(3,3)
  top=torch.cat((torch.matrix_exp(skew),d[3:,None]),dim=1)
  correction=torch.cat((top,T([[0.,0.,0.,1.]])),dim=0)
  return correction@Et[i]
 def vehicle_pose(i):
  d=wt[i]@veh;y=base_yaw[i]+d[3]
  c,s=torch.cos(y),torch.sin(y);z=c*0;o=z+1
  rot=torch.stack((c,z,s,z,o,z,-s,z,c)).reshape(3,3)
  return rot,base_pos[i]+d[:3],y
 def structure(rgb,truth,mask):
  x=rgb.permute(2,0,1)[None];y=truth.permute(2,0,1)[None]
  avg=lambda a:F.avg_pool2d(a,7,1,3)
  mx,my=avg(x),avg(y);vx=(avg(x*x)-mx*mx).clamp_min(0);vy=(avg(y*y)-my*my).clamp_min(0)
  cov=avg(x*y)-mx*my
  ss=((2*mx*my+.0001)*(2*cov+.0009))/((mx.square()+my.square()+.0001)*(vx+vy+.0009))
  valid=(avg(mask.permute(2,0,1)[None])>.999).float()
  return ((1-ss)*valid).sum()/(valid.sum()*3).clamp_min(1)
 def smooth(p):
  return (p[1:]-p[:-1]).square().mean()+.1*p.square().mean()
 staticmask=T(good)[...,None];carmask=T(masks)[...,None]
 def worldquat(yaw):
  w,x,y,z=cq.unbind(1);u=torch.cos(yaw/2);v=torch.sin(yaw/2)
  return torch.stack((u*w-v*y,u*x+v*z,u*y+v*w,u*z-v*x),1)
 def render(i,onlycar=False,onlystatic=False):
  rot,translation,yaw=vehicle_pose(i);m=cm@rot.T+translation;q=worldquat(yaw)
  if onlystatic: means,quats,ls,colors,opacity=sm,sq,sl,sc,so
  elif onlycar: means,quats,ls,colors,opacity=m,q,cl,cc,co
  else: means,quats,ls,colors,opacity=torch.cat((sm,m)),torch.cat((sq,q)),torch.cat((sl,cl)),torch.cat((sc,cc)),torch.cat((so,co))
  return rasterization(means,quats,ls.clamp(-8,-2.8).exp(),opacity.sigmoid(),colors.sigmoid(),camera(i)[None],Kt[i:i+1],W,H,packed=True,render_mode="RGB")
 def candidate(i):
  # Foreground and background render independently; a bad vehicle depth
  # must not suppress the existing static field.
  with torch.no_grad():
   x,alpha,_=render(i,onlystatic=True)
   fg,fa,_=render(i,onlycar=True)
  im=np.round(x[0].clamp(0,1).cpu().numpy()*255).astype(np.uint8);al=alpha[0,:,:,0].cpu().numpy()
  missing=al<.12
  if missing.any() and (~missing).any():
   indices=distance_transform_edt(missing,return_distances=False,return_indices=True);f=cv2.GaussianBlur(im[tuple(indices)],(0,0),2);im[missing]=f[missing]
  alpha_car=fa[0].clamp(0,1).cpu().numpy()
  car_rgb=fg[0].clamp(0,1).cpu().numpy()
  im=np.round(np.clip(car_rgb+(1-alpha_car)*im/255.,0,1)*255).astype(np.uint8)
  state=State(minute=21*60+35+int((i+1.5)/4.3),hint="brake" if i==0 else "handbrake" if i<18 else "storm",yaw=float(vehicle_pose(i)[2].detach().cpu()))
  return render_hud(im,state)
 def score(i):
  im=candidate(i);s,m=structural_similarity(refs[i],im,channel_axis=2,data_range=255,gaussian_weights=True,sigma=1.5,use_sample_covariance=False,full=True);m=m.mean(2)
  return {"frame":i,"full":float(s),"static":float(m[stat_roi[i]].mean()),"vehicle":float(m[car_roi[i]].mean()),"hud":float(m[hud].mean())}
 def audit():
  rows=[score(i) for i in dev];means={k:float(np.mean([r[k] for r in rows])) for k in ("full","static","vehicle","hud")}
  return {"validation":score(val),"means":means,"rows":rows}
 def snap():return [v.detach().cpu().clone() for v in allp]
 def restore(ss):
  with torch.no_grad():
   for v,c in zip(allp,ss):
    v.grad=None
    if v.shape!=c.shape:v.data=c.to("cuda").clone()
    else:v.copy_(c.to("cuda"))
 # Reload the exact previous accepted checkpoint, with matching camera and pose identities.
 names=["static_means","static_quats","static_log_scales","static_color_logits","static_opacity_logits","vehicle_means","vehicle_quats","vehicle_log_scales","vehicle_color_logits","vehicle_opacity_logits","camera_anchor_delta","vehicle_anchor_delta"]
 if resume is not None:
  prev=np.load(io.BytesIO(resume),allow_pickle=False)
  assert np.array_equal(prev["K"],K) and np.array_equal(prev["E"],E) and np.array_equal(prev["poses"],poses)
  restore([torch.from_numpy(prev[k]) if k in prev else p.detach().cpu().clone() for k,p in zip(names,allp)])
  print("AUTONOMOUS_CHECKPOINT_RESUMED",generation,flush=True)
 # Grow only from training RGB-D residuals; development pixels never seed points.
 def grow(which):
  with torch.no_grad():
   xyzs=[];rgbs=[];sizes=[]
   for i in train:
    j=int(np.where(ids==i)[0][0]);z=D[j]
    pred,alpha,_=render(i,onlycar=which=="vehicle",onlystatic=which=="static")
    err=(pred[0]-target[i]).abs().mean(-1).cpu().numpy()
    allowed=(binary_erosion(masks[i],iterations=2) if which=="vehicle" else good[i])&np.isfinite(z)&(z>.05)&(z<8)
    allowed &= (yy%3==0)&(xx%3==0)
    indices=np.flatnonzero(allowed)
    if not len(indices):continue
    values=err.ravel()[indices];indices=indices[values>=max(.10,float(np.quantile(values,.85)))]
    if not len(indices):continue
    indices=indices[np.argsort(err.ravel()[indices],kind="stable")[-768:]]
    y,x=np.unravel_index(indices,(H,W));depth=z[y,x]
    xyz=np.c_[(x+.5-K[i,0,2])*depth/K[i,0,0],(y+.5-K[i,1,2])*depth/K[i,1,1],depth]
    ec=camera(i).detach().cpu().numpy();world=(xyz-ec[:3,3])@ec[:3,:3]
    if which=="vehicle":
     rot,trans,_=vehicle_pose(i);world=(world-trans.cpu().numpy())@rot.cpu().numpy()
    xyzs.append(world);rgbs.append(refs[i][y,x]/255.);sizes.append(depth/K[i,0,0])
   if not xyzs:return 0
   xyz=np.concatenate(xyzs);rgb=np.concatenate(rgbs);sz=np.concatenate(sizes)
   _,idx=np.unique(np.floor(xyz/.003).astype(np.int64),axis=0,return_index=True)
   idx=np.sort(idx)[:4096];xyz,rgb,sz=xyz[idx],rgb[idx],sz[idx]
   params=car if which=="vehicle" else static
   count=len(xyz)
   additions=[T(xyz),T(np.tile([1.,0.,0.,0.],(count,1))),T(np.repeat(np.log(np.clip(sz*.8,.0008,.025))[:,None],3,1)),logit(rgb),T(np.full(count,-1.5))]
   for p,a in zip(params,additions):
    p.grad=None;p.data=torch.cat((p.detach(),a),dim=0)
   return count
 assert 0<=generation<=11
 # Distinct experimental families; static geometry never optimized jointly
 # with a mistaken car depth. Learning rates and loss balance change by round.
 families=["camera_bundle_refine","vehicle_pose_refine","static_geometry_refine","joint_photometric_structure"]
 performance=np.zeros((4,2),dtype=np.float64)
 if resume is not None and "method_performance" in prev:performance=prev["method_performance"].copy()
 method=generation if generation<4 else int(np.argmax(performance[:,1]))
 family=families[method]
 best=audit();initial=best;winner=snap();history=[];steps=0;stop="NEXT_METHOD"
 def meets(a,threshold):
  return all(r[k]>=threshold for r in a["rows"]+[a["validation"]] for k in ("full","static","vehicle","hud"))
 for round_id in range(1,5):
  if meets(best,.90):
   stop="DIAGNOSTIC_TARGET_REACHED";break
  restore(winner)
  for v in allp:v.requires_grad_(False)
  grown={"static":0,"vehicle":0}
  if method==2 and round_id in (2,3):grown["static"]=grow("static")
  if method==3 and round_id in (2,3):
   grown["vehicle"]=grow("vehicle");grown["static"]=grow("static")
  sm0=sm.detach().clone();cm0=cm.detach().clone()
  factor=[1.,.3,.1,.03][round_id-1]
  if method==0:groups=[{"params":[cam],"lr":.0005*factor}]
  elif method==1:groups=[{"params":[veh],"lr":.001*factor},{"params":[cc,co],"lr":.002*factor}]
  elif method==2:groups=[{"params":[sm],"lr":.00015*factor},{"params":[sq,sl,so],"lr":.001*factor},{"params":[sc],"lr":.003*factor}]
  else:groups=[{"params":[cam,veh],"lr":.0002*factor},{"params":[sm,cm],"lr":.0001*factor},{"params":[sq,sl,so,cq,cl,co,sc,cc],"lr":.001*factor}]
  for g in groups:
   for v in g["params"]:v.requires_grad_(True)
  opt=torch.optim.Adam(groups);tic=time.monotonic()
  for k in range(180):
   i=train[(round_id*180+k)%len(train)];opt.zero_grad()
   g=staticmask[i];c=carmask[i]
   if method in (0,2,3):
    pred,alpha,_=render(i,onlystatic=True);rgb=pred[0]
    static_loss=((rgb-target[i]).abs()*g).sum()/(g.sum()*3).clamp_min(1)
    static_loss=static_loss+.25*structure(rgb,target[i],g)
   else:static_loss=T(0.)
   if method in (1,3):
    pred,alpha,_=render(i,onlycar=True);rgb=pred[0]
    photo=(rgb-target[i]*c).abs().sum()/(c.sum()*3).clamp_min(1)
    shape=(alpha[0,:,:,0]-c[:,:,0]).abs().sum()/c.sum().clamp_min(1)
    vehicle_loss=photo+.7*shape+.25*structure(rgb,target[i],c)
   else:vehicle_loss=T(0.)
   loss=static_loss+vehicle_loss+2*smooth(cam)+2*smooth(veh)+5*(cm-cm0).square().mean()+10*(sm-sm0).square().mean()
   assert torch.isfinite(loss)
   loss.backward()
   for group in groups:
    for p in group["params"]:
     assert p.grad is not None and torch.isfinite(p.grad).all(), "MISSING_OR_INVALID_GEOMETRY_GRADIENT"
   opt.step();steps+=1
   with torch.no_grad():
    cm.copy_(cm0+(cm-cm0).clamp(-.04,.04));sm.copy_(sm0+(sm-sm0).clamp(-.04,.04))
    cam[:,:3].clamp_(-.12,.12);cam[:,3:].clamp_(-.08,.08);cam[0].zero_()
    veh[:,:3].clamp_(-.08,.08);veh[:,3].clamp_(-.25,.25)
  cur=audit();delta=cur["means"]["full"]-best["means"]["full"]
  reg=sum(x["full"]<y["full"]-.005 for x,y in zip(cur["rows"],best["rows"]))
  accepted=delta>1e-5 and cur["validation"]["full"]>=best["validation"]["full"]-.002 and reg==0 and all(cur["means"][k]>=best["means"][k]-.001 for k in ("static","vehicle","hud"))
  row={"round":round_id,"generation":generation,"family":family,"lr_factor":factor,"steps_total":steps,"seconds":time.monotonic()-tic,"candidate":cur["means"],"validation_full":cur["validation"]["full"],"delta_against_best":delta,"regressed_frames":reg,"accepted":accepted,"grown":grown}
  if accepted:best=cur;winner=snap()
  else:restore(winner)
  row["best_full"]=best["means"]["full"];history.append(row);print("AUTONOMOUS_ROUND "+json.dumps(row),flush=True)
 gain=best["means"]["full"]-initial["means"]["full"]
 seconds=max(sum(r["seconds"] for r in history),.001)
 performance[method,0]+=1
 performance[method,1]=gain*60/seconds if gain>=.0005 else 0
 if meets(best,.90):stop="DIAGNOSTIC_TARGET_REACHED"
 elif generation==11:stop="BOUNDED_BUDGET_EXHAUSTED"
 elif generation>=3 and not np.any(performance[:,1]>0):stop="METHODS_EXHAUSTED"
 round_id=len(history)
 restore(winner)
 result={"scope":"actual CUDA static and canonical dynamic vehicle Gaussian fields with independent vector HUD; 24 sampled frames, 17 repeatedly audited development views, no native or unseen gameplay certification","initial":initial,"best":best,"history":history,"generation":generation,"family":family,"rounds":round_id,"steps":steps,"vehicle_gaussians":len(cm),"static_gaussians":len(sm),"elapsed_s":time.monotonic()-start,"gpu":torch.cuda.get_device_name(0),"stop_reason":stop,"diagnostic_goal_reached":stop=="DIAGNOSTIC_TARGET_REACHED","diagnostic_085":meets(best,.85),"delta_full":gain,"delta_full_per_minute":gain*60/seconds,"method_performance":performance.tolist(),"native_goal_reached":False,"production_promoted":False,"reference_v6_full":0.6292889140559499,"beats_v6_mean":best["means"]["full"]>0.6292889140559499}
 out=io.BytesIO()
 with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
  for i in range(N):
   ok,png=cv2.imencode(".png",cv2.cvtColor(candidate(i),cv2.COLOR_RGB2BGR));assert ok;z.writestr(f"render-{i:02}.png",png.tobytes())
  arr=io.BytesIO();np.savez_compressed(arr,**{name:v.detach().cpu().numpy() for name,v in zip(names,allp)},K=K,E=E,poses=poses,method_performance=performance)
  z.writestr("checkpoint.npz",arr.getvalue());z.writestr("report.json",json.dumps(result,indent=2))
 return result,out.getvalue()
