"""Deterministic calibration fixture and actual Open3D adapter.
Usage: fixture OUT | open3d INPUT.npz OUT | validate MESH.ply
Fixture is synthetic, never a gameplay benchmark.
"""
import argparse,json,math,struct,time
from pathlib import Path
import numpy as np
from PIL import Image

def fixture(out):
    out.mkdir(parents=True,exist_ok=True)
    (out/"images").mkdir(exist_ok=True)
    (out/"sparse").mkdir(exist_ok=True)
    w,h,f=320,240,240.
    # Textured plane, z=4, cameras looking along +z.
    x,y=np.meshgrid(np.linspace(-1.6,1.6,65),np.linspace(-1.15,1.15,47))
    points=np.c_[x.ravel(),y.ravel(),(4.+.20*np.sin(2.2*x)*np.cos(2.7*y)).ravel()]
    def color(x,y):
        return np.uint8(np.clip(np.stack([128+55*np.sin(29*x+17*y)+45*np.cos(37*y),
          125+55*np.cos(31*x-13*y)+40*np.sin(25*y),
          130+55*np.sin(27*x+33*y)+40*np.cos(23*x)],axis=-1),0,255))
    rgb=color(points[:,0],points[:,1])
    faces=[]
    for j in range(46):
        for i in range(64):
            a=j*65+i; b=a+1; c=a+65; d=c+1
            faces.extend([(a,c,b),(b,c,d)])
    ply=out/"plane.ply"
    with ply.open("w") as s:
        s.write(f"ply\nformat ascii 1.0\nelement vertex {len(points)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nelement face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n")
        for p,c in zip(points,rgb):s.write(" ".join(map(str,[*p,*c]))+"\n")
        for t in faces:s.write("3 "+" ".join(map(str,t))+"\n")
    (out/"sparse/cameras.txt").write_text(f"1 PINHOLE {w} {h} {f} {f} {w/2} {h/2}\n")
    coords=np.meshgrid(np.arange(w)+.5,np.arange(h)+.5)
    offsets=[-.45,-.3,-.15,0,.15,.3,.45]
    image_lines=[]
    for i,c in enumerate(offsets,1):
        name=f"view{i:02}.png"
        depth=np.full((h,w),4.)
        for _ in range(12):
            px=(coords[0]-w/2)*depth/f+c; py=(coords[1]-h/2)*depth/f
            depth=4.+.20*np.sin(2.2*px)*np.cos(2.7*py)
        Image.fromarray(color(px,py)).save(out/"images"/name)
        (out/"images"/f"view{i:02}.cam").write_text(f"{-c} 0 0 1 0 0 0 1 0 0 0 1\n{f/max(w,h)} 0 0 1 .5 .5\n")
        uv=np.c_[(points[:,0]-c)*f/points[:,2]+w/2,points[:,1]*f/points[:,2]+h/2]
        image_lines.extend([f"{i} 1 0 0 0 {-c} 0 0 1 {name}"," ".join(f"{u:.6f} {v:.6f} {j}" for j,(u,v) in enumerate(uv,1))])
    (out/"sparse/images.txt").write_text("\n".join(image_lines)+"\n")
    tracks=" ".join(f"{i} {{}}" for i in range(1,len(offsets)+1))
    with (out/"sparse/points3D.txt").open("w") as s:
        for i,(p,c) in enumerate(zip(points,rgb),1):
            s.write(" ".join(map(str,[i,*p,*c,0.0]))+" "+" ".join(f"{j} {i-1}" for j in range(1,len(offsets)+1))+"\n")
    # Sphere has known geometry for Open3D surface validation.
    n=4096;k=np.arange(n);z=1-2*(k+.5)/n;a=k*math.pi*(3-math.sqrt(5));r=np.sqrt(1-z*z)
    sphere=np.c_[r*np.cos(a),r*np.sin(a),z]
    np.savez_compressed(out/"sphere.npz",points=sphere,colors=np.uint8((sphere+1)*127.5),normals=sphere)
    # Generic Gaussian test asset, not a trained GTA representation.
    names=["x","y","z","f_dc_0","f_dc_1","f_dc_2"]+[f"f_rest_{i}" for i in range(45)]+["opacity","scale_0","scale_1","scale_2","rot_0","rot_1","rot_2","rot_3"]
    with (out/"fixture.ply").open("wb") as s:
        s.write(("ply\nformat binary_little_endian 1.0\nelement vertex 256\n"+"".join("property float "+k+"\n" for k in names)+"end_header\n").encode())
        for p in sphere[::16]:
            dc=((p+1)/2-.5)/.2820947918
            s.write(struct.pack("<59f",*p,*dc,*([0.]*45),4.,*([math.log(.10)]*3),1.,0.,0.,0.))
    print("FIXTURE_PASS",len(points),len(faces),len(offsets))
def open3d_run(path,out):
    import open3d as o3d
    out.mkdir(parents=True,exist_ok=True)
    d=np.load(path); p=np.asarray(d["points"]); rgb=np.asarray(d["colors"])/255
    assert p.ndim==2 and p.shape[1]==3 and np.isfinite(p).all() and len(p)>100
    c=o3d.geometry.PointCloud(o3d.utility.Vector3dVector(p))
    c.colors=o3d.utility.Vector3dVector(rgb)
    if "normals" in d:c.normals=o3d.utility.Vector3dVector(d["normals"])
    else:
        c.estimate_normals(o3d.geometry.KDTreeSearchParamKNN(knn=20))
        c.orient_normals_consistent_tangent_plane(15)
    dist=np.median(c.compute_nearest_neighbor_distance());assert dist>0
    results=[]
    for name in ("bpa","poisson"):
        start=time.perf_counter()
        if name=="bpa":mesh=o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(c,o3d.utility.DoubleVector([dist*1.5,dist*2.5,dist*4]))
        else:
            mesh,density=o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(c,depth=7,n_threads=2)
            mesh.remove_vertices_by_mask(np.asarray(density)<np.quantile(density,.01))
        mesh.remove_degenerate_triangles();mesh.remove_duplicated_triangles();mesh.remove_unreferenced_vertices()
        mesh.compute_vertex_normals()
        assert len(mesh.triangles)>100 and np.isfinite(np.asarray(mesh.vertices)).all()
        dest=out/(name+".ply");assert o3d.io.write_triangle_mesh(str(dest),mesh)
        reread=o3d.io.read_triangle_mesh(str(dest));assert len(reread.triangles)==len(mesh.triangles)
        # Ground truth only on synthetic sphere; actual data has no known metric scale.
        radial=float(np.median(np.abs(np.linalg.norm(np.asarray(mesh.vertices),axis=1)-1))) if "normals" in d else None
        if radial is not None:assert radial<.08
        result=dict(method=name,vertices=len(mesh.vertices),triangles=len(mesh.triangles),seconds=time.perf_counter()-start,sphere_radial_error=radial)
        results.append(result);print("OPEN3D_SURFACE_PASS",json.dumps(result))
    (out/"open3d-benchmark.json").write_text(json.dumps(results,indent=2))
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["fixture","open3d"]);a.add_argument("path",type=Path);a.add_argument("output",type=Path,nargs="?");args=a.parse_args()
    if args.mode=="fixture":fixture(args.path)
    else:open3d_run(args.path,args.output)
