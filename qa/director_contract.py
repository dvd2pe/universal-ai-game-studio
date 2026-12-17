"""Narrow aggregate-only GLM Director request. Never executes model text."""
import json,re,math,time,unittest
MODEL="ggml-org/GLM-5.3-Flash-GGUF"
REV="93ae818df1f051c6ae901ca798baf5e13be654b3"
QUANT="Q2_K_S"
ACTIONS={"REBUILD_WORLD","INTEGRATE_CHARACTER","VERIFY_NATIVE_ROUTE","RECONSTRUCT_VEHICLE","RECONSTRUCT_CLOTHING","TRACK_VIDEO","AUDIT_SSIM","RELEASE"}
def validate_request(q):
    if not isinstance(q,dict) or set(q)!={"ledger_digest","choices","mode","provider","model","revision","quantization"}:raise ValueError("REQUEST_SCHEMA")
    if (q["provider"],q["model"],q["revision"],q["quantization"])!=("modal-self-hosted",MODEL,REV,QUANT):raise ValueError("MODEL_IDENTITY")
    if not isinstance(q["ledger_digest"],str) or not re.fullmatch("[a-f0-9]{64}",q["ledger_digest"]):raise ValueError("LEDGER_DIGEST")
    if q["mode"]!="EXECUTE" or not isinstance(q["choices"],list) or not 1<=len(q["choices"])<=20:raise ValueError("NO_RUNNABLE_TASK")
    seen=set()
    for c in q["choices"]:
        if not isinstance(c,dict) or set(c)!={"action","variant","score"} or c["action"] not in ACTIONS or not isinstance(c["variant"],str) or not re.fullmatch("[a-z][a-z0-9_]{0,79}",c["variant"]):raise ValueError("CHOICE_SCHEMA")
        if c["score"] is not None and (type(c["score"]) not in (int,float) or not math.isfinite(c["score"]) or not 0<=c["score"]<=1):raise ValueError("SCORE")
        pair=(c["action"],c["variant"])
        if pair in seen:raise ValueError("DUPLICATE")
        seen.add(pair)
    return q
def proposal(q,attempt):
    q=validate_request(q)
    pairs=[{"action":c["action"],"variant":c["variant"]} for c in q["choices"]]
    prompt="Choose exactly one eligible next CVP action and variant, prioritizing validated worst-first improvement and avoiding repeated work. Return only JSON containing ledger_digest, action, variant. No commands or certification. "+json.dumps({"ledger_digest":q["ledger_digest"],"choices":q["choices"]},separators=(",",":"))
    if len(prompt)>4000:raise ValueError("PROMPT_LIMIT")
    schema={"type":"object","properties":{"ledger_digest":{"type":"string","enum":[q["ledger_digest"]]},"action":{"type":"string","enum":sorted({p["action"] for p in pairs})},"variant":{"type":"string","enum":sorted({p["variant"] for p in pairs})}},"required":["ledger_digest","action","variant"],"additionalProperties":False}
    return {"id":"director_"+str(attempt),"data_class":"AGGREGATE_DIRECTOR","prompt":prompt,"product_schema":schema,"attempt":attempt}
def accept(q,r):
    validate_request(q)
    if r.get("finish_reason")!="stop":raise ValueError("INCOMPLETE")
    p=json.loads(r["content"])
    if not isinstance(p,dict) or set(p)!={"ledger_digest","action","variant"} or p["ledger_digest"]!=q["ledger_digest"]:raise ValueError("STALE_OR_SCHEMA")
    if not any((c["action"],c["variant"])==(p["action"],p["variant"]) for c in q["choices"]):raise ValueError("UNAUTHORIZED_OR_MISMATCHED_PAIR")
    return p
def run(q,infer,max_requests=3):
    validate_request(q)
    if type(max_requests) is not int or not 1<=max_requests<=3:raise ValueError("REQUEST_LIMIT")
    start=time.monotonic();history=[]
    for i in range(1,max_requests+1):
        try:
            r=infer(proposal(q,i));p=accept(q,r)
            history.append({"attempt":i,"accepted":True,"seconds":r.get("seconds")})
            return {"status":"PASS","plan":p,"history":history,"seconds":time.monotonic()-start,"certified":False,"dispatch":False}
        except (ValueError,TypeError,KeyError) as e:
            history.append({"attempt":i,"accepted":False,"error_type":type(e).__name__})
    return {"status":"HOLD_INVALID_MODEL_OUTPUT","plan":None,"history":history,"seconds":time.monotonic()-start,"certified":False,"dispatch":False}
class Test(unittest.TestCase):
    def setUp(self):
        self.q=dict(ledger_digest="a"*64,choices=[dict(action="REBUILD_WORLD",variant="dense_geometry",score=None),dict(action="TRACK_VIDEO",variant="native_tracking",score=.4)],mode="EXECUTE",provider="modal-self-hosted",model=MODEL,revision=REV,quantization=QUANT)
    def answer(self,**change):
        p=dict(ledger_digest="a"*64,action="REBUILD_WORLD",variant="dense_geometry");p.update(change);return dict(content=json.dumps(p),finish_reason="stop")
    def test_choice(self):self.assertEqual(run(self.q,lambda p:self.answer())["plan"]["variant"],"dense_geometry")
    def test_retry(self):
        a=iter([self.answer(ledger_digest="b"*64),self.answer()]);r=run(self.q,lambda _:next(a));self.assertEqual(len(r["history"]),2);self.assertEqual(r["status"],"PASS")
    def test_mismatch(self):self.assertEqual(run(self.q,lambda _:self.answer(variant="native_tracking"))["status"],"HOLD_INVALID_MODEL_OUTPUT")
    def test_certification(self):self.assertIsNone(run(self.q,lambda _:self.answer(certified=True))["plan"])
    def test_provider(self):
        with self.assertRaises(ValueError):validate_request(dict(self.q,provider="other"))
    def test_payload(self):
        with self.assertRaises(ValueError):validate_request(dict(self.q,token="forbidden"))
    def test_incomplete(self):self.assertIsNone(run(self.q,lambda _:dict(self.answer(),finish_reason="length"))["plan"])
    def test_limit(self):
        with self.assertRaises(ValueError):run(self.q,lambda _:self.answer(),4)
if __name__=="__main__":unittest.main(verbosity=2)
