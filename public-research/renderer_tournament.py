"""Synthetic public text geometry experiment; not game evidence."""
import json,sys,itertools,re
from pathlib import Path
G={'A':[(0,7,3,0),(3,0,6,7),(1,5,5,5)],'L':[(0,0,0,7),(0,7,6,7)],'T':[(0,0,6,0),(3,0,3,7)],'V':[(0,0,3,7),(3,7,6,0)]}
def render(word,p):
    scale,base,advance,stroke=p
    segs=[(3+i*advance+x*scale,base+y*scale,3+i*advance+z*scale,base+w*scale) for i,c in enumerate(word) for x,y,z,w in G[c]]
    pixels=[]
    for y in range(16):
        for x in range(44):
            v=0
            for ox,oy in ((.25,.25),(.25,.75),(.75,.25),(.75,.75)):
                for a,b,c,d in segs:
                    u=max(0,min(1,((x+ox-a)*(c-a)+(y+oy-b)*(d-b))/((c-a)**2+(d-b)**2)))
                    if (x+ox-a-u*(c-a))**2+(y+oy-b-u*(d-b))**2<=stroke**2:
                        v+=1;break
            pixels.append(v/4)
    return pixels
def score(a,b):
    n=len(a);u=sum(a)/n;v=sum(b)/n
    x=sum((q-u)**2 for q in a)/n;y=sum((q-v)**2 for q in b)/n
    z=sum((q-u)*(w-v) for q,w in zip(a,b))/n
    return ((2*u*v+.0001)*(2*z+.0009))/((u*u+v*v+.0001)*(x+y+.0009))
def load(log):
    rows=re.findall(r'^\S+ PUBLIC_2D_RENDERER_PRIORITY (\{.*\})\s*$',Path(log).read_text(),re.M)
    assert len(rows)==1
    q=json.loads(rows[0]);assert q['schema']=='PUBLIC_GENERIC_2D_RENDERER_PRIORITY_V1' and q['scope']=='GENERIC_PUBLIC_2D_METHOD_ONLY' and q['gpu']=='H200' and q['revision']=='93ae818df1f051c6ae901ca798baf5e13be654b3' and sorted(q['rank'])==list(range(9))
    return q
def run(q):
    words=['AL','TV','VA','LT','TAL'];target={w:render(w,(1.25,2.5,10,.75)) for w in words}
    baseline=(1,3,9,.5)
    def scores(p):return [score(render(w,p),target[w]) for w in words]
    before=scores(baseline)
    ranges={3:([1,1.125,1.25],[2,2.5,3],[9,10],[.5,.75]),2:([1],[2,2.5,3],[9,10],[.5]),1:([1],[3],[9],[.5,.75,1]),0:([1,1.125,1.25],[3],[9],[.5])}
    out=[];winner=baseline;best=before
    for m in q['rank']:
        if m not in ranges:continue
        candidates=list(itertools.product(*ranges[m]))
        p=max(candidates,key=lambda p:sum(scores(p)[:2]))
        after=scores(p)
        accepted=all(a>=b-1e-12 for a,b in zip(after,before)) and sum(after[:2])>sum(before[:2])+1e-12
        if accepted and all(a>=b-1e-12 for a,b in zip(after,best)) and sum(after[:2])>sum(best[:2])+1e-12:winner,best=p,after
        out.append(dict(method=m,trials=len(candidates),params=p,train=after[:2],heldout=after[2:],nonregression=accepted))
    return dict(schema='PUBLIC_2D_TOURNAMENT_V1',sourceRun=50066617719,rank=q['rank'],fixture='PUBLIC_SYNTHETIC_GLYPHS',metric='GLOBAL_SSIM_DIAGNOSTIC',train=words[:2],heldout=words[2:],baseline=before,winner=winner,after=best,experiments=out,regressions=sum(a<b-1e-12 for a,b in zip(best,before)),untested=[i for i in q['rank'] if i not in ranges],gameCertified=False,productionCycles=0,modelCalls=0,feedback='NEXT_MODEL_DECISION_REQUIRES_AUTHORIZED_BINDING')
if __name__=='__main__':
    q=run(load(sys.argv[1]));assert len(q['experiments'])==4 and q['regressions']==0 and q['modelCalls']==0
    print('PUBLIC_2D_TOURNAMENT '+json.dumps(q,sort_keys=True,allow_nan=False))
