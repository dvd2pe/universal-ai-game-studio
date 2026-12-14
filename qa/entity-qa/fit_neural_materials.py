"""Fit independent shared albedo families on static geometry; no copied texture images."""
import sys,pathlib,zipfile,json,hashlib
import cv2,numpy as np,trimesh
from numba import njit
from sklearn.cluster import KMeans
p=pathlib.Path(sys.argv[1])
a=np.load(p/"priors.npz");D,K,E,ids=[a[k] for k in ("depth","K","E","frame_ids")];h,w=D.shape[1:]
m=trimesh.load(p/"mesh.glb",force="mesh",process=False);V=np.asarray(m.vertices);F=np.asarray(m.faces);C=V[F].mean(1);N=np.asarray(m.face_normals)
with zipfile.ZipFile(p/"original.zip") as z:
 r=json.loads(z.read("report.json"));v=z.read("video/"+r["video"]["name"])
assert hashlib.sha256(v).hexdigest()==r["video"]["sha256"]=="649b97ac00df3edc5c43475f6aff70e679d9835574c721f7c08db8f18087c1f5"
(p/"material-source.webm").write_bytes(v)
@njit(cache=True)
def raster(v,f,h,w):
 z=np.full((h,w),np.inf);idx=np.full((h,w),-1,np.int32)
 for i in range(len(f)):
  a,b,c=v[f[i,0]],v[f[i,1]],v[f[i,2]]
  if min(a[2],b[2],c[2])<=.02:continue
  x0=max(0,int(np.floor(min(a[0],b[0],c[0]))));x1=min(w-1,int(np.ceil(max(a[0],b[0],c[0]))));y0=max(0,int(np.floor(min(a[1],b[1],c[1]))));y1=min(h-1,int(np.ceil(max(a[1],b[1],c[1]))));den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
  if abs(den)<1e-8:continue
  for y in range(y0,y1+1):
   for x in range(x0,x1+1):
    u=((b[1]-c[1])*(x+.5-c[0])+(c[0]-b[0])*(y+.5-c[1]))/den;v2=((c[1]-a[1])*(x+.5-c[0])+(a[0]-c[0])*(y+.5-c[1]))/den;v3=1-u-v2
    if min(u,v2,v3)<-1e-6:continue
    d=1/(u/a[2]+v2/b[2]+v3/c[2])
    if d<z[y,x]:z[y,x]=d;idx[y,x]=i
 return idx,z
labels=KMeans(n_clusters=48,random_state=42,n_init=3,max_iter=80).fit_predict(np.c_[C/np.array([1.,.75,2.]),np.abs(N)*1.5])
light=.35+.65*np.abs(N@(np.array([-.4,-.8,-.5])/np.linalg.norm([-.4,-.8,-.5])))
cap=cv2.VideoCapture(str(p/"material-source.webm"));rgb=[];clusters=[]
for i in [0,1,2,4,5,6]:
 j=ids[i];cap.set(cv2.CAP_PROP_POS_MSEC,(234.48+int(j))*1000);ok,im=cap.read();assert ok
 im=cv2.resize(cv2.cvtColor(im[:490,:960],cv2.COLOR_BGR2RGB),(w,h),interpolation=cv2.INTER_AREA)
 cam=V@E[i,:,:3].T+E[i,:,3];px=cam@K[i].T;xy=np.c_[px[:,:2]/px[:,2:3],cam[:,2]];idx,z=raster(xy,F,h,w)
 mask=cv2.resize(a["vehicle_masks"][j].astype(np.uint8),(w,h),interpolation=cv2.INTER_NEAREST)>0;mask=cv2.dilate(mask.astype(np.uint8),np.ones((7,7),np.uint8))>0;g=~mask;g[:int(h*.22),:int(w*.30)]=False;g[:int(h*.14),int(w*.38):]=False;g[int(h*.73):,:int(w*.18)]=False
 g&=(idx>=0)&np.isfinite(z)&(np.abs(z-D[i])/np.maximum(D[i],1e-6)<.05)
 ix=idx[g];rgb.append(np.clip(im[g]/np.maximum(light[ix,None],.35),0,255));clusters.append(labels[ix])
cap.release();rgb=np.concatenate(rgb);clusters=np.concatenate(clusters);pal=[]
for c in range(48):
 v=rgb[clusters==c];pal.append(np.median(v,axis=0) if len(v)>100 else [188,193,201])
np.savez_compressed(p/"material_families.npz",labels=labels.astype(np.int16),palette=np.asarray(pal,dtype=np.float32))
(p/"material-source.webm").unlink()
print("MATERIAL_FIT_PASS",json.dumps({"families":48,"samples":len(rgb),"train_views":[0,1,2,4,5,6],"excluded":[3,7],"source_texture_images":0}))
