"""Use the authenticated deployed Modal function. Preserve and replay per-slot history."""
import os,sys,json
from pathlib import Path
import omega_problem_solver as s
def load(path):return json.loads(Path(path).read_text()) if path else {}
def validate_history(state):
    if type(state) is not dict or any(not k.isdigit() or not 1<=int(k)<=9 for k in state):raise ValueError("STATE")
    for k,h in state.items():s.audit(int(k),h)
    return state
def invoke(state,slots):
    import modal
    validate_history(state)
    if len(slots)>8 or len(set(slots))!=len(slots):raise ValueError("BATCH")
    req=[s.request(k,state.get(str(k),[])) for k in slots]
    for q in req:s.validate_request(q)
    ws=modal.Workspace.from_context();ws.hydrate()
    if (ws.name() if callable(ws.name) else ws.name)!="davideit":raise RuntimeError("WORKSPACE")
    f=modal.Function.from_name("omega-bounded-solver-inference-v1","decide",environment_name="main")
    result=f.remote(req)
    if result.get("schema")!="PUBLIC_SOLVER_MODEL_RECEIPT_V1" or result.get("model")!=s.MODEL or result.get("revision")!=s.REV or result.get("gpu")!="H200" or result.get("scope")!="PUBLIC_SYNTHETIC_CHECKPOINT_QA_ONLY" or result.get("productionCertified") is not False or result.get("modelCalls")!=len(req):raise ValueError("MODEL_RECEIPT")
    rows=result["results"]
    if len(rows)!=len(req):raise ValueError("COUNT")
    for q,r in zip(req,rows):
        if r["slot"]!=q["slot"] or r["requestDigest"]!=s.digest(q):raise ValueError("REQUEST_BINDING")
        k=str(q["slot"]);h=state.setdefault(k,[])
        entry=s.advance(q["slot"],h,r["proposal"]);h.append(entry);s.audit(q["slot"],h)
    return result
def main():
    stage=int(sys.argv[1]);out=sys.argv[2];prior=sys.argv[3] if len(sys.argv)>3 else ""
    state=validate_history(load(prior))
    expected={1:{},2:{str(k):1 for k in range(1,7)},3:{str(k):(2 if k<=3 else 1) for k in range(1,10)}}
    if {k:len(v) for k,v in state.items()}!=expected[stage]:raise ValueError("STAGE_HISTORY")
    parent=s.digest(state)
    slots={1:[1,2,3,4,5,6],2:[1,2,3,7,8,9],3:[4,5,6,7,8,9]}[stage]
    result=invoke(state,slots)
    rec={"schema":"PUBLIC_SOLVER_STAGE_V1","stage":stage,"parentDigest":parent,"state":state,"stateDigest":s.digest(state),"modelReceipt":result,"productionCertified":False}
    Path(out).write_text(s.canonical(rec))
    print("OMEGA_SOLVER_STAGE",s.canonical(rec),flush=True)
if __name__=="__main__":main()
