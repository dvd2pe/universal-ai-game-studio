"""Public synthetic method-selection loop. No proprietary game data or executable model text."""
import hashlib,json,statistics,math
LANES=("camera_geometry","rigid_motion")
METHODS=("robust median","least squares","trimmed residual mean","bounded integer grid")
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def fixture(lane):
    if lane=="camera_geometry":
        # Public synthetic pinhole projection residuals (pixel offset).
        base=[100*x/z for x,z in [(-2,4),(-1,5),(0,6),(1,4),(2,5),(3,6),(4,7)]]
        offsets=[4,4,5,4,3,4,24]
        return dict(x=[1]*7,y=[v for v in offsets],holdX=[1]*4,holdY=[4]*4,baseline=0,scenePoints=len(base))
    if lane=="rigid_motion":
        # Public synthetic constant velocity position samples.
        x=[1,2,3,4,5,6,7]
        return dict(x=x,y=[3*t+n for t,n in zip(x,[0,0,1,-1,0,0,15])],holdX=[8,9,10,11],holdY=[24,27,30,33],baseline=0,scenePoints=7)
    raise ValueError("LANE")
def mse(x,y,v):return round(sum((t*v-z)**2 for t,z in zip(x,y))/len(x),10)
def evaluate(lane,method):
    f=fixture(lane);x=f["x"];y=f["y"];ratios=[b/a for a,b in zip(x,y)]
    if method==0:v=statistics.median(ratios)
    elif method==1:v=sum(a*b for a,b in zip(x,y))/sum(a*a for a in x)
    elif method==2:v=statistics.mean(sorted(ratios)[1:-1])
    elif method==3:v=min(range(-8,9),key=lambda q:(sum(abs(a*q-b) for a,b in zip(x,y)),abs(q),q))
    else:raise ValueError("METHOD")
    v=round(v,10)
    return dict(method=method,parameter=v,calibrationMSE=mse(x,y,v),holdoutMSE=mse(f["holdX"],f["holdY"],v),baselineMSE=mse(f["holdX"],f["holdY"],f["baseline"]))
def next_request(lane,history):
    if lane not in LANES or len(history)>=2:raise ValueError("ROUND")
    used=[r["method"] for r in history]
    if len(set(used))!=len(used):raise ValueError("DUPLICATE")
    allowed=[i for i in range(len(METHODS)) if i not in used]
    f=fixture(lane)
    body=dict(lane=lane,round=len(history)+1,calibrationX=f["x"],calibrationY=f["y"],allowed=allowed,methodNames={str(i):METHODS[i] for i in allowed},auditedFeedback=history)
    # No held-out target and no other lane state in request.
    return body
def advance(lane,history,method):
    q=next_request(lane,history)
    if type(method) is not int or method not in q["allowed"]:raise ValueError("MODEL_ACTION")
    result=evaluate(lane,method)
    # Compare against unchanged holdout; never accept a worse candidate.
    prior=min([result["baselineMSE"]]+[r["bestMSE"] for r in history])
    best=min(prior,result["holdoutMSE"])
    return dict(requestDigest=digest(q),method=method,result=result,previousBestMSE=prior,bestMSE=best,promoted=result["holdoutMSE"]<prior,regression=best>prior)
def execute(infer):
    output={}
    for lane in LANES:
        history=[]
        for _ in range(2):
            q=next_request(lane,history)
            method=infer(q)
            rec=advance(lane,history,method)
            # Deterministic independent recomputation before supplying feedback.
            if rec!=advance(lane,history,method) or rec["regression"]:raise RuntimeError("QA")
            history.append(rec)
        output[lane]=history
    return output
def audit(lanes):
    if type(lanes) is not dict or set(lanes)!=set(LANES):raise ValueError("SCOPE")
    digests=set()
    for lane,rows in lanes.items():
        if type(rows) is not list or len(rows)!=2:raise ValueError("COUNT")
        prev=[]
        for r in rows:
            expected=advance(lane,prev,r["method"])
            if r!=expected or r["regression"] or r["requestDigest"] in digests:raise ValueError("REPLAY")
            digests.add(r["requestDigest"]);prev.append(r)
    return dict(lanes=2,decisions=4,replayed=4,regressions=0,digest=digest(lanes))
