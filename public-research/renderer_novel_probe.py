"""Execute model-selected shear probes against a distinct synthetic fixture."""
import json,re,sys
from pathlib import Path
from renderer_tournament import G,score
def render(word,shear):
    segs=[(3+i*10+1.25*x+shear*y,2.5+1.25*y,3+i*10+1.25*z+shear*w,2.5+1.25*w) for i,c in enumerate(word) for x,y,z,w in G[c]]
    out=[]
    for y in range(16):
        for x in range(48):
            v=0
            for ox,oy in ((.25,.25),(.25,.75),(.75,.25),(.75,.75)):
                for a,b,c,d in segs:
                    u=max(0,min(1,((x+ox-a)*(c-a)+(y+oy-b)*(d-b))/((c-a)**2+(d-b)**2)))
                    if (x+ox-a-u*(c-a))**2+(y+oy-b-u*(d-b))**2<=.75**2:
                        v+=1;break
            out.append(v/4)
    return out
def execute(log):
    rows=re.findall(r'^\S+ PUBLIC_2D_NEXT_HYPOTHESIS (\{.*\})\s*$',Path(log).read_text(),re.M)
    assert len(rows)==1
    q=json.loads(rows[0]);assert q['schema']=='PUBLIC_2D_NEXT_HYPOTHESIS_V1' and q['scope']=='PUBLIC_SYNTHETIC_EVOLUTION_ONLY' and q['parentAudit']==50068690761 and q['parentDigest']=='ffa3718812bd3dc41b4759ada819304348b3e744febefed2da4eb02538dc6572'
    a=q['proposal'];assert len(a)==4 and all(type(x) is str and 8<=len(x)<=300 for x in a[:3]) and len(a[3])==len(set(a[3]))==5 and all(type(x) is int and 0<=x<=8 for x in a[3])
    words=['AV','TL','LA','VT','LAT'];target={w:render(w,.375) for w in words}
    def scores(i):return [score(render(w,(i-4)/4),target[w]) for w in words]
    base=scores(4);probes=[{'id':i,'scores':scores(i)} for i in a[3]]
    best=max(probes,key=lambda x:sum(x['scores'][:2]))
    accept=all(x>=y-1e-12 for x,y in zip(best['scores'],base)) and sum(best['scores'][:2])>sum(base[:2])+1e-12
    after=best['scores'] if accept else base
    return {'schema':'PUBLIC_2D_NOVEL_PROBE_V1','scope':'PUBLIC_SYNTHETIC_EVOLUTION_ONLY','proposal':a,'baseline':base,'after':after,'probes':probes,'winner':best['id'] if accept else 4,'accepted':accept,'regressions':sum(x<y-1e-12 for x,y in zip(after,base)),'next':'REFINE_OR_TRANSFER_ONLY_AFTER_SCOPE_QUALIFICATION','gameCertified':False,'productionCycles':0}
if __name__=='__main__':
    print('PUBLIC_2D_NOVEL_PROBE '+json.dumps(execute(sys.argv[1]),sort_keys=True,allow_nan=False))
