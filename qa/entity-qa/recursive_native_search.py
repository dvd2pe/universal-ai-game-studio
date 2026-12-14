"""Bounded recursive native search: actual hardware render, exact CUDA, red-first and protected baseline."""
import io,json,hashlib,time,random,subprocess,threading,http.server,functools,zipfile,tarfile
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from gpu_batch_ssim import gpu_scores,cpu_scores
def run(bundle,reference,seed,seconds=180):
 import tempfile
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/"bundle").mkdir()
  with tarfile.open(fileobj=io.BytesIO(bundle)) as t:t.extractall(p/"bundle",filter="data")
  with zipfile.ZipFile(io.BytesIO(reference)) as z:
   refs=np.stack([np.asarray(Image.open(io.BytesIO(z.read(f"ref-{i}.png"))).convert("RGB")) for i in range(1,7)])
   old=np.stack([np.asarray(Image.open(io.BytesIO(z.read(f"best/phase-{i}.png"))).convert("RGB")) for i in range(1,7)])
   base_code=json.loads(z.read("summary.json"))["best"]["code"]
  bf,bt=gpu_scores(refs,old,1,"float64");cf,ct=cpu_scores(refs,old);assert max(np.max(np.abs(bf-cf)),np.max(np.abs(bt-ct)))<1e-8
  def stats(f,t):
   return dict(mean=float(f.mean()),minimum=float(f.min()),p05=float(np.quantile(t,.05)),red=int((t<.8).sum()),yellow=int(((t>=.8)&(t<.9)).sum()),green=int((t>=.9).sum()),strict=int((t>=.95).sum()),frames=f.tolist())
  def rank(s):return (s["red"],s["yellow"],-s["minimum"],-s["p05"],-s["strict"],-s["mean"])
  def guarded(f,t):
   return (not np.any((bt>=.8)&(t<.8)) and not np.any((bt>=.9)&(t<.9)) and not np.any((bt>=.95)&(t<.95)) and not np.any((bt>=.9)&(t<bt-.005)) and f.min()>=bf.min()-.005 and f.mean()>=bf.mean()-.005)
  site=next((p/"bundle").rglob("index.html")).parent
  class Quiet(http.server.SimpleHTTPRequestHandler):
   def log_message(self,*a):pass
  server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(site)));threading.Thread(target=server.serve_forever,daemon=True).start()
  rng=random.Random(seed);seen=set();history=[];best=None;safe=None;best_bytes=None;safe_bytes=None;plateau=0
  baseline=stats(bf,bt);baseline["code"]=base_code
  try:
   with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--enable-gpu","--disable-software-rasterizer","--use-gl=angle","--use-angle=vulkan","--enable-features=Vulkan","--disable-vulkan-surface"])
    ctx=b.new_context(viewport={"width":960,"height":532},device_scale_factor=1)
    probe=ctx.new_page();probe.set_content("<canvas></canvas>")
    renderer=probe.evaluate("""()=>{let g=document.querySelector('canvas').getContext('webgl2',{failIfMajorPerformanceCaveat:true});if(!g)return '';let e=g.getExtension('WEBGL_debug_renderer_info');return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER)}""");probe.close()
    assert "nvidia" in renderer.lower() and not any(x in renderer.lower() for x in ("swiftshader","llvmpipe","software")),renderer
    page=ctx.new_page();log=[];errors=[]
    page.on("console",lambda m:log.append(m.text) if any(s in m.text for s in ("QA_","ALLEY_","ERROR:SCRIPT")) else None)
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
     raise RuntimeError("Missing native acknowledgment "+ack)
    def apply(code):
     command("F9","QA_CLEAR");prefix=""
     for c in code:
      prefix+=c;command(c,"QA_DIGIT "+prefix)
     command("F8","QA_APPLIED "+code)
    start=time.monotonic();code=base_code;command_failures=0;consecutive_failures=0
    while time.monotonic()-start<seconds or not history:
     if history or seen:
      a=list((best or baseline)["code"]);groups=[[0,1,2,3,4],[5,6,7],list(range(8))]
      pool=groups[(seed+len(history))%3] if plateau<5 else groups[2]
      for _ in range(1 if plateau<5 else 3):
       i=rng.choice(pool);a[i]=str(max(0,min(8,int(a[i])+rng.choice([-1,1])*(2 if plateau>=5 else 1))))
      code="".join(a)
      if code in seen:
       if len(seen)>=9**8:break
       code="".join(str(rng.randrange(9)) for _ in range(8))
       if code in seen:continue
     seen.add(code);blobs=None
     for attempt in range(3):
      try:
       apply(code);trial=[]
       for i in range(1,7):
        command("F"+str(i),"QA_PHASE "+str(i));page.wait_for_timeout(120);trial.append(canvas.screenshot())
       blobs=trial;break
      except RuntimeError as e:
       command_failures+=1;print("NATIVE_COMMAND_RETRY",str(e),flush=True);page.wait_for_timeout(250)
     if blobs is None:
      consecutive_failures+=1
      if consecutive_failures>=3:break
      code=base_code;continue
     consecutive_failures=0
     assert not errors and not any("ERROR:SCRIPT" in x for x in log),errors
     frames=np.stack([np.asarray(Image.open(io.BytesIO(v)).convert("RGB")) for v in blobs])
     f,t=gpu_scores(refs,frames,1,"float64");s=stats(f,t);s["code"]=code
     s["new_red"]=int(((bt>=.8)&(t<.8)).sum());s["band_regressions"]=int(((bt>=.8)&(t<.8)).sum()+((bt>=.9)&(t<.9)).sum())
     s["guarded"]=bool(guarded(f,t));s["cycle"]=len(history)+1;s["elapsed_s"]=time.monotonic()-start
     if best is None or rank(s)<rank(best):best=s.copy();best_bytes=blobs;plateau=0
     else:plateau+=1
     if s["guarded"] and rank(s)<rank(baseline) and (safe is None or rank(s)<rank(safe)):safe=s.copy();safe_bytes=blobs
     history.append(s);print("NATIVE_SEARCH_CYCLE "+json.dumps({k:v for k,v in s.items() if k!="frames"}),flush=True)
     if safe and safe["minimum"]>=.9 and safe["red"]==0 and safe["yellow"]==0:break
    assert len(history)>=2,"insufficient recursive evaluations"
    # Exact parity on the selected new render, not only the archived baseline.
    selected=np.stack([np.asarray(Image.open(io.BytesIO(v)).convert("RGB")) for v in best_bytes])
    f,t=gpu_scores(refs,selected,1,"float64");cf,ct=cpu_scores(refs,selected);error=float(max(np.max(np.abs(f-cf)),np.max(np.abs(t-ct))));assert error<1e-8
    ctx.close();b.close()
  finally:server.shutdown();server.server_close()
  result=dict(scope="six fixed poses, independent native renderer; not synchronized gameplay",seed=seed,renderer=renderer,baseline=baseline,best=best,safe=safe,cycles=len(history),renderings=len(history)*6,elapsed_s=time.monotonic()-start,cpu_gpu_error=error,command_failures=command_failures,stableBaselinePromoted=False,goal_reached=False,history=history)
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
   z.writestr("report.json",json.dumps(result,indent=2))
   for i,x in enumerate(best_bytes,1):z.writestr(f"best/phase-{i}.png",x)
   if safe_bytes:
    for i,x in enumerate(safe_bytes,1):z.writestr(f"safe/phase-{i}.png",x)
  return result,buf.getvalue()
