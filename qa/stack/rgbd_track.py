"""Synthetic depth tracking with unknown object motion and held-out pose scoring."""
import argparse,json,time
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
W,H=200,150; f=190.; yy,xx=np.mgrid[:H,:W]; rays=np.stack([(xx-(W-1)/2)/f,(yy-(H-1)/2)/f,np.ones_like(xx)],-1).reshape(-1,3)
BOXES=[([-.5,-.15,-.3],[.5,.15,.3]),([-.1,-.38,-.22],[.36,-.15,.22]),([-.5,-.27,-.23],[-.34,-.15,.23]),([.25,.15,-.25],[.43,.25,-.1])]
METHODS=[(1.,80,'original'),(1.,80,'centroid'),(.95,100,'symmetric'),(1.,100,'symmetric')]
def pose(i,variant):
    R=Rotation.from_euler('xyz',[.025*np.sin(i*.4), .032*i*(1 if variant==0 else -1) if variant<2 else .14*np.sin(i*.27),.012*i*(1 if variant<2 else -1)]).as_matrix();t=np.array([.028*i if variant<2 else -.022*i,.014*np.sin(i*.5),2.6+.012*i if variant<2 else 2.6-.015*i]);return R,t
def depth(R,t):
    v=rays@R;o=-t@R; v=np.where(np.abs(v)<1e-10,1e-10,v);nearest=np.full(len(v),np.inf)
    for lo,hi in BOXES:
        a=(np.array(lo)-o)/v;b=(np.array(hi)-o)/v
        enter=np.minimum(a,b).max(axis=1);exit=np.maximum(a,b).min(axis=1)
        nearest=np.minimum(nearest,np.where((exit>=enter)&(enter>0),enter,np.inf))
    nearest[~np.isfinite(nearest)]=0;return nearest.reshape(H,W)
def points(d):
    z=d.ravel();return rays[z>0]*z[z>0,None]
def fit(x,y):
    a=x.mean(0);b=y.mean(0);u,s,v=np.linalg.svd((x-a).T@(y-b));R=v.T@u.T
    if np.linalg.det(R)<0:v[-1]*=-1;R=v.T@u.T
    return R,b-R@a
def icp(x,y,R,t,trim,steps,mode):
    tree=cKDTree(y);old=float('inf');n=0
    if mode in ('centroid','symmetric'): t=y.mean(0)-x.mean(0)@R.T
    for n in range(steps):
        p=x@R.T+t;ds,idx=tree.query(p,workers=1);sel=np.argsort(ds)[:max(20,int(len(ds)*trim))]
        a,b=p[sel],y[idx[sel]]
        if mode=='symmetric':
            ds2,idx2=cKDTree(p).query(y,workers=1);sel2=np.argsort(ds2)[:max(20,int(len(ds2)*trim))];a=np.vstack([a,p[idx2[sel2]]]);b=np.vstack([b,y[sel2]])
        dR,dt=fit(a,b);R=dR@R;t=dR@t+dt
        err=float(np.mean(ds[sel]))
        if abs(old-err)<1e-7:break
        old=err
    return R,t,n+1
def trial(method,variant):
    trim,steps,mode=method;start=time.monotonic();R0,t0=pose(0,variant);x=points(depth(R0,t0));prevR=np.eye(3);prevt=np.zeros(3);rows=[]
    for i in range(1,9):
        gtR,gtt=pose(i,variant);y=points(depth(gtR,gtt));R,t,n=icp(x,y,prevR.copy(),prevt.copy(),trim,steps,mode);prevR,prevt=R,t
        trueR=gtR@R0.T;rot=float(np.degrees(Rotation.from_matrix(R@trueR.T).magnitude()));center=float(np.linalg.norm(R@t0+t-gtt));rows.append(dict(frame=i,rot_deg=rot,center_error=center,iterations=n))
    return dict(trim=trim,steps=steps,mode=mode,variant=variant,max_rotation_deg=max(r['rot_deg'] for r in rows),max_center_error=max(r['center_error'] for r in rows),rows=rows,seconds=time.monotonic()-start)
def build(out):
    start=time.monotonic();dev=[dict(method=m,results=[trial(m,v) for v in (0,1)]) for m in METHODS];best=min(dev,key=lambda r:max(x['max_rotation_deg']+100*x['max_center_error'] for x in r['results']))
    r=dict(scope='synthetic depth tracking development',development=dev,selected=best['method'],seconds=time.monotonic()-start,production_green=False)
    (out/'tracking-checkpoint.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
def audit(out):
    import hashlib
    p=out/'tracking-checkpoint.json';r=json.loads(p.read_text());a=trial(r['selected'],2);q=dict(scope='synthetic unknown-motion tracking; no actual GTA depth',parent_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),audit=a,checks={'eight_poses':len(a['rows'])==8,'rotation_le_5deg':a['max_rotation_deg']<=5,'center_le_003':a['max_center_error']<=.03},production_green=False)
    (out/'tracking-audit.json').write_text(json.dumps(q,indent=2));print(json.dumps(q));assert all(q['checks'].values())
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['build','audit']);p.add_argument('out');a=p.parse_args();d=Path(a.out);d.mkdir(parents=True,exist_ok=True);globals()[a.stage](d)
