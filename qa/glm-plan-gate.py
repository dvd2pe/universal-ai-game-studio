"""GLM-only CVP plan gate. No model output can certify or authorize spend."""
import hashlib,json,math,unittest
MODEL="ggml-org/GLM-5.3-Flash-GGUF"
REV="93ae818df1f051c6ae901ca798baf5e13be654b3"
QUANT="Q2_K_S"
ACTIONS=("REBUILD_WORLD","INTEGRATE_CHARACTER","VERIFY_NATIVE_ROUTE","RECONSTRUCT_VEHICLE","RECONSTRUCT_CLOTHING","TRACK_VIDEO","AUDIT_SSIM","RELEASE")
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def ready(ledger):
    tasks=ledger["tasks"]
    assert isinstance(tasks,dict) and set(tasks)<=set(ACTIONS)
    result=[]
    for name,t in tasks.items():
        assert all(d in tasks for d in t.get("deps",[]))
        assert t["state"] in ("RED","YELLOW","GREEN")
        s=t.get("score")
        if s is not None and (isinstance(s,bool) or not isinstance(s,(int,float)) or not math.isfinite(s) or not 0<=s<=1):raise ValueError("BAD_SCORE")
        if t["state"]=="GREEN" or not t.get("capacity_verified",False) or not t.get("input_verified",False):continue
        if not all(tasks[d]["state"]=="GREEN" for d in t.get("deps",[])):continue
        for variant in t.get("variants",[]):
            if variant not in t.get("attempted",[]):
                result.append({"action":name,"variant":variant,"priority":int(t["priority"]),"score":s})
    return sorted(result,key=lambda t:(t["priority"],t["score"] if t["score"] is not None else -1,t["action"],t["variant"]))
def request(ledger):
    eligible=ready(ledger)
    # Worst-first is fixed policy; GLM chooses an untried variant within the top priority.
    top=[x for x in eligible if x["priority"]==eligible[0]["priority"]] if eligible else []
    # Only numerical evidence, enumerated actions and variants, no URLs, credentials or assets.
    return {"ledger_digest":digest(ledger),"choices":[{"action":t["action"],"variant":t["variant"],"score":t["score"]} for t in top],"mode":"EXECUTE" if top else "HOLD","provider":"modal-self-hosted","model":MODEL,"revision":REV,"quantization":QUANT}
def validate(ledger,raw,identity):
    if identity!={"provider":"modal-self-hosted","model":MODEL,"revision":REV,"quantization":QUANT}:raise ValueError("MODEL_IDENTITY")
    req=request(ledger);p=json.loads(raw)
    if not isinstance(p,dict) or set(p)!={"ledger_digest","action","variant"}:raise ValueError("SCHEMA")
    if p["ledger_digest"]!=req["ledger_digest"]:raise ValueError("STALE_LEDGER")
    if not any(p["action"]==x["action"] and p["variant"]==x["variant"] for x in req["choices"]):raise ValueError("NOT_RUNNABLE_OR_DUPLICATE")
    # Independent executor resolves enum to a locally trusted adapter, never a command from GLM.
    return {"action":p["action"],"variant":p["variant"],"ledger_digest":p["ledger_digest"],"certified":False,"dispatch":False}
def apply_observation(ledger,plan,receipt):
    if plan["ledger_digest"]!=digest(ledger):raise ValueError("STALE_RESULT")
    if receipt.get("action")!=plan["action"] or receipt.get("variant")!=plan["variant"]:raise ValueError("MISMATCH")
    # This gate records attempts only; certification remains separate and externally authenticated.
    updated=json.loads(json.dumps(ledger));t=updated["tasks"][plan["action"]]
    if plan["variant"] in t.get("attempted",[]):raise ValueError("DUPLICATE")
    t.setdefault("attempted",[]).append(plan["variant"])
    t["last_result"]=receipt.get("result","UNKNOWN") if receipt.get("result") in ("FAIL","PARTIAL","PASS") else "UNKNOWN"
    return updated
def estimate(history,remaining):
    if remaining==0:return {"seconds":0,"basis":"GOAL_REACHED"}
    if len(history)<3 or not all(h.get("same_workload") and h.get("independent_verified") for h in history):return {"seconds":None,"basis":"INSUFFICIENT_COMPARABLE_EVIDENCE"}
    if any(h["gain"]<=0 for h in history[-3:]):return {"seconds":None,"basis":"STALL_OR_REGRESSION"}
    total=sum(h["seconds"] for h in history);gain=sum(h["gain"] for h in history)
    if total<=0 or gain<=0:return {"seconds":None,"basis":"NO_RATE"}
    return {"seconds":remaining*total/gain,"basis":"OBSERVED_EXTRAPOLATION_NOT_GUARANTEE"}
class Test(unittest.TestCase):
    def setUp(self):
        self.l={"tasks":{"REBUILD_WORLD":{"state":"RED","priority":0,"capacity_verified":True,"input_verified":True,"variants":["restore","rebuild"],"attempted":["restore"]},"INTEGRATE_CHARACTER":{"state":"RED","priority":0,"capacity_verified":True,"input_verified":True,"deps":["REBUILD_WORLD"],"variants":["native"]},"TRACK_VIDEO":{"state":"RED","priority":1,"capacity_verified":False,"input_verified":True,"variants":["official"]}}}
        self.id={"provider":"modal-self-hosted","model":MODEL,"revision":REV,"quantization":QUANT}
    def raw(self,a="REBUILD_WORLD",v="rebuild"):
        return json.dumps({"ledger_digest":digest(self.l),"action":a,"variant":v})
    def test_priority(self):self.assertEqual(request(self.l)["choices"],[{"action":"REBUILD_WORLD","variant":"rebuild","score":None}])
    def test_valid(self):self.assertFalse(validate(self.l,self.raw(),self.id)["dispatch"])
    def test_repeat(self):self.assertRaises(ValueError,validate,self.l,self.raw(v="restore"),self.id)
    def test_dependency(self):self.assertRaises(ValueError,validate,self.l,self.raw("INTEGRATE_CHARACTER","native"),self.id)
    def test_budget(self):self.assertRaises(ValueError,validate,self.l,self.raw("TRACK_VIDEO","official"),self.id)
    def test_model(self):self.assertRaises(ValueError,validate,self.l,self.raw(),dict(self.id,provider="other"))
    def test_schema(self):self.assertRaises(ValueError,validate,self.l,json.dumps(dict(json.loads(self.raw()),certified=True)),self.id)
    def test_stale(self):
        raw=self.raw();self.l["tasks"]["REBUILD_WORLD"]["score"]=.4
        self.assertRaises(ValueError,validate,self.l,raw,self.id)
    def test_result_no_green(self):
        p=validate(self.l,self.raw(),self.id);l=apply_observation(self.l,p,dict(action=p["action"],variant=p["variant"],result="PASS",certified=True))
        self.assertEqual(l["tasks"]["REBUILD_WORLD"]["state"],"RED");self.assertEqual(request(l)["mode"],"HOLD")
    def test_eta(self):
        self.assertIsNone(estimate([],10)["seconds"])
        h=[dict(same_workload=True,independent_verified=True,gain=2,seconds=4)]*3
        self.assertEqual(estimate(h,10)["seconds"],20)
        self.assertIsNone(estimate(h+[dict(h[0],gain=0)],10)["seconds"])
if __name__=="__main__":unittest.main(verbosity=2)
