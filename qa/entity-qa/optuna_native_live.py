"""Live Optuna search using native Defold renders, not cached objective values."""
import io,json,time,random,subprocess,threading,http.server,functools,zipfile,tarfile,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from gpu_batch_ssim import gpu_scores,cpu_scores
def run(bundle,reference,worker):
 import tempfile,optuna
 optuna.logging.set_verbosity(optuna.logging.WARNING)
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/"bundle").mkdir()
  with tarfile.open(fileobj=io.BytesIO(bundle)) as t:t.extractall(p/"bundle",filter="data")
  with zipfile.ZipFile(io.BytesIO(reference)) as z:
   refs=np.stack([np.asarray(Image.open(io.BytesIO(z.read(f"ref-{i}.png"))).convert("RGB")) for i in range(1,7)])
   old=np.stack([np.asarray(Image.open(io.BytesIO(z.read(f"best/phase-{i}.png"))).convert("RGB")) for i in range(1,7)])
   code=json.loads(z.read("summary.json"))["best"]["code"]
  bf,bt=gpu_scores(refs,old,1,"float64");cf,ct=cpu_scores(refs,old);assert max(np.max(np.abs(bf-cf)),np.max(np.abs(bt-ct)))<1e-8
  def stats(f,t):
   return dict(mean=float(f.mean()),minimum=float(f.min()),p05=float(np.quantile(t,.05)),red=int((t<.8).sum()),yellow=int(((t>=.8)&(t<.9)).sum()),green=int((t>=.9).sum()),strict=int((t>=.95).sum()),frames=f.tolist(),new_red=int(((bt>=.8)&(t<.8)).sum()),lost_green=int(((bt>=.9)&(t<.9)).sum()),lost_strict=int(((bt>=.95)&(t<.95)).sum()),changed_tiles=int((np.abs(t-bt)>1e-5).sum()))
  def rank(s):return (s["red"],s["yellow"],-s["minimum"],-s["mean"])
  def guarded(s):return s["new_red"]==s["lost_green"]==s["lost_strict"]==0 and s["mean"]>=float(bf.mean()) and s["minimum"]>=float(bf.min())
  site=next((p/"bundle").rglob("index.html")).parent
  class Quiet(http.server.SimpleHTTPRequestHandler):
   def log_message(self,*a):pass
  server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(site)));threading.Thread(target=server.serve_forever,daemon=True).start()
  history=[];best=None;meanbest=None;safe=None;best_bytes=None;mean_bytes=None;safe_bytes=None;single={}
  start=time.monotonic()
  try:
   with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--enable-gpu","--disable-software-rasterizer","--use-gl=angle","--use-angle=vulkan","--enable-features=Vulkan","--disable-vulkan-surface"])
    ctx=b.new_context(viewport={"width":960,"height":532},device_scale_factor=1)
    probe=ctx.new_page();probe.set_content("<canvas></canvas>")
    renderer=probe.evaluate("""()=>{let g=document.querySelector('canvas').getContext('webgl2',{failIfMajorPerformanceCaveat:true});if(!g)return '';let e=g.getExtension('WEBGL_debug_renderer_info');return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER)}""");probe.close()
    assert "nvidia" in renderer.lower() and not any(x in renderer.lower() for x in ("swiftshader","llvmpipe","software")),renderer
    page=ctx.new_page();log=[];errors=[]
    page.on("console",lambda m:log.append(m.text) if any(s in m.text for s in ("QA_","ALLEY_","STRUCT_","ERROR:SCRIPT")) else None)
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{server.server_port}/index.html",wait_until="load",timeout=60000)
    for _ in range(120):
     if any("ALLEY_NATIVE_READY" in x for x in log):break
     page.wait_for_timeout(250)
    assert any("ALLEY_NATIVE_READY" in x for x in log),"native ready missing"
    canvas=page.locator("canvas");assert canvas.count()==1 and canvas.evaluate("e=>[e.width,e.height]")==[960,490]
    canvas.click(position={"x":480,"y":245})
    def command(key,ack):
     n=len(log);page.keyboard.down(key);page.wait_for_timeout(160);page.keyboard.up(key);page.wait_for_timeout(120)
     for _ in range(80):
      if any(x.strip().endswith(ack) for x in log[n:]):return
      page.wait_for_timeout(30)
     raise RuntimeError("Missing native acknowledgment "+ack+" "+str(log[-6:]))
    def select(mask):
     command("F9","QA_CLEAR");prefix=""
     for c in str(mask):
      prefix+=c;command(c,"QA_DIGIT "+prefix)
     command("F7","STRUCT_MASK "+str(mask))
    def apply_code(code):
     command("F9","QA_CLEAR");prefix=""
     for c in code:
      prefix+=c;command(c,"QA_DIGIT "+prefix)
     command("F8","QA_APPLIED "+code)
    # Disjoint mask spaces ensure workers do not render duplicate configurations.
    mask_choices=[10] if worker==0 else [14]
    study=optuna.create_study(direction="minimize",sampler=optuna.samplers.TPESampler(seed=97+worker,n_startup_trials=5))
    domains={f"d{i}":list(range(max(0,int(c)-2),min(8,int(c)+2)+1)) for i,c in enumerate(code)}
    study.enqueue_trial(dict(mask=mask_choices[0],**{f"d{i}":int(c) for i,c in enumerate(code)}))
    # Warm start with local one-coordinate changes before TPE proposes joint changes.
    for i,delta in [(0,-1),(1,-1),(2,1),(3,-1),(4,1),(6,-1)]:
     p={f"d{k}":int(c) for k,c in enumerate(code)};p[f"d{i}"]=max(min(domains[f"d{i}"]),min(max(domains[f"d{i}"]),p[f"d{i}"]+delta));study.enqueue_trial(dict(mask=mask_choices[0],**p),skip_if_exists=True)
    seen=set();duplicates=0
    while len(history)<20 and time.monotonic()-start<220:
     trial=study.ask()
     mask=trial.suggest_categorical("mask",mask_choices)
     digits="".join(str(trial.suggest_categorical(k,v)) for k,v in domains.items())
     if (mask,digits) in seen:
      study.tell(trial,state=optuna.trial.TrialState.PRUNED);duplicates+=1
      if duplicates>=80:break
      continue
     seen.add((mask,digits))
     for attempt in range(3):
      try:
       select(mask);apply_code(digits);blobs=[]
       for i in range(1,7):
        command("F"+str(i),"QA_PHASE "+str(i));page.wait_for_timeout(180);blobs.append(canvas.screenshot())
       break
      except RuntimeError as e:
       print("STRUCT_RETRY",mask,str(e),flush=True);page.wait_for_timeout(300)
     else:raise RuntimeError("unrecoverable command failure mask "+str(mask))
     assert not errors and not any("ERROR:SCRIPT" in x for x in log),str(errors)+str(log[-10:])
     frames=np.stack([np.asarray(Image.open(io.BytesIO(v)).convert("RGB")) for v in blobs])
     f,t=gpu_scores(refs,frames,1,"float64");s=stats(f,t);s["mask"]=mask;s["families"]=[name for bit,name in [(1,"facade"),(2,"camera"),(4,"hud"),(8,"world_material"),(16,"car_parts")] if mask&bit];s["guarded"]=bool(guarded(s))
     s["code"]=digits;s["trial"]=trial.number;study.tell(trial,10000*s["red"]+2*s["yellow"]-s["mean"]);history.append(s);print("OPTUNA_NATIVE_TRIAL "+json.dumps(s),flush=True)
     if len(history)==1:single[mask]=blobs
     if best is None or rank(s)<rank(best):best=s;best_bytes=blobs
     if meanbest is None or s["mean"]>meanbest["mean"]:meanbest=s;mean_bytes=blobs
     if s["guarded"] and (safe is None or rank(s)<rank(safe)):safe=s;safe_bytes=blobs
    assert len(history)>=2
    for blobs in (best_bytes,mean_bytes):
     selected=np.stack([np.asarray(Image.open(io.BytesIO(v)).convert("RGB")) for v in blobs])
     f,t=gpu_scores(refs,selected,1,"float64");cf,ct=cpu_scores(refs,selected);assert max(np.max(np.abs(f-cf)),np.max(np.abs(t-ct)))<1e-8
    ctx.close();b.close()
  finally:server.shutdown();server.server_close()
  result=dict(scope="live Optuna TPE six-pose native structural search; not synchronized gameplay",worker=worker,duplicates_pruned=duplicates,renderer=renderer,baseline=stats(bf,bt),history=history,best=best,meanbest=meanbest,safe=safe,cycles=len(history),renderings=len(history)*6,elapsed_s=time.monotonic()-start,stableBaselinePromoted=False)
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
   z.writestr("report.json",json.dumps(result,indent=2))
   for name,blobs in [("best",best_bytes),("meanbest",mean_bytes),("safe",safe_bytes)]+[(f"mask-{m}",v) for m,v in single.items()]:
    if blobs:
     for i,v in enumerate(blobs,1):z.writestr(f"{name}/phase-{i}.png",v)
  return result,buf.getvalue()
