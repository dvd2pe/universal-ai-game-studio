"""Export calibrated recovered scene to COLMAP, TexRecon, generic Gaussian PLY.
Training RGB only; points/poses already estimated across all 58 cameras.
No claim of trained Gaussian splats, metric scale, or native SSIM.
"""
import argparse, json, time, math, hashlib
from pathlib import Path
import cv2
import numpy as np
from scipy.spatial import Delaunay, cKDTree
from scipy.spatial.transform import Rotation

def export(checkpoint,video,out):
    start=time.perf_counter(); out.mkdir(parents=True,exist_ok=True)
    for sub in ('images','sparse','masks'): (out/sub).mkdir(exist_ok=True)
    d=np.load(checkpoint); P,K,R,t=(d[k] for k in ('points','K','R','t'))
    W,H=480,245; fx,fy,cx,cy=K[0,0],K[1,1],K[0,2],K[1,2]
    yy,xx=np.indices((H,W)); static=~(((xx<124)&(yy<62))|((xx>350)&(yy<63))|((xx<72)&(yy>173))|((xx>196)&(xx<285)&(yy<30))|((xx>98)&(xx<326)&(yy>136)))
    train=list(range(0,58,4)); cap=cv2.VideoCapture(str(video)); tracks=[[] for _ in P]; all_faces=[]; sums=np.zeros_like(P); counts=np.zeros(len(P),dtype=int); image_lines=[]
    for cam_id,i in enumerate(train,1):
        cap.set(cv2.CAP_PROP_POS_FRAMES,1737+10*i); ok,F=cap.read(); assert ok
        F=cv2.resize(F,(W,H)); name=f'view{i:02}.png'; assert cv2.imwrite(str(out/'images'/name),F)
        assert cv2.imwrite(str(out/'masks'/name),static.astype('uint8')*255)
        q=P@R[i].T+t[i]; z=q[:,2]; uv=q[:,:2]/np.maximum(z[:,None],1e-8)*[fx,fy]+[cx,cy]; u,v=np.rint(uv).astype(int).T
        ids=np.flatnonzero((z>0)&(u>=0)&(u<W)&(v>=0)&(v<H)); ids=ids[np.argsort(z[ids])]; _,at=np.unique(v[ids]*W+u[ids],return_index=True); ids=ids[at]; ids=ids[static[v[ids],u[ids]]]
        if len(ids)>3:
            faces=ids[Delaunay(uv[ids]).simplices]; pp=uv[faces]; zz=z[faces]; edge=np.max(np.linalg.norm(pp-np.roll(pp,1,axis=1),axis=2),axis=1); rel=(zz.max(1)-zz.min(1))/np.maximum(zz.min(1),1e-6)
            faces=faces[(edge<=32)&(rel<=.12)]
            n=np.cross(P[faces[:,1]]-P[faces[:,0]],P[faces[:,2]]-P[faces[:,0]]); center=-R[i].T@t[i]; flip=np.einsum('ij,ij->i',n,center-P[faces[:,0]])<0
            faces[flip]=faces[flip][:,[0,2,1]]; all_faces.append(faces)
        for k,j in enumerate(ids): tracks[j].append((cam_id,k))
        sums[ids]+=F[v[ids],u[ids]][:,::-1]; counts[ids]+=1
        quat=Rotation.from_matrix(R[i]).as_quat(); qw,qx,qy,qz=quat[3],*quat[:3]
        image_lines.extend([f'{cam_id} {qw:.12g} {qx:.12g} {qy:.12g} {qz:.12g} '+ ' '.join(map(str,t[i]))+f' 1 {name}',' '.join(f'{uv[j,0]:.6f} {uv[j,1]:.6f} {j+1}' for j in ids)])
        (out/'images'/f'view{i:02}.cam').write_text(' '.join(map(str,[*t[i],*R[i].ravel()]))+'\n'+f'{fx/max(W,H)} 0 0 {fy/fx} {cx/W} {cy/H}\n')
    cap.release(); valid=counts>0; colors=np.uint8(np.clip(sums/np.maximum(counts[:,None],1),0,255))
    (out/'sparse/cameras.txt').write_text(f'1 PINHOLE {W} {H} {fx} {fy} {cx} {cy}\n'); (out/'sparse/images.txt').write_text('\n'.join(image_lines)+'\n')
    with (out/'sparse/points3D.txt').open('w') as f:
        for j in np.flatnonzero(valid):
            f.write(' '.join(map(str,[j+1,*P[j],*colors[j],0]))+' '+' '.join(f'{i} {k}' for i,k in tracks[j])+'\n')
    faces=np.concatenate(all_faces); _,idx=np.unique(np.sort(faces,axis=1),axis=0,return_index=True);faces=faces[idx]; assert valid[faces].all()
    keep=np.flatnonzero(valid); remap=np.full(len(P),-1);remap[keep]=np.arange(len(keep)); f2=remap[faces]; p=P[keep]; rgb=colors[keep]
    vdt=np.dtype([('x','<f4'),('y','<f4'),('z','<f4'),('red','u1'),('green','u1'),('blue','u1')]); v=np.zeros(len(p),vdt)
    for j,k in enumerate(('x','y','z')):v[k]=p[:,j]
    for j,k in enumerate(('red','green','blue')):v[k]=rgb[:,j]
    fdt=np.dtype([('n','u1'),('ids','<i4',(3,))]); a=np.empty(len(f2),fdt);a['n']=3;a['ids']=f2
    with (out/'mesh.ply').open('wb') as f:
        f.write((f'ply\nformat binary_little_endian 1.0\nelement vertex {len(v)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nelement face {len(a)}\nproperty list uchar int vertex_indices\nend_header\n').encode());v.tofile(f);a.tofile(f)
    np.savez_compressed(out/'points.npz',points=p,colors=rgb)
    dist=cKDTree(p).query(p,k=4)[0][:,1:]; scale=np.clip(np.median(dist,axis=1)*.65,.002,.25); cols=(rgb.astype(float)/255-.5)/.2820947918
    names=['x','y','z','f_dc_0','f_dc_1','f_dc_2']+[f'f_rest_{i}' for i in range(45)]+['opacity','scale_0','scale_1','scale_2','rot_0','rot_1','rot_2','rot_3']
    G=np.zeros((len(p),59),'<f4');G[:,:3]=p;G[:,3:6]=cols;G[:,51]=2.;G[:,52:55]=np.log(scale[:,None]);G[:,55]=1
    with (out/'gaussian_init.ply').open('wb') as f:
        f.write((f'ply\nformat binary_little_endian 1.0\nelement vertex {len(p)}\n'+''.join('property float '+k+'\n' for k in names)+'end_header\n').encode());G.tofile(f)
    assert all(tracks[j] for j in keep) and f2.min()>=0 and f2.max()<len(p)
    assert len(list((out/'images').glob('*.png')))==len(train)==len(list((out/'images').glob('*.cam')))
    assert np.isfinite(G).all() and np.isfinite(p).all()
    receipt={'scope':'real recovered GTA training-only RGB export, poses estimated using all views; Gaussian initialization not trained','train_views':len(train),'vertices':len(p),'triangles':len(f2),'observations':int(counts.sum()),'points_seen_twice':int((counts>=2).sum()),'metric_scale_verified':False,'elapsed_s':time.perf_counter()-start,'checkpoint_sha256':hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest(),'source_sha256':hashlib.sha256(Path(video).read_bytes()).hexdigest()}
    (out/'export_receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('checkpoint',type=Path);a.add_argument('video',type=Path);a.add_argument('output',type=Path);args=a.parse_args();export(args.checkpoint,args.video,args.output)
