"""Public CVP coordinator qualification. Synthetic data only, no game assets."""
import concurrent.futures as cf
import hashlib, json, os, sys, time
from pathlib import Path
TASKS={"inventory":([], ["stale_schema","canonical_schema"]),"geometry":([],["build"]),"states":(["inventory"],["build"]),"physics":(["geometry"],["build"]),"qa":(["states","physics"],["audit"])}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj):
 t=p.with_suffix(".tmp")
 with t.open("w") as f:json.dump(obj,f,sort_keys=True);f.flush();os.fsync(f.fileno())
 os.replace(t,p)
def task(k,method,root):
 t=time.monotonic()
 if method=="stale_schema":return {"ok":False,"error":"SCHEMA_MISMATCH","seconds":time.monotonic()-t}
 if k=="inventory": result={"nodes":["menu","walk","drive"],"schema":2}
 elif k=="geometry":result={"vertices":[[0,0],[1,0],[1,1],[0,1]],"area":1}
 elif k=="states":
  a=json.loads((root/"inventory.json").read_text());assert a["schema"]==2
  result={"transitions":[[a["nodes"][i],a["nodes"][i+1]] for i in range(2)]}
 elif k=="physics":
  a=json.loads((root/"geometry.json").read_text());v=a["vertices"];area=abs(sum(v[i][0]*v[(i+1)%4][1]-v[(i+1)%4][0]*v[i][1] for i in range(4)))/2
  assert area==a["area"];result={"area":area}
 else:
  assert json.loads((root/"states.json").read_text())["transitions"]==[["menu","walk"],["walk","drive"]]
  assert json.loads((root/"physics.json").read_text())["area"]==1
  result={"checks":2,"scope":"synthetic"}
 save(root/(k+".json"),result)
 return {"ok":True,"seconds":time.monotonic()-t,"hash":sha(root/(k+".json"))}
def main(root,run,parent):
 root.mkdir(parents=True,exist_ok=True);p=root/"state.json";t=time.monotonic()
 if p.exists():
  s=json.loads(p.read_text());assert s["last_run"]==parent and run not in s["runs"]
  assert s["code"]==sha(Path(__file__))
  for k,v in s["tasks"].items():
   if v["status"]=="PASS":assert sha(root/(k+".json"))==v["hash"]
  print("PARENT_EVIDENCE_VERIFIED",flush=True)
 else:
  assert parent=="0"
  s={"code":sha(Path(__file__)),"tasks":{k:{"status":"READY","attempts":[]} for k in TASKS},"runs":[],"issues":[],"scope":"synthetic fixture only","production_green":False,"gta_eta_seconds":None}
 s["runs"].append(run);s["last_run"]=run
 ready=[k for k,(deps,methods) in TASKS.items() if s["tasks"][k]["status"]=="READY" and all(s["tasks"][d]["status"]=="PASS" for d in deps)]
 def execute(k):
  v=s["tasks"][k];attempts=[]
  for method in TASKS[k][1][len(v["attempts"]):]:
   r=task(k,method,root);attempts.append(dict(method=method,**r))
   if r["ok"]:break
  return k,attempts
 with cf.ThreadPoolExecutor(max_workers=2) as pool:
  for k,attempts in pool.map(execute,ready):
   v=s["tasks"][k];v["attempts"].extend(attempts)
   for a in attempts:
    if not a["ok"]:s["issues"].append({"task":k,"error":a["error"],"status":"OPEN"})
   if attempts and attempts[-1]["ok"]:
    v.update(status="PASS",hash=attempts[-1]["hash"])
    for issue in s["issues"]:
     if issue["task"]==k and issue["status"]=="OPEN":issue.update(status="FIXED",evidence=v["hash"])
   else:v["status"]="BLOCKED"
 remaining=[k for k,v in s["tasks"].items() if v["status"]!="PASS"]
 s["decision"]="FIXTURE_COMPLETE_PRODUCTION_BLOCKED" if not remaining else "CONTINUE" if any(s["tasks"][k]["status"]=="READY" and all(s["tasks"][d]["status"]=="PASS" for d in TASKS[k][0]) for k in remaining) else "BLOCKED"
 s.setdefault("layers",[]).append({"run":run,"ready":ready,"seconds":time.monotonic()-t,"remaining":len(remaining)})
 save(p,s);print(json.dumps(s),flush=True)
if __name__=="__main__":main(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
