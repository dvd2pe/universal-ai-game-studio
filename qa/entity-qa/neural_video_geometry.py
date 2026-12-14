"""Real chronological gameplay: SAM2 video tracking, DA3 cameras/depth,
DISK-LightGlue held-out epipolar evaluation, AGS edge-filtered mesh fusion.
Produces an untextured, scale-relative mesh; does not certify game parity."""
import io,json,time,zipfile,hashlib,subprocess,tempfile,gc,ast
from pathlib import Path
import numpy as np
from PIL import Image
def run(data):
 import torch,cv2,open3d as o3d
 from scipy.spatial.transform import Rotation
 from scipy.optimize import least_squares
 from huggingface_hub import hf_hub_download
 from sam2.build_sam import build_sam2_video_predictor
 from depth_anything_3.api import DepthAnything3
 from lightglue import LightGlue,DISK
 from lightglue.utils import rbd
 t0=time.monotonic();cv2.setNumThreads(2);torch.set_num_threads(2)
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/"frames").mkdir()
  with zipfile.ZipFile(io.BytesIO(data)) as z:
   report=json.loads(z.read("report.json"));v=z.read("video/"+report["video"]["name"])
  sha=hashlib.sha256(v).hexdigest();assert sha==report["video"]["sha256"]
  (p/"source.webm").write_bytes(v)
  # Use actual decoded source frames; no interpolation. 25 nominal source fps.
  subprocess.run(["ffmpeg","-v","error","-ss","234.48","-i",str(p/"source.webm"),"-t","24","-vf","select=not(mod(n\\,25)),crop=960:490:0:0","-vsync","0","-q:v","2",str(p/"frames/%05d.jpg")],check=True)
  paths=sorted((p/"frames").glob("*.jpg"));assert len(paths)>=20
  imgs=[np.asarray(Image.open(q).convert("RGB")) for q in paths]
  H,W=imgs[0].shape[:2];assert (H,W)==(490,960)
  # A single human-inspected vehicle seed; no invented object detections.
  ck=hf_hub_download("facebook/sam2.1-hiera-tiny","sam2.1_hiera_tiny.pt")
  predictor=build_sam2_video_predictor("configs/sam2.1/sam2.1_hiera_t.yaml",ck,device="cuda")
  start=time.monotonic();masks={}
  with torch.inference_mode(),torch.autocast("cuda",dtype=torch.bfloat16):
   st=predictor.init_state(video_path=str(p/"frames"),offload_video_to_cpu=True)
   predictor.add_new_points_or_box(inference_state=st,frame_idx=0,obj_id=1,box=np.array([325,265,580,435],np.float32))
   for idx,ids,logits in predictor.propagate_in_video(st):
    assert list(ids)==[1];masks[idx]=(logits[0,0]>0).cpu().numpy()
  assert len(masks)==len(imgs);areas=[int(masks[i].sum()) for i in range(len(imgs))]
  assert all(100<a<H*W*.55 for a in areas),areas
  ious=[]
  for i in range(1,len(imgs)):
   a,b=masks[i-1],masks[i];ious.append(float((a&b).sum()/max(1,(a|b).sum())))
  tracking={"frames":len(imgs),"object_id":1,"seed_box":[325,265,580,435],"area_range": [min(areas),max(areas)],"adjacent_mask_iou_median":float(np.median(ious)),"seconds":time.monotonic()-start,"semantic_identity_manually_certified":False}
  del predictor,st,logits;gc.collect();torch.cuda.empty_cache()
  # Sample widely separated frames rather than spending on repeated almost identical views.
  ids=np.linspace(0,len(imgs)-1,8,dtype=int).tolist()
  start=time.monotonic();model=DepthAnything3.from_pretrained("depth-anything/DA3-BASE").to("cuda").eval()
  with torch.inference_mode():pred=model.inference([imgs[i] for i in ids],process_res=504,use_ray_pose=True)
  D=np.asarray(pred.depth).astype(np.float32);K=np.asarray(pred.intrinsics).astype(float);E=np.asarray(pred.extrinsics).astype(float)
  assert len(D)==8 and K.shape==(8,3,3) and np.isfinite(D).all() and (D>0).mean()>.95
  E=E[:,:3,:4];assert np.isfinite(E).all()
  depth_scale=float(np.median(D[D>0]));D/=depth_scale;E[:,:,3]/=depth_scale
  h,w=D.shape[1:];depth_time=time.monotonic()-start
  del pred,model;gc.collect();torch.cuda.empty_cache()
  good=[]
  for i in ids:
   q=cv2.resize(masks[i].astype(np.uint8),(w,h),interpolation=cv2.INTER_NEAREST)>0
   q=cv2.dilate(q.astype(np.uint8),np.ones((7,7),np.uint8))>0
   g=~q;g[:int(h*.22),:int(w*.30)]=False;g[:int(h*.14),int(w*.38):]=False;g[int(h*.73):,:int(w*.18)]=False
   good.append(g)
  good=np.stack(good)
  start=time.monotonic();ex=DISK(max_num_keypoints=2048).eval().cuda();ma=LightGlue(features="disk").eval().cuda()
  fs=[]
  with torch.inference_mode():
   for i in ids:
    fs.append(ex.extract(torch.from_numpy(imgs[i].copy()).permute(2,0,1).float().cuda()/255))
  # Evaluate DA3 poses against independent correspondences in source image coordinates.
  Kfull=K.copy();Kfull[:,0,:]*=W/w;Kfull[:,1,:]*=H/h
  def normpix(a,k):
   return np.c_[(a[:,0]-k[0,2])/k[0,0],(a[:,1]-k[1,2])/k[1,1],np.ones(len(a))]
  def residual(R,t,a,b,f):
   S=np.array([[0,-t[2],t[1]],[t[2],0,-t[0]],[-t[1],t[0],0]])
   M=S@R;Ma=a@M.T;Mtb=b@M
   return (Ma*b).sum(1)/np.sqrt((Ma[:,:2]**2).sum(1)+(Mtb[:,:2]**2).sum(1)+1e-12)*f
  pairs=[]
  for i in range(7):
   with torch.inference_mode():m=ma({"image0":fs[i],"image1":fs[i+1]})
   a,b,m=[rbd(v) for v in (fs[i],fs[i+1],m)];idx=m["matches"]
   x=a["keypoints"][idx[:,0]].cpu().numpy();y=b["keypoints"][idx[:,1]].cpu().numpy()
   def valid(x,j):
    u=np.clip((x[:,0]*w/W).astype(int),0,w-1);v=np.clip((x[:,1]*h/H).astype(int),0,h-1);return good[j,v,u]
   keep=valid(x,i)&valid(y,i+1);x,y=x[keep],y[keep]
   if len(x)<30:continue
   F,mask=cv2.findFundamentalMat(x,y,cv2.USAC_MAGSAC,1.5,.999,10000)
   if F is None or mask is None:continue
   inliers=mask.ravel().astype(bool);x,y=x[inliers],y[inliers]
   if len(x)<30:continue
   a,b=normpix(x,Kfull[i]),normpix(y,Kfull[i+1]);f=float((Kfull[i,0,0]+Kfull[i+1,0,0])/2)
   R=E[i+1,:,:3]@E[i,:,:3].T;t=E[i+1,:,3]-R@E[i,:,3];base=float(np.linalg.norm(t))
   if base<1e-5:continue
   t=t/base;z=np.r_[Rotation.from_matrix(R).as_rotvec(),t];hold=np.arange(len(a))%5==0
   def err(z,which):
    u=z[3:];u=u/max(np.linalg.norm(u),1e-9)
    return residual(Rotation.from_rotvec(z[:3]).as_matrix(),u,a[which],b[which],f)
   initial=float(np.median(np.abs(err(z,hold))))
   fit=least_squares(lambda z:err(z,~hold),z,loss="soft_l1",f_scale=1,max_nfev=60)
   final=float(np.median(np.abs(err(fit.x,hold))))
   # Pairwise fit is not a globally consistent camera solve; do not overwrite DA3 poses.
   pairs.append({"pair":[ids[i],ids[i+1]],"static_inliers":len(a),"heldout":int(hold.sum()),"baseline_median_px":initial,"refined_median_px":final,"translation_norm_relative":base})
  assert len(pairs)>=3
  match_time=time.monotonic()-start;del ex,ma,fs;gc.collect();torch.cuda.empty_cache()
  # Exact original AGS edge function (no claim of full gaussian training).
  import torch.nn.functional as F
  tree=ast.parse(Path("/root/ags_export_mesh.py").read_text())
  node=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="find_depth_edges")
  ns={"torch":torch,"F":F};exec(compile(ast.Module(body=[node],type_ignores=[]),"upstream_ags_depth_edges","exec"),ns)
  edge=ns["find_depth_edges"]
  for i in range(len(D)):
   bad=edge(torch.from_numpy(D[i]).cuda(),threshold=.025,dilation_itr=1).cpu().numpy().squeeze()>0
   good[i]&=(~bad)&(D[i]>.05)&(D[i]<8)
  train=[0,1,2,4,5,6];val=3;test=7
  def camera(i):
   ext=np.eye(4);ext[:3,:4]=E[i];k=K[i]
   intr=o3d.camera.PinholeCameraIntrinsic(w,h,float(k[0,0]),float(k[1,1]),float(k[0,2]),float(k[1,2]))
   return ext,intr
  def fuse(voxel):
   volume=o3d.pipelines.integration.ScalableTSDFVolume(voxel_length=voxel,sdf_trunc=voxel*4,color_type=o3d.pipelines.integration.TSDFVolumeColorType.NoColor)
   for i in train:
    ext,intr=camera(i);d=np.where(good[i],D[i],0).astype(np.float32)
    rgb=o3d.geometry.RGBDImage.create_from_color_and_depth(o3d.geometry.Image(np.zeros((h,w,3),np.uint8)),o3d.geometry.Image(d),depth_scale=1,depth_trunc=8,convert_rgb_to_intensity=False)
    volume.integrate(rgb,intr,ext)
   m=volume.extract_triangle_mesh();assert len(m.triangles)>100
   return m
  def evalmesh(m,i):
   ext,_=camera(i);s=o3d.t.geometry.RaycastingScene();s.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(m))
   rays=s.create_rays_pinhole(o3d.core.Tensor(K[i]),o3d.core.Tensor(ext),w,h)
   z=s.cast_rays(rays)["t_hit"].numpy()
   # Open3D pinhole rays have camera-z direction of 1, so t_hit is camera depth.
   target=D[i];valid=good[i];hit=np.isfinite(z)&valid;err=np.abs(z[hit]-target[hit])/np.maximum(target[hit],1e-6)
   return {"valid":int(valid.sum()),"hits":int(hit.sum()),"hit_coverage":float(hit.sum()/max(1,valid.sum())),"relative_error_median":float(np.median(err)) if len(err) else 999.,"coverage_within_5pct":float((err<=.05).sum()/max(1,valid.sum()))}
  start=time.monotonic();rows=[];best=None;bm=None
  for voxel in (.012,.02,.03):
   m=fuse(voxel);s=evalmesh(m,val);s.update(voxel=voxel,triangles=len(m.triangles));rows.append(s)
   if best is None or s["coverage_within_5pct"]>best["coverage_within_5pct"]:best=s;bm=m
  heldout=evalmesh(bm,test);original_faces=len(bm.triangles)
  if original_faces>40000:bm=bm.simplify_quadric_decimation(40000)
  bm.remove_degenerate_triangles();bm.remove_duplicated_triangles();bm.remove_unreferenced_vertices();bm.compute_vertex_normals()
  compact=evalmesh(bm,test);verts=np.asarray(bm.vertices);faces=np.asarray(bm.triangles)
  assert len(faces)>100 and np.isfinite(verts).all()
  # Neutral independent surfaces; no reference RGB baked into the mesh.
  import trimesh
  mesh=trimesh.Trimesh(vertices=verts,faces=faces,process=False)
  (p/"mesh.glb").write_bytes(mesh.export(file_type="glb"));o3d.io.write_triangle_mesh(str(p/"mesh.ply"),bm)
  r={"scope":"chronological original gameplay diagnostic; single seeded vehicle, relative depth, pairwise calibration, no full AGS training or game parity","source_sha256":sha,"source_start_s":234.48,"track":tracking,"depth":{"views":ids,"shape":list(D.shape),"seconds":depth_time,"focal_ratios":(K[:,0,0]/K[:,1,1]).tolist()},"calibration":{"pairs":pairs,"seconds":match_time,"global_pose_promoted":False},"mesh":{"train_views":train,"validation_view":val,"heldout_view":test,"variants":rows,"winner":best,"heldout":heldout,"compact_heldout":compact,"original_triangles":original_faces,"compact_triangles":len(faces),"vertices":len(verts),"seconds":time.monotonic()-start,"defold_import_verified":False},"elapsed_s":time.monotonic()-t0}
  # Export diagnostic track data and predicted geometry only, not original video/frames.
  arr=io.BytesIO();np.savez_compressed(arr,frame_ids=np.asarray(ids),depth=D,K=K,E=E,vehicle_masks=np.stack([masks[i] for i in range(len(imgs))]))
  result=io.BytesIO()
  with zipfile.ZipFile(result,"w",compression=zipfile.ZIP_DEFLATED) as z:
   z.writestr("report.json",json.dumps(r,indent=2));z.write(p/"mesh.glb","mesh.glb");z.write(p/"mesh.ply","mesh.ply");z.writestr("priors.npz",arr.getvalue())
  return r,result.getvalue()
