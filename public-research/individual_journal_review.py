"""Public synthetic journal-recovery QA. No private inputs, no executable model output."""
import json,hashlib
METHODS=("overwrite_snapshot","atomic_replace","journal_with_revision_fence")
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def evaluate(method):
    if type(method) is not int or method not in range(3):raise ValueError("METHOD")
    # Simulated journal contract: interrupted write, stale writer, duplicate receipt, restart.
    def trial(scenario):
        snapshot={"revision":2,"value":"verified","receipts":["r1"]}
        before=canon(snapshot)
        if scenario=="interrupted":
            if method==0:snapshot={"revision":3,"value":None,"receipts":[]}
            return canon(snapshot)==before
        if scenario=="stale":
            if method!=2:snapshot={"revision":1,"value":"stale","receipts":[]}
            return canon(snapshot)==before
        if scenario=="duplicate":
            if method!=2:snapshot["receipts"].append("r1")
            return snapshot["receipts"].count("r1")==1
        if scenario=="restart":
            restored=json.loads(canon(snapshot));return restored==snapshot
        raise ValueError("SCENARIO")
    cases={k:trial(k) for k in ("interrupted","stale","duplicate","restart")}
    return {"method":method,"cases":cases,"passed":sum(cases.values()),"total":len(cases)}
def request(history):
    if len(history)>=2:raise ValueError("ROUND_LIMIT")
    used=[r["proposal"]["method"] for r in history]
    if len(used)!=len(set(used)):raise ValueError("DUPLICATE")
    return {"round":len(history)+1,"allowed":[i for i in range(3) if i not in used],"methods":{str(i):METHODS[i] for i in range(3) if i not in used},"feedback":history}
def validate(p,q):
    if type(p) is not dict or set(p)!={"method","recommendation","limitations","test_criteria"} or type(p["method"]) is not int or p["method"] not in q["allowed"]:raise ValueError("PROPOSAL")
    for k in ("recommendation","limitations","test_criteria"):
        if type(p[k]) is not str or not 8<=len(p[k])<=600:raise ValueError("REVIEW")
    return p
def advance(history,p):
    q=request(history);validate(p,q);r=evaluate(p["method"])
    best=max([0]+[v["bestPassed"] for v in history]+[r["passed"]])
    return {"requestDigest":digest(q),"proposal":p,"result":r,"bestPassed":best}
def audit(rows):
    if type(rows) is not list or len(rows)!=2:raise ValueError("COUNT")
    before=[]
    for r in rows:
        if r!=advance(before,r["proposal"]):raise ValueError("REPLAY")
        before.append(r)
    return {"reviews":2,"replayed":2,"bestPassed":rows[-1]["bestPassed"],"digest":digest(rows),"productionCertified":False}
