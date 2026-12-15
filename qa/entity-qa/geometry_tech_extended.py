"""Independent CPU technology tests. Synthetic fixtures, not GTA fidelity."""
import argparse,json,time
from pathlib import Path
import numpy as np

def probe(tech,out):
    import trimesh
    out.mkdir(parents=True,exist_ok=True)
    t=time.perf_counter()
    mesh=trimesh.creation.icosphere(subdivisions=3,radius=1)
    v=np.asarray(mesh.vertices); f=np.asarray(mesh.faces)
    r={"tech":tech,"scope":"synthetic fixture only"}
    if tech=="xatlas":
        import xatlas
        vm,idx,uv=xatlas.parametrize(v.astype(np.float32),f.astype(np.uint32))
        assert len(idx)==len(f) and len(uv)==len(vm) and np.isfinite(uv).all()
        assert uv.min()>=-1e-5 and uv.max()<=1.00001
        assert np.array_equal(np.sort(vm[idx],axis=1),np.sort(f,axis=1))
        tri=uv[idx]; a=tri[:,1]-tri[:,0]; b=tri[:,2]-tri[:,0]
        area=np.abs(a[:,0]*b[:,1]-a[:,1]*b[:,0])*.5
        assert np.all(area>1e-10)
        np.savez_compressed(out/"uv.npz",vertices=v[vm],faces=idx,uv=uv)
        r.update(triangles=len(idx),uv_vertices=len(uv),uv_area=float(area.sum()))
    elif tech=="fast-simplification":
        import fast_simplification as fs
        vv,ff=fs.simplify(v,f,target_reduction=.5)
        assert len(ff)==len(f)//2 and np.isfinite(vv).all()
        m=trimesh.Trimesh(vv,ff,process=False)
        assert m.is_watertight
        r.update(triangles_before=len(f),triangles_after=len(ff),radial_error=float(np.median(np.abs(np.linalg.norm(vv,axis=1)-1))))
        assert r["radial_error"]<.03
        m.export(out/"simplified.ply")
    elif tech=="embree":
        from trimesh.ray.ray_pyembree import RayMeshIntersector
        inter=RayMeshIntersector(mesh)
        xy=np.linspace(-.9,.9,64)
        a,b=np.meshgrid(xy,xy)
        origins=np.c_[a.ravel(),b.ravel(),np.full(a.size,3.)]
        dirs=np.tile([0.,0.,-1.],(len(origins),1))
        xyz,rays,faces=inter.intersects_location(origins,dirs,multiple_hits=False)
        expected=(origins[:,:2]**2).sum(1)<.98**2
        assert len(xyz)>2000 and np.all(expected[np.flatnonzero(expected)]==True)
        actual=np.zeros(len(origins),bool);actual[rays]=True
        agreement=np.mean(actual==((origins[:,:2]**2).sum(1)<1))
        error=np.median(np.abs(np.linalg.norm(xyz,axis=1)-1))
        assert agreement>.98 and error<.01
        r.update(rays=len(origins),hits=len(xyz),agreement=float(agreement),median_surface_error=float(error))
        np.savez_compressed(out/"hits.npz",locations=xyz,rays=rays)
    elif tech=="pymeshlab":
        import pymeshlab as ml
        m=ml.MeshSet()
        # Explicit duplicate and degenerate faces: verify actual repair.
        vv=np.vstack([v,v[0]]); ff=np.vstack([f,f[0],[0,0,1]])
        m.add_mesh(ml.Mesh(vertex_matrix=vv,face_matrix=ff))
        m.apply_filter("meshing_remove_duplicate_vertices")
        m.apply_filter("meshing_remove_duplicate_faces")
        m.apply_filter("meshing_remove_null_faces")
        m.apply_filter("meshing_remove_unreferenced_vertices")
        result=m.current_mesh()
        assert result.vertex_number()==len(v) and result.face_number()==len(f)
        m.save_current_mesh(str(out/"repaired.ply"))
        r.update(vertices_before=len(vv),vertices_after=result.vertex_number(),faces_before=len(ff),faces_after=result.face_number())
    elif tech=="mitsuba":
        import mitsuba as mi,drjit as dr
        mi.set_variant("llvm_ad_rgb")
        scene=mi.load_dict({"type":"scene","integrator":{"type":"path","max_depth":2},"sensor":{"type":"perspective","to_world":mi.ScalarTransform4f().look_at(origin=[0,0,4],target=[0,0,0],up=[0,1,0]),"film":{"type":"hdrfilm","width":32,"height":32,"filter":{"type":"box"}},"sampler":{"type":"independent","sample_count":16}},"sphere":{"type":"sphere","bsdf":{"type":"diffuse","reflectance":{"type":"rgb","value":[.7,.4,.2]}}},"light":{"type":"constant","radiance":{"type":"rgb","value":[1,1,1]}}})
        params=mi.traverse(scene)
        key="sphere.bsdf.reflectance.value"
        target=mi.render(scene,params=params,seed=1,spp=32)
        params[key]=mi.Color3f(.15,.15,.15);params.update()
        opt=mi.ad.Adam(lr=.08);opt[key]=params[key];params.update(opt)
        losses=[]
        for i in range(10):
            im=mi.render(scene,params=params,seed=1,spp=32)
            loss=dr.mean(dr.sqr(im-target)); losses.append(float(loss.array[0]))
            dr.backward(loss); opt.step();params.update(opt)
        assert np.isfinite(losses).all() and losses[-1]<losses[0]*.6
        mi.util.write_bitmap(str(out/"render.png"),mi.render(scene,params=params,spp=32))
        r.update(variant=mi.variant(),iterations=10,initial_loss=losses[0],final_loss=losses[-1],losses=losses)
    else: raise ValueError(tech)
    r["elapsed_s"]=time.perf_counter()-t
    (out/"receipt.json").write_text(json.dumps(r,indent=2))
    print("TECH_FUNCTIONAL_PASS",json.dumps(r))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("tech");p.add_argument("out",type=Path);a=p.parse_args();probe(a.tech,a.out)
