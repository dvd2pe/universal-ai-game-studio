"""Record actual game canvas frames on NVIDIA hardware. No synthesized frames."""
import json,base64,time,subprocess,hashlib,os
from pathlib import Path
from playwright.sync_api import sync_playwright
def capture(out):
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 events=[(2,"w",3),(6,"a",2),(9,"w",4),(14,"s",3),(18,"d",2),(22,"Enter",.75),(25,"w",3),(29,"a",2),(32,"w",3),(36,"d",2),(39,"s",3),(44,"Enter",.75),(47,"w",4),(52,"a",2),(55,"w",4)]
 r={"scope":"actual public game canvas, no frame padding or interpolation; state not certified","events":[]}
 with sync_playwright() as pw:
  b=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--enable-gpu","--disable-software-rasterizer","--use-gl=angle","--use-angle=vulkan","--enable-features=Vulkan","--disable-vulkan-surface"])
  ctx=b.new_context(viewport={"width":960,"height":540},device_scale_factor=1);p=ctx.new_page()
  # Read renderer of a separate context, not changing the game's context.
  probe=ctx.new_page();probe.set_content("<canvas></canvas>")
  renderer=probe.evaluate("""()=>{let g=document.querySelector('canvas').getContext('webgl2',{failIfMajorPerformanceCaveat:true});if(!g)return '';let e=g.getExtension('WEBGL_debug_renderer_info');return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER)}""")
  probe.close();r["renderer"]=renderer
  assert "nvidia" in renderer.lower() and not any(s in renderer.lower() for s in ("swiftshader","llvmpipe","software")),renderer
  p.goto("https://www.miniplay.com/embed/gta-vice-city",wait_until="domcontentloaded",timeout=45000)
  frame=None
  for _ in range(24):
   p.wait_for_timeout(2500)
   for f in p.frames:
    try:
     q=f.get_by_role("button",name="Play",exact=True)
     if q.count()==1 and q.is_visible():q.click(timeout=2000)
    except Exception:pass
    if "gta-vicecity-webport" in f.url and f.locator("canvas").count():frame=f
   if frame:break
  assert frame,"normal UI did not reach game canvas"
  for _ in range(12):
   p.wait_for_timeout(2500)
   try:
    q=frame.get_by_role("button",name="Later",exact=True)
    if q.count()==1 and q.is_visible():q.click(timeout=2000)
   except Exception:pass
  canvas=frame.locator("canvas").first;canvas.focus(timeout=5000)
  r["framebuffer"]=canvas.evaluate("e=>[e.width,e.height]")
  r["canvas_box"]=canvas.bounding_box()
  def hold(k,sec):
   p.keyboard.down(k);p.wait_for_timeout(int(sec*1000));p.keyboard.up(k);p.wait_for_timeout(800)
  canvas.screenshot(path=str(out/"before-menu.png"));hold("Enter",.75);hold("Enter",.75)
  for i in range(16):
   p.wait_for_timeout(7500)
   if i in (3,6,9):hold("Enter",.75)
  canvas.screenshot(path=str(out/"before.png"))
  # Canvas MediaRecorder captures actual canvas presentations, rather than a fixed-rate screenshot replay.
  info=canvas.evaluate("""c=>{const s=c.captureStream(60);const mime=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(x=>MediaRecorder.isTypeSupported(x));const rec=new MediaRecorder(s,{mimeType:mime,videoBitsPerSecond:6000000});const chunks=[];const v=document.createElement('video');v.muted=true;v.srcObject=s;v.style.cssText='position:fixed;left:-10000px;top:0;width:1px;height:1px';document.body.append(v);v.play();const times=[];function cb(t,m){times.push([m.mediaTime,m.presentedFrames,t]);if(!window.__qaCapture.done)v.requestVideoFrameCallback(cb)};window.__qaCapture={rec,chunks,v,times,done:false,start:performance.now()};v.requestVideoFrameCallback(cb);rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};rec.start(1000);return {mime,track:s.getVideoTracks()[0].getSettings(),clock:performance.now()}}""")
  r["capture_settings"]=info
  start=time.monotonic()
  for t,k,sec in events:
   p.wait_for_timeout(max(0,(start+t-time.monotonic())*1000));down=time.monotonic()-start;p.keyboard.down(k)
   p.wait_for_timeout(max(0,(start+t+sec-time.monotonic())*1000));p.keyboard.up(k);up=time.monotonic()-start
   r["events"].append(dict(key=k,planned=t,hold=sec,down=down,up=up))
  p.wait_for_timeout(max(0,(start+62-time.monotonic())*1000))
  meta=frame.evaluate("""async()=>{const q=window.__qaCapture;await new Promise(ok=>{q.rec.onstop=ok;q.rec.stop()});q.done=true;q.v.srcObject.getTracks().forEach(t=>t.stop());q.v.remove();q.blob=new Blob(q.chunks,{type:q.rec.mimeType});return {bytes:q.blob.size,times:q.times,elapsed:(performance.now()-q.start)/1000}}""")
  r["presented_frames"]=meta["times"];r["elapsed"]=meta["elapsed"]
  print("CAPTURE_BYTES",meta["bytes"],"PRESENTED",len(meta["times"]),flush=True)
  assert 0<meta["bytes"]<=120000000,("recorded size",meta["bytes"])
  raw=out/"reference.webm"
  with raw.open("wb") as f:
   for off in range(0,meta["bytes"],512*1024):
    chunk=frame.evaluate("""async([o,n])=>{const b=new Uint8Array(await window.__qaCapture.blob.slice(o,o+n).arrayBuffer());let s='';for(let i=0;i<b.length;i+=16384)s+=String.fromCharCode(...b.subarray(i,i+16384));return btoa(s)}""",[off,512*1024])
    f.write(base64.b64decode(chunk))
  assert raw.stat().st_size==meta["bytes"]
  canvas.screenshot(path=str(out/"after.png"));ctx.close();b.close()
 # Preserve source timestamps; hardware encode, no FPS filter.
 mp4=out/"reference.mp4"
 encode=["ffmpeg","-nostdin","-v","error","-y","-i",str(raw),"-an","-c:v","h264_nvenc","-preset","p4","-bf","0","-cq","18","-pix_fmt","yuv420p","-vsync","0","-enc_time_base","1:1000","-video_track_timescale","90000","-movflags","+faststart",str(mp4)]
 proc=subprocess.run(encode,capture_output=True,text=True)
 r["nvenc_pass"]=proc.returncode==0
 if proc.returncode:
  r["nvenc_error"]=proc.stderr[-500:]
  subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-i",str(raw),"-an","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-vsync","0","-enc_time_base","1:1000","-video_track_timescale","90000","-movflags","+faststart",str(mp4)],check=True)
  print("NVENC_ACTUAL_CAPTURE_FAILED_CPU_FALLBACK",r["nvenc_error"],flush=True)
 subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(mp4),"-f","null","-"],check=True)
 import numpy as np
 def timestamps(path):
  data=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=best_effort_timestamp_time","-of","json",str(path)]))
  return np.array([float(x["best_effort_timestamp_time"]) for x in data["frames"]])
 source_ts=timestamps(raw);encoded_ts=timestamps(mp4)
 source_monotonic=bool(len(source_ts)>1 and np.all(np.diff(source_ts)>0))
 encoded_monotonic=bool(len(encoded_ts)>1 and np.all(np.diff(encoded_ts)>0))
 r["source_timestamp_monotonic"]=source_monotonic;r["encoded_timestamp_monotonic"]=encoded_monotonic
 r["export_timestamp_pass"]=bool(source_monotonic and encoded_monotonic and len(source_ts)==len(encoded_ts) and np.max(np.abs((source_ts-source_ts[0])-(encoded_ts-encoded_ts[0])))<=.002)
 ts=source_ts;assert len(ts)>1 and ts[-1]>ts[0]
 ts-=ts[0];gaps=np.diff(ts)
 # Check motion freshness on the actual recorded frames, not container metadata.
 import cv2
 c=cv2.VideoCapture(str(raw));last=None;changes=[]
 while True:
  ok,f=c.read()
  if not ok:break
  x=cv2.resize(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),(240,122),interpolation=cv2.INTER_AREA).astype(np.int16)
  changes.append(float(np.abs(x-last).mean()) if last is not None else 0);last=x
 c.release();r["source_decode_count_pass"]=len(changes)==len(ts)
 n=min(len(changes),len(ts));ts=ts[:n];changes=changes[:n];assert n>1
 changes=np.asarray(changes);active=[]
 for e in r["events"]:
  if e["key"]=="Enter":continue
  a=e["planned"]+.4;b=e["planned"]+e["hold"]-.2;mask=(ts>=a)&(ts<=b)
  active.append({"key":e["key"],"start":a,"changed_per_s":float((changes[mask]>.25).sum()/(b-a))})
 rate=float((len(ts)-1)/ts[-1])
 r.update({"frames":len(ts),"actual_encoded_fps":rate,"duration":float(ts[-1]),"p95_gap_ms":float(np.quantile(gaps,.95)*1000),"max_gap_ms":float(gaps.max()*1000),"motion_windows":active,"source_60_gate":bool(source_monotonic and r["source_decode_count_pass"] and rate>=58.2 and len(ts)>=3600 and np.quantile(gaps,.95)<=.025 and gaps.max()<=.05 and all(e["changed_per_s"]>=51 for e in active)),"source_30_gate":bool(source_monotonic and r["source_decode_count_pass"] and rate>=29.1 and all(e["changed_per_s"]>=25.5 for e in active)),"state_verified":False,"source_sha256":hashlib.sha256(raw.read_bytes()).hexdigest(),"video_sha256":hashlib.sha256(mp4.read_bytes()).hexdigest()})
 (out/"report.json").write_text(json.dumps(r,indent=2))
 return {k:v for k,v in r.items() if k not in ("presented_frames","events")}
