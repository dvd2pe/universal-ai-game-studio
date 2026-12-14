"""CPU RGB-D reconstruction fixture, not BundleSDF or GTA qualification.
Known poses, independently generated held-out camera views, no private inputs.
"""
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
import open3d as o3d
W,H=160,120
K=np.array([[150.,0.,(W-1)/2],[0.,150.,(H-1)/2],[0.,0.,1.]])
def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def camera(angle):
    a=math.radians(angle);eye=np.array([2.0*math.cos(a),.75,2.0*math.sin(a)])
    f=-eye/np.linalg.norm(eye);r=np.cross(f,[0.,1.,0.]);r/=np.linalg.norm(r);d=np.cross(f,r)
    R=np.stack([r,d,f]);E=np.eye(4);E[:3,:3]=R;E[:3,3]=-R@eye
    return E
def original():
    # Asymmetric vehicle-like rigid object with known surface geometry.
    parts=[]
    for size,origin in [((1.0,.22,.52),(-.5,-.22,-.26)),((.48,.23,.44),(-.12,0,-.22)),((.16,.11,.46),(-.46,0,-.23))]:
        m=o3d.geometry.TriangleMesh.create_box(*size);m.translate(origin);parts.append(m)
    return parts[0]+parts[1]+parts[2]
def scene(mesh):
    s=o3d.t.geometry.RaycastingScene();s.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh));return s
def depth(s,angle):
    E=camera(angle);r=o3d.t.geometry.RaycastingScene.create_rays_pinhole(o3d.core.Tensor(K),o3d.core.Tensor(E),W,H)
    z=s.cast_rays(r)['t_hit'].numpy();z[~np.isfinite(z)]=0
    return z.astype(np.float32),E
def score(mesh,truth,angles):
    s=scene(mesh);rows=[]
    for a in angles:
        x,_=depth(truth,a);y,_=depth(s,a);u=x>0;v=y>0;m=u&v
        rows.append(dict(angle=a,iou=float(m.sum()/max(1,(u|v).sum())),median_depth_abs=float(np.median(np.abs(x[m]-y[m]))) if m.any() else 99.))
    return dict(rows=rows,min_iou=min(r['iou'] for r in rows),max_median_error=max(r['median_depth_abs'] for r in rows))
def build(out):
    start=time.monotonic();truth=scene(original());intr=o3d.camera.PinholeCameraIntrinsic(W,H,K[0,0],K[1,1],K[0,2],K[1,2])
    frames=[]
    for a in range(0,360,30):
        z,E=depth(truth,a);color=np.zeros((H,W,3),np.uint8);color[z>0]=[165,65,35]
        rgbd=o3d.geometry.RGBDImage.create_from_color_and_depth(o3d.geometry.Image(color),o3d.geometry.Image(z),depth_scale=1.,depth_trunc=4.,convert_rgb_to_intensity=False)
        frames.append((rgbd,E))
    candidates=[]
    for voxel,trunc in [(.035,.105),(.02,.06),(.012,.036)]:
        t=time.monotonic()
        volume=o3d.pipelines.integration.ScalableTSDFVolume(voxel_length=voxel,sdf_trunc=trunc,color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
        for f,E in frames:volume.integrate(f,intr,E)
        m=volume.extract_triangle_mesh();assert len(m.triangles)>0
        q=score(m,truth,[15,105,195]);p=out/f'mesh-{len(candidates)}.ply';assert o3d.io.write_triangle_mesh(str(p),m)
        candidates.append(dict(file=p.name,sha256=digest(p),voxel=voxel,trunc=trunc,vertices=len(m.vertices),triangles=len(m.triangles),seconds=time.monotonic()-t,development=q))
    winner=max(candidates,key=lambda x:(x['development']['min_iou'],-x['development']['max_median_error']))
    r=dict(scope='synthetic known-pose RGBD fixture',candidates=candidates,winner=winner['file'],train_frames=len(frames),seconds=time.monotonic()-start,production_green=False)
    (out/'checkpoint.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
def audit(out):
    start=time.monotonic();r=json.loads((out/'checkpoint.json').read_text());winner=next(x for x in r['candidates'] if x['file']==r['winner']);p=out/winner['file'];assert digest(p)==winner['sha256']
    m=o3d.io.read_triangle_mesh(str(p));assert len(m.triangles)==winner['triangles'];s=score(m,scene(original()),[45,135,225,315])
    q=dict(scope='synthetic held-out RGBD fixture with known poses',parent_checkpoint_sha256=digest(out/'checkpoint.json'),winner=winner['file'],checks={'checkpoint_hash_verified':True,'min_iou_ge_085':s['min_iou']>=.85,'median_depth_error_le_005':s['max_median_error']<=.05},heldout=s,seconds=time.monotonic()-start,production_green=False)
    (out/'audit.json').write_text(json.dumps(q,indent=2));print(json.dumps(q));assert all(q['checks'].values())
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['build','audit']);p.add_argument('directory');a=p.parse_args();d=Path(a.directory);d.mkdir(parents=True,exist_ok=True);globals()[a.stage](d)
