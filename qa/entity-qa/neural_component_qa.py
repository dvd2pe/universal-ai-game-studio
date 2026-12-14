"""Measured component qualification on six private gameplay checkpoints.
No reference pixels are exported to a public artifact or used as game textures."""
import io,json,time,zipfile,math,gc,os,hashlib
import numpy as np
from PIL import Image
def frames(data):
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  return [np.asarray(Image.open(io.BytesIO(z.read(f"ref-{i}.png"))).convert("RGB")) for i in range(1,7)]
def vision(data):
 import torch,cv2,tempfile
 from pathlib import Path
 result={}; payload={}; imgs=frames(data)
 def cleanup():gc.collect();torch.cuda.empty_cache()
 def measure(name,fn):
  t=time.monotonic()
  try:
   result[name]=dict(fn(),ok=True,seconds=time.monotonic()-t)
  except Exception as e:
   result[name]={"ok":False,"error":type(e).__name__+": "+str(e)[:350],"seconds":time.monotonic()-t}
  cleanup()
 def da3():
  from depth_anything_3.api import DepthAnything3
  model=DepthAnything3.from_pretrained("depth-anything/DA3-BASE").to("cuda").eval()
  with torch.inference_mode(): pred=model.inference(imgs[:4],process_res=504,use_ray_pose=True)
  depth=np.asarray(pred.depth);K=np.asarray(pred.intrinsics);E=np.asarray(pred.extrinsics)
  assert depth.shape[0]==4 and K.shape==(4,3,3) and E.shape in [(4,3,4),(4,4,4)]
  assert np.isfinite(depth).all() and (depth>0).mean()>.95 and np.isfinite(K).all() and np.isfinite(E).all()
  payload.update(depth=depth,K=K,E=E)
  return {"model":"DA3-BASE","views":4,"depth_shape":list(depth.shape),"positive_fraction":float((depth>0).mean()),"focal_ratios":(K[:,0,0]/K[:,1,1]).tolist(),"camera_translation_span":float(np.ptp(E[:,:3,3],axis=0).max())}
 def sam():
  from sam2.build_sam import build_sam2
  from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
  from huggingface_hub import hf_hub_download
  ck=hf_hub_download("facebook/sam2.1-hiera-tiny","sam2.1_hiera_tiny.pt")
  model=build_sam2("configs/sam2.1/sam2.1_hiera_t.yaml",ck,device="cuda")
  g=SAM2AutomaticMaskGenerator(model,points_per_side=16,points_per_batch=32,min_mask_region_area=64)
  masks=[]
  with torch.inference_mode(),torch.autocast("cuda",dtype=torch.bfloat16):
   for im in imgs[:4]:
    m=g.generate(im);assert m and all(x["segmentation"].shape==im.shape[:2] for x in m)
    masks.append(m)
  # SAM proposals are not semantic IDs, nor tracked across these unsynchronized poses.
  payload["masks"]=np.stack([np.logical_or.reduce([x["segmentation"] for x in m if 64<x["area"]<.1*imgs[0].shape[0]*imgs[0].shape[1]] or [np.zeros(imgs[0].shape[:2],bool)]) for m in masks])
  return {"model":"SAM2.1 tiny","views":4,"proposals":[len(m) for m in masks],"semantic_identity_verified":False}
 def glue():
  from lightglue import LightGlue,DISK
  from lightglue.utils import rbd
  ex=DISK(max_num_keypoints=2048).eval().cuda();ma=LightGlue(features="disk").eval().cuda()
  fs=[]
  with torch.inference_mode():
   for im in imgs[:4]:
    # Remove known HUD area for geometry matching; do not alter accepted images.
    v=im.copy();v[:100]=0;v[350:,:180]=0;v[350:,740:]=0
    fs.append(ex.extract(torch.from_numpy(v).permute(2,0,1).float().cuda()/255))
   rows=[]
   for i in range(3):
    m=ma({"image0":fs[i],"image1":fs[i+1]});a,b,m=[rbd(v) for v in (fs[i],fs[i+1],m)]
    ids=m["matches"];x=a["keypoints"][ids[:,0]].cpu().numpy();y=b["keypoints"][ids[:,1]].cpu().numpy()
    assert len(x)>=8
    F,mask=cv2.findFundamentalMat(x,y,cv2.USAC_MAGSAC,1.5,.999,10000)
    assert F is not None and mask is not None
    mask=mask.ravel().astype(bool)
    rows.append({"pair":[i,i+1],"matches":len(x),"inliers":int(mask.sum()),"inlier_fraction":float(mask.mean())})
    payload[f"matches_{i}"]=np.c_[x[mask],y[mask]]
  assert all(r["inliers"]>=8 for r in rows)
  return {"extractor":"DISK Apache-2.0","pairs":rows,"pose_certified":False}
 measure("DA3",da3);measure("SAM2",sam);measure("LightGlue",glue)
 buf=io.BytesIO();np.savez_compressed(buf,**payload)
 return result,buf.getvalue()
def mesh(data,priors):
 import open3d as o3d,cv2
 from pathlib import Path
 from scipy.spatial import cKDTree
 a=np.load(io.BytesIO(priors),allow_pickle=False);D,K,E=[a[k] for k in ("depth","K","E")]
 # Use original upstream AGS depth edge function, isolated from the training stack.
 import torch,torch.nn.functional as F,ast
 code=Path("/root/ags_export_mesh.py").read_text();tree=ast.parse(code)
 node=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="find_depth_edges")
 ns={"torch":torch,"F":F};exec(compile(ast.Module(body=[node],type_ignores=[]),"upstream_ags_depth_edges","exec"),ns)
 edge=ns["find_depth_edges"]
 # TSDF hypothesis in the model's relative scale. Fit on 3 views, evaluate fourth.
 assert D.ndim==3 and len(D)==4
 depth_scale=float(np.median(D[D>0]));D=D/depth_scale;E=E.copy();E[:,:3,3]/=depth_scale
 V=o3d.pipelines.integration.ScalableTSDFVolume(voxel_length=.012,sdf_trunc=.05,color_type=o3d.pipelines.integration.TSDFVolumeColorType.NoColor)
 counts=[]
 for i in range(3):
  d=D[i].astype(np.float32);h,w=d.shape
  mask=edge(torch.from_numpy(d).cuda(),threshold=.025,dilation_itr=1).cpu().numpy().squeeze()>0
  good=np.isfinite(d)&(d>.05)&(d<8)&~mask
  # Conservative fixed HUD/dynamic foreground exclusion; not ground truth segmentation.
  good[:int(h*.18)]=False;good[int(h*.6):,int(w*.25):int(w*.75)]=False
  d=np.where(good,d,0).astype(np.float32);counts.append(int(good.sum()))
  rgb=o3d.geometry.RGBDImage.create_from_color_and_depth(o3d.geometry.Image(np.zeros((h,w,3),np.uint8)),o3d.geometry.Image(d),depth_scale=1,depth_trunc=8,convert_rgb_to_intensity=False)
  k=K[i];intr=o3d.camera.PinholeCameraIntrinsic(w,h,float(k[0,0]),float(k[1,1]),float(k[0,2]),float(k[1,2]))
  ext=np.eye(4);ext[:3,:4]=E[i][:3,:4]
  V.integrate(rgb,intr,ext)
 m=V.extract_triangle_mesh();v=np.asarray(m.vertices);f=np.asarray(m.triangles)
 assert len(v)>100 and len(f)>100 and np.isfinite(v).all()
 # Compare independent held-out depth unprojection; this is consistency, not ground truth.
 d=D[3];h,w=d.shape;yy,xx=np.mgrid[:h,:w];g=(d>.05)&(d<8)&np.isfinite(d);g[:int(h*.18)]=False;g[int(h*.6):,int(w*.25):int(w*.75)]=False
 k=K[3];p=np.c_[((xx[g]-k[0,2])/k[0,0])*d[g],((yy[g]-k[1,2])/k[1,1])*d[g],d[g]]
 p=(p-E[3][:3,3])@E[3][:3,:3]
 dist=cKDTree(v).query(p[::4])[0]
 assert len(dist)>100 and np.isfinite(dist).all()
 return {"ok":True,"upstream_AGS_depth_edge_filter":True,"fusion":"Open3D TSDF","vertices":len(v),"triangles":len(f),"valid_pixels":counts,"heldout_relative_distance_median":float(np.median(dist)),"heldout_coverage_005":float((dist<=.05).mean()),"full_AGS_training":False,"defold_import_verified":False}
def inverse(data):
 import mitsuba as mi,drjit as dr,optuna
 mi.set_variant("cuda_ad_rgb")
 # Actual differentiable rendering with a fixed independent 3D primitive; target observed wall color.
 # Fit a proxy material to a small observed patch, NOT a full-scene or game SSIM benchmark.
 im=frames(data)[0];target=im[140:200,50:110].mean((0,1))/255.
 scene=mi.load_dict({"type":"scene","integrator":{"type":"prb"},"sensor":{"type":"perspective","to_world":mi.ScalarTransform4f.look_at(origin=[0,0,3],target=[0,0,0],up=[0,1,0]),"film":{"type":"hdrfilm","width":48,"height":48,"rfilter":{"type":"box"}},"sampler":{"type":"independent","sample_count":16}},"light":{"type":"constant","radiance":{"type":"rgb","value":[1,1,1]}},"panel":{"type":"rectangle","to_world":mi.ScalarTransform4f.scale([2,2,1]),"bsdf":{"type":"diffuse","reflectance":{"type":"rgb","value":[.2,.2,.2]}}}})
 params=mi.traverse(scene);key="panel.bsdf.reflectance.value";assert key in params
 opt=mi.ad.Adam(lr=.06);opt[key]=params[key]
 goal=mi.TensorXf(np.broadcast_to(target.astype(np.float32),(48,48,3)).copy())
 losses=[]
 for i in range(30):
  params.update(opt);image=mi.render(scene,params,spp=16,seed=12)
  loss=dr.mean(dr.sqr(image-goal));dr.backward(loss);opt.step();opt[key]=dr.clip(opt[key],.01,.99)
  losses.append(float(loss.array[0] if hasattr(loss,"array") else loss[0]))
 assert np.isfinite(losses).all() and losses[-1]<losses[0]
 params.update(opt);learned=np.array(params[key]).reshape(-1).tolist()
 # Real Optuna optimizer on the same renderer and observed target, not a toy scalar objective.
 optuna.logging.set_verbosity(optuna.logging.WARNING)
 def objective(t):
  rgb=[t.suggest_float(f"c{i}",.02,.98) for i in range(3)];params[key]=mi.Color3f(*rgb);params.update()
  out=mi.render(scene,spp=8,seed=12);v=dr.mean(dr.sqr(out-goal))
  return float(v.array[0] if hasattr(v,"array") else v[0])
 study=optuna.create_study(sampler=optuna.samplers.TPESampler(seed=42),direction="minimize")
 study.enqueue_trial({f"c{i}":.2 for i in range(3)});study.enqueue_trial({f"c{i}":max(.02,min(.98,learned[i])) for i in range(3)})
 study.optimize(objective,n_trials=16)
 assert len(study.trials)==16 and study.best_value<study.trials[0].value
 return {"Mitsuba":{"ok":True,"variant":mi.variant(),"initial_loss":losses[0],"final_loss":losses[-1],"iterations":30,"scope":"single material proxy, actual observed target patch"},"Optuna":{"ok":True,"trials":16,"initial_loss":study.trials[0].value,"best_loss":study.best_value,"scope":"actual Mitsuba renderer material optimization"}}
