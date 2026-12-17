"""Reusable bounded problem-solver protocol, public synthetic checkpoint QA only.
The model is never allowed to dispatch, certify, alter authority or run arbitrary code.
Each slot has its own request and history. No private project data is accepted.
"""
import json, hashlib, os, sqlite3, tempfile, subprocess, sys
from pathlib import Path
MODEL="ggml-org/GLM-5.3-Flash-GGUF"
REV="93ae818df1f051c6ae901ca798baf5e13be654b3"
METHODS=("plain_snapshot","atomic_snapshot","transactional_revision_journal")
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def check_slot(k):
    if type(k) is not int or not 1<=k<=9:raise ValueError("SLOT")
def worker(path,method,revision,receipt,crash=False):
    path=Path(path)
    if method==2:
        c=sqlite3.connect(path)
        c.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, rev INTEGER, receipt TEXT UNIQUE)")
        c.execute("INSERT OR IGNORE INTO state VALUES (1,0,'initial')")
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT rev,receipt FROM state WHERE id=1").fetchone()
        if revision<=row[0] or receipt==row[1]:c.rollback();c.close();return
        c.execute("UPDATE state SET rev=?,receipt=? WHERE id=1",(revision,receipt))
        if crash:os._exit(73)
        c.commit();c.close();return
    s={"revision":revision,"receipt":receipt}
    if method==0:
        with path.open("w") as f:
            if crash:f.write("{");f.flush();os.fsync(f.fileno());os._exit(73)
            f.write(canonical(s));f.flush();os.fsync(f.fileno())
    elif method==1:
        tmp=path.with_suffix(".tmp")
        with tmp.open("w") as f:
            f.write(canonical(s));f.flush();os.fsync(f.fileno())
        if crash:os._exit(73)
        os.replace(tmp,path)
    else:raise ValueError("METHOD")
def read(path,method):
    try:
        if method==2:
            with sqlite3.connect(path) as c:
                v,r=c.execute("SELECT rev,receipt FROM state WHERE id=1").fetchone()
            return {"revision":v,"receipt":r}
        return json.loads(Path(path).read_text())
    except (ValueError,TypeError,OSError,sqlite3.Error):return None
def evaluate(slot,method):
    check_slot(slot)
    if type(method) is not int or method not in range(3):raise ValueError("METHOD")
    revision=slot+2; base={"revision":revision,"receipt":"accepted"}
    results={}
    # Actual filesystem and separate process per transition; no mock result.
    for scenario in ("interrupted","stale","duplicate","restart"):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"checkpoint")
            def call(rev,receipt,crash=False):
                return subprocess.run([sys.executable,"-I",str(Path(__file__).resolve()),"worker",path,str(method),str(rev),receipt,str(int(crash))],capture_output=True,timeout=10).returncode
            if call(revision,"accepted")!=0:raise RuntimeError("INITIALIZE")
            if scenario=="interrupted":
                if call(revision+1,"next",True)!=73:raise RuntimeError("CRASH_NOT_INJECTED")
                results[scenario]=read(path,method)==base
            elif scenario=="stale":
                if call(revision-1,"stale")!=0:raise RuntimeError("STALE_WRITE")
                results[scenario]=read(path,method)==base
            elif scenario=="duplicate":
                if call(revision+1,"accepted")!=0:raise RuntimeError("DUPLICATE_WRITE")
                results[scenario]=read(path,method)==base
            else:
                results[scenario]=read(path,method)==base and call(revision+1,"next")==0 and read(path,method)=={"revision":revision+1,"receipt":"next"}
    return {"method":method,"cases":results,"passed":sum(results.values()),"total":4}
def request(slot,history):
    check_slot(slot)
    if type(history) is not list or len(history)>=2:raise ValueError("ROUND")
    # Receipts are independently replayed by the caller before use; model sees only generic result fields.
    tried=[]
    for r in history:
        if type(r) is not dict or set(r)!={"requestDigest","proposal","qa","bestPassed"}:raise ValueError("HISTORY")
        m=r["proposal"]["method"]
        if type(m) is not int or m not in range(3) or m in tried:raise ValueError("DUPLICATE")
        tried.append(m)
    return {"schema":"PUBLIC_SOLVER_REQUEST_V1","slot":slot,"round":len(history)+1,"allowed":[i for i in range(3) if i not in tried],"methods":{str(i):METHODS[i] for i in range(3) if i not in tried},"feedback":[{"method":r["proposal"]["method"],"qa":r["qa"],"bestPassed":r["bestPassed"]} for r in history]}
def validate_request(q):
    if type(q) is not dict or set(q)!={"schema","slot","round","allowed","methods","feedback"} or q["schema"]!="PUBLIC_SOLVER_REQUEST_V1":raise ValueError("REQUEST")
    check_slot(q["slot"])
    if q["round"] not in (1,2) or type(q["feedback"]) is not list or len(q["feedback"])!=q["round"]-1:raise ValueError("ROUND")
    tried=[]
    for r in q["feedback"]:
        if type(r) is not dict or set(r)!={"method","qa","bestPassed"} or type(r["method"]) is not int or r["method"] not in range(3):raise ValueError("FEEDBACK")
        m=r["method"]
        expected=evaluate(q["slot"],m)
        if r["qa"]!=expected or r["bestPassed"]!=expected["passed"]:raise ValueError("QA_MISMATCH")
        tried.append(m)
    allowed=[i for i in range(3) if i not in tried]
    if q["allowed"]!=allowed or q["methods"]!={str(i):METHODS[i] for i in allowed}:raise ValueError("ALLOWED")
    return q
def proposal(q,p):
    if type(p) is not dict or set(p)!={"method","diagnosis"} or type(p["method"]) is not int or p["method"] not in q["allowed"] or type(p["diagnosis"]) is not str or not 8<=len(p["diagnosis"])<=240:raise ValueError("PROPOSAL")
    return p
def advance(slot,history,p):
    q=request(slot,history);proposal(q,p)
    r=evaluate(slot,p["method"])
    return {"requestDigest":digest(q),"proposal":p,"qa":r,"bestPassed":max([0,r["passed"]]+[v["bestPassed"] for v in history])}
def audit(slot,history):
    check_slot(slot)
    if len(history) not in (1,2):raise ValueError("COUNT")
    before=[]
    for r in history:
        if advance(slot,before,r["proposal"])!=r:raise ValueError("REPLAY")
        before.append(r)
    return {"slot":slot,"rounds":len(history),"bestPassed":history[-1]["bestPassed"],"digest":digest(history)}
if __name__=="__main__":
    if len(sys.argv)!=7 or sys.argv[1]!="worker":raise SystemExit(2)
    worker(sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),sys.argv[5],bool(int(sys.argv[6])))
