"""Cross-runner recovery qualification; public procedural fixtures only."""
import hashlib,json,math,os,sys,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
P=Path(sys.argv[2]);P.mkdir(parents=True,exist_ok=True)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):
 t=p.with_suffix(".tmp")
 with t.open("w") as f:json.dump(x,f,sort_keys=True);f.flush();os.fsync(f.fileno())
 os.replace(t,p)
def boot():return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
def calc(k):
 # procedural geometry: 4096 ray-plane intersection distances per chunk
 return [round((1+(i%17)/17+k/12)/math.sqrt(1+(i%31/31)**2),9) for i in range(4096)]
def build(k):
 p=P/f"chunk-{k}.json";save(p,calc(k));return digest(p)
if sys.argv[1]=="checkpoint":
 with ThreadPoolExecutor(max_workers=2) as pool: hashes=dict(zip(map(str,range(4)),pool.map(build,range(4))))
 save(P/"state.json",{"scope":"public procedural ray fixture","code":digest(Path(__file__)),"boot":boot(),"hashes":hashes,"deadline_s":240,"created":time.time()})
 # An unfinished output must never be treated as committed.
 (P/"chunk-4.tmp").write_text("interrupted output")
 print("CVP_CHECKPOINT",digest(P/"state.json"),flush=True)
elif sys.argv[1]=="restore":
 s=json.loads((P/"state.json").read_text());assert s["boot"]!=boot(),"not a new VM boot"
 assert s["code"]==digest(Path(__file__))
 assert digest(P/"state.json")==os.environ["EXPECTED"]
 for k,h in s["hashes"].items():assert digest(P/f"chunk-{k}.json")==h
 # Simulate one damaged restored output; keep the manifest intact.
 with (P/"chunk-1.json").open("a") as f:f.write("corrupt")
 good=[];bad=[]
 for k,h in s["hashes"].items():
  (good if digest(P/f"chunk-{k}.json")==h else bad).append(int(k))
 assert good==[0,2,3] and bad==[1]
 assert (P/"chunk-4.tmp").exists();(P/"chunk-4.tmp").unlink()
 pending=bad+list(range(4,12))
 with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(build,pending))
 for k in range(12):assert json.loads((P/f"chunk-{k}.json").read_text())==calc(k)
 for k in good:assert digest(P/f"chunk-{k}.json")==s["hashes"][str(k)]
 elapsed=time.time()-s["created"]
 r={"different_boot":True,"retained":good,"repaired":bad,"recomputed":pending,"chunks":12,"values":49152,"elapsed_from_checkpoint_s":elapsed,"deadline_s":s["deadline_s"],"deadline_pass":elapsed<=s["deadline_s"],"production_green":False}
 save(P/"receipt.json",r);print("CVP_RECOVERY",json.dumps(r),flush=True)
 assert r["deadline_pass"]
else:raise ValueError("invalid mode")
