"""Public benchmark of generic dependency-aware scheduling on synthetic workloads.
No private repository inputs, credentials, deployment or trading actions.
"""
import hashlib,json,random,statistics,unittest
MODES=("FIFO","LONGEST_FIRST","CRITICAL_PATH","ADAPTIVE")
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def workload(seed):
    r=random.Random(seed);tasks=[]
    for i in range(24):
        deps=sorted(r.sample(range(i),r.randint(0,min(i,3))))
        tasks.append(dict(id=i,resource="GPU" if i%5==0 else "CPU",duration=r.randint(2,30),deps=deps,priority=r.randint(1,5)))
    return tasks
def schedule(tasks,mode,cpu=3,gpu=1):
    assert mode in MODES and 1<=cpu<=4 and gpu==1
    assert [t["id"] for t in tasks]==list(range(len(tasks)))
    for t in tasks:assert t["duration"]>0 and t["resource"] in ("CPU","GPU") and all(0<=d<t["id"] for d in t["deps"])
    children={i:[] for i in range(len(tasks))}
    for t in tasks:
        for d in t["deps"]:children[d].append(t["id"])
    cp={}
    for t in reversed(tasks):cp[t["id"]]=t["duration"]+max((cp[c] for c in children[t["id"]]),default=0)
    done=set();active=[];pending=set(range(len(tasks)));timeline=[];now=0
    def key(i):
        t=tasks[i]
        if mode=="FIFO":return (i,)
        if mode=="LONGEST_FIRST":return (-t["duration"],i)
        if mode=="CRITICAL_PATH":return (-cp[i],i)
        return (-cp[i],-len(children[i]),-t["priority"],i)
    while pending or active:
        ended=[v for v in active if v[0]==now]
        done.update(v[1] for v in ended);active=[v for v in active if v[0]>now]
        for res,capacity in (("CPU",cpu),("GPU",gpu)):
            avail=capacity-sum(tasks[i]["resource"]==res for _,i in active)
            ready=[i for i in pending if tasks[i]["resource"]==res and set(tasks[i]["deps"])<=done]
            for i in sorted(ready,key=key)[:avail]:
                pending.remove(i);end=now+tasks[i]["duration"];active.append((end,i))
                timeline.append(dict(id=i,start=now,end=end,resource=res))
        if active:now=min(e for e,_ in active)
        elif pending:raise ValueError("DEADLOCK")
    result=dict(makespan=now,weighted_completion=sum(tasks[v["id"]]["priority"]*v["end"] for v in timeline),timeline=timeline,cpu=cpu,gpu=gpu)
    validate(tasks,result);return result
def validate(tasks,q):
    rows=q["timeline"];by={v["id"]:v for v in rows}
    assert len(rows)==len(by)==len(tasks) and set(by)==set(range(len(tasks)))
    for t in tasks:
        v=by[t["id"]];assert v["resource"]==t["resource"] and v["end"]-v["start"]==t["duration"] and v["start"]>=0
        assert all(by[d]["end"]<=v["start"] for d in t["deps"])
    for res,capacity in (("CPU",q["cpu"]),("GPU",q["gpu"])):
        for t in sorted({v["start"] for v in rows}):
            assert sum(v["resource"]==res and v["start"]<=t<v["end"] for v in rows)<=capacity
    assert q["makespan"]==max(v["end"] for v in rows)
def qualify():
    # Pre-registered train/holdout seeds; a candidate must beat or tie FIFO on EVERY holdout.
    train=range(16);holdout=range(100,116)
    def evaluate(seeds):
        return {m:[schedule(workload(s),m)["makespan"] for s in seeds] for m in MODES}
    a=evaluate(train);b=evaluate(holdout)
    ranked=sorted(MODES,key=lambda m:(statistics.mean(a[m]),m))
    candidate=ranked[0]
    eligible=candidate!="FIFO" and all(x<=y for x,y in zip(b[candidate],b["FIFO"])) and sum(b[candidate])<sum(b["FIFO"])
    return dict(schema="PUBLIC_SCHEDULER_TOURNAMENT_V1",scope="SYNTHETIC_PUBLIC_BENCHMARK_ONLY",train=a,holdout=b,training_winner=candidate,holdout_regressions=sum(x>y for x,y in zip(b[candidate],b["FIFO"])),qualified=eligible,selected=candidate if eligible else "FIFO",production_promoted=False,private_inputs=False,gpu_launched=False)
class Tests(unittest.TestCase):
    def test_repeat(self):self.assertEqual(qualify(),qualify())
    def test_modes(self):
        for s in range(10):
            for m in MODES:validate(workload(s),schedule(workload(s),m))
    def test_invalid_capacity(self):
        self.assertRaises(AssertionError,schedule,workload(1),"FIFO",3,2)
    def test_no_promotion(self):
        q=qualify();self.assertFalse(q["production_promoted"]);self.assertFalse(q["gpu_launched"])
if __name__=="__main__":
    import sys
    if "--test" in sys.argv:unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:
        q=qualify();print("PUBLIC_SCHEDULER_TOURNAMENT",canonical(q),flush=True);print("PUBLIC_SCHEDULER_DIGEST",digest(q),flush=True)
