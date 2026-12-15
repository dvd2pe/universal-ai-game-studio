"""Durable fail-closed stage worker. Public CPU fixture qualification only.
Private production gates must be supplied by an authorized private executor.
The controller does not trust a workflow exit code as a production receipt.
"""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
STAGES = {
 "rgbd_build": {"deps":[], "methods":[["rgbd_qualify.py","build"]], "receipt":"checkpoint.json"},
 "tracking_build": {"deps":[], "methods":[["rgbd_track.py","build"]], "receipt":"tracking-checkpoint.json"},
 "rgbd_audit": {"deps":["rgbd_build"], "methods":[["rgbd_qualify.py","audit"]], "receipt":"audit.json"},
 "tracking_audit": {"deps":["tracking_build"], "methods":[["rgbd_track.py","audit"]], "receipt":"tracking-audit.json"},
}
ROOT=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def atomic(p,x):
 t=p.with_suffix(".tmp");t.write_text(json.dumps(x,indent=2,allow_nan=False));os.replace(t,p)
def code_hash():
 h=hashlib.sha256()
 for name in ("durable_stack_worker.py","rgbd_qualify.py","rgbd_track.py"):
  h.update((ROOT/name).read_bytes())
 return h.hexdigest()
def validate(stage,folder):
 p=folder/STAGES[stage]["receipt"];d=json.loads(p.read_text())
 if d.get("production_green") is not False:raise ValueError("fixture cannot be production green")
 if stage.endswith("_audit"):
  if not d.get("checks") or not all(v is True for v in d["checks"].values()):raise ValueError("audit failed")
 elif stage=="rgbd_build":
  if len(d["candidates"])<3:raise ValueError("insufficient candidates")
  w=next(c for c in d["candidates"] if c["file"]==d["winner"])
  if sha(folder/w["file"])!=w["sha256"]:raise ValueError("mesh hash mismatch")
 elif stage=="tracking_build":
  if len(d["development"])<3 or len(d["selected"])!=3:raise ValueError("insufficient candidates")
 return sha(p)
def verify(folder,state):
 if state["code_hash"]!=code_hash():raise ValueError("checkpoint belongs to different code")
 for k,v in state["files"].items():
  p=(folder/k).resolve();p.relative_to(folder.resolve())
  if not p.is_file() or sha(p)!=v:raise ValueError("corrupt checkpoint "+k)
 for n,r in state["stages"].items():
  if r["status"]=="FIXTURE_PASS" and validate(n,folder)!=r["receipt_sha256"]:raise ValueError("receipt mismatch")
def snapshot(folder,state):
 state["files"]={str(p.relative_to(folder)):sha(p) for p in sorted(folder.rglob("*")) if p.is_file() and p.name not in ("state.json","state.tmp")}
 atomic(folder/"state.json",state)
def tick(folder,run_id,parent):
 folder.mkdir(parents=True,exist_ok=True)
 p=folder/"state.json"
 if p.exists():
  state=json.loads(p.read_text());verify(folder,state)
  if state["last_run"]!=parent or run_id in state["runs"]:raise ValueError("unexpected parent or duplicate run")
 else:
  if parent!="0":raise ValueError("missing parent checkpoint")
  state={"code_hash":code_hash(),"stages":{n:{"status":"PENDING","attempts":[]} for n in STAGES},"files":{},"runs":[],"last_run":"0","production_green":False}
 t=time.monotonic();state["runs"].append(run_id);state["last_run"]=run_id
 # One ready layer per GitHub run. All independent runnable stages are processed; no fixed generation count.
 ready=[n for n,s in STAGES.items() if state["stages"][n]["status"]=="PENDING" and all(state["stages"][k]["status"]=="FIXTURE_PASS" for k in s["deps"])]
 for n in ready:
  rec=state["stages"][n];s=STAGES[n]
  for argv in s["methods"][len(rec["attempts"]):]:
   before=time.monotonic();error=None
   try:
    proc=subprocess.run([sys.executable,str(ROOT/argv[0]),argv[1],str(folder)],timeout=120,capture_output=True,text=True)
    (folder/(n+".log")).write_text(proc.stdout+proc.stderr)
    if proc.returncode:raise RuntimeError("exit "+str(proc.returncode))
    rec["receipt_sha256"]=validate(n,folder);rec["status"]="FIXTURE_PASS"
   except Exception as e:
    error=str(e);rec["status"]="PENDING"
   rec["attempts"].append({"method":argv,"seconds":time.monotonic()-before,"error":error})
   snapshot(folder,state)
   if rec["status"]=="FIXTURE_PASS":break
  if rec["status"]!="FIXTURE_PASS":rec["status"]="BLOCKED_METHODS_EXHAUSTED"
 state["layer_seconds"]=time.monotonic()-t
 if all(x["status"]=="FIXTURE_PASS" for x in state["stages"].values()):
  state["decision"]="FIXTURE_COMPLETE_PRODUCTION_BLOCKED"
 elif any(state["stages"][n]["status"]=="PENDING" and all(state["stages"][d]["status"]=="FIXTURE_PASS" for d in s["deps"]) for n,s in STAGES.items()):
  state["decision"]="CONTINUE"
 else:state["decision"]="BLOCKED"
 snapshot(folder,state)
 print(json.dumps({"decision":state["decision"],"layer_seconds":state["layer_seconds"],"runs":state["runs"],"stages":state["stages"],"production_green":False}),flush=True)
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("folder");p.add_argument("run_id");p.add_argument("parent");a=p.parse_args();tick(Path(a.folder).resolve(),a.run_id,a.parent)
