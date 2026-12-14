"""NVIDIA Defold geometry playback, actual native recording, diagnostic comparison.
No synchronized gameplay claim. No artificial frames in raw capture."""
import io,json,time,zipfile,tarfile,threading,functools,http.server,tempfile,base64,subprocess,hashlib
from pathlib import Path
import numpy as np
from playwright.sync_api import sync_playwright
def run(bundle,original):
 import cv2
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/"bundle").mkdir()
  with tarfile.open(fileobj=io.BytesIO(bundle)) as t:t.extractall(p/"bundle",filter="data")
  with zipfile.ZipFile(io.BytesIO(original)) as z:
   rep=json.loads(z.read("report.json"));v=z.read("video/"+rep["video"]["name"])
  assert hashlib.sha256(v).hexdigest()==rep["video"]["sha256"]=="649b97ac00df3edc5c43475f6aff70e679d9835574c721f7c08db8f18087c1f5"
  (p/"original.webm").write_bytes(v)
  site=next((p/"bundle").rglob("index.html")).parent
  class Quiet(http.server.SimpleHTTPRequestHandler):
   def log_message(self,*a):pass
  server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(site)));threading.Thread(target=server.serve_forever,daemon=True).start()
  try:
   with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--enable-gpu","--disable-software-rasterizer","--use-gl=angle","--use-angle=vulkan","--enable-features=Vulkan","--disable-vulkan-surface"])
    ctx=b.new_context(viewport={"width":960,"height":532},device_scale_factor=1)
    probe=ctx.new_page();probe.set_content("<canvas></canvas>")
    renderer=probe.evaluate("""()=>{let g=document.querySelector('canvas').getContext('webgl2',{failIfMajorPerformanceCaveat:true});if(!g)return '';let e=g.getExtension('WEBGL_debug_renderer_info');return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER)}""");probe.close()
    assert "nvidia" in renderer.lower() and not any(x in renderer.lower() for x in ("swiftshader","llvmpipe","software")),renderer
    page=ctx.new_page();log=[];errors=[]
    page.on("console",lambda m:log.append(m.text));page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{server.server_port}/index.html",wait_until="load",timeout=60000)
    for _ in range(120):
     if any("NEURAL_MESH_READY" in x for x in log):break
     page.wait_for_timeout(250)
    assert any("NEURAL_MESH_READY" in x for x in log),log[-12:]
    canvas=page.locator("canvas");assert canvas.count()==1 and canvas.evaluate("e=>[e.width,e.height]")==[960,490]
    canvas.click(position={"x":480,"y":245});page.wait_for_timeout(350)
    (p/"start.png").write_bytes(canvas.screenshot())
    canvas.evaluate("""c=>{const s=c.captureStream(60);const mime=['video/webm;codecs=vp8','video/webm;codecs=vp9','video/webm'].find(x=>MediaRecorder.isTypeSupported(x));const rec=new MediaRecorder(s,{mimeType:mime,videoBitsPerSecond:6000000});const chunks=[];const v=document.createElement('video');v.muted=true;v.srcObject=s;v.style.cssText='position:fixed;left:-10000px;top:0;width:1px;height:1px';document.body.append(v);v.play();const times=[];function cb(t,m){times.push([m.mediaTime,m.presentedFrames,t]);if(!window.__qaCapture.done)v.requestVideoFrameCallback(cb)};window.__qaCapture={rec,chunks,v,times,done:false,start:performance.now()};v.requestVideoFrameCallback(cb);rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};rec.start(1000)}""")
    page.keyboard.down("F8");page.wait_for_timeout(120);page.keyboard.up("F8")
    page.wait_for_timeout(23400)
    assert any("NEURAL_REPLAY_START" in x for x in log) and any("NEURAL_REPLAY_END" in x for x in log),log[-15:]
    meta=page.evaluate("""async()=>{const q=window.__qaCapture;await new Promise(ok=>{q.rec.onstop=ok;q.rec.stop()});q.done=true;q.v.srcObject.getTracks().forEach(t=>t.stop());q.v.remove();q.blob=new Blob(q.chunks,{type:q.rec.mimeType});return {bytes:q.blob.size,times:q.times,elapsed:(performance.now()-q.start)/1000}}""")
    assert 0<meta["bytes"]<50000000
    with (p/"native.webm").open("wb") as f:
     for off in range(0,meta["bytes"],512*1024):
      chunk=page.evaluate("""async([o,n])=>{const b=new Uint8Array(await window.__qaCapture.blob.slice(o,o+n).arrayBuffer());let s='';for(let i=0;i<b.length;i+=16384)s+=String.fromCharCode(...b.subarray(i,i+16384));return btoa(s)}""",[off,512*1024])
      f.write(base64.b64decode(chunk))
    (p/"end.png").write_bytes(canvas.screenshot())
    assert not errors and not any("ERROR:SCRIPT" in x for x in log),str(errors)+str(log[-10:])
    ctx.close();b.close()
  finally:server.shutdown();server.server_close()
  a=cv2.imread(str(p/"start.png"));b=cv2.imread(str(p/"end.png"))
  assert a is not None and b is not None and a.std()>5 and b.std()>5
  pixel_delta=float(np.abs(a.astype(float)-b.astype(float)).mean());assert pixel_delta>.1
  ts=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=best_effort_timestamp_time","-of","json",str(p/"native.webm")]))
  t=np.asarray([float(x["best_effort_timestamp_time"]) for x in ts["frames"]]);assert len(t)>100 and t[-1]-t[0]>=22
  # The two videos use nominal capture time, not proven synchronized state. 25fps is
  # merely a presentation format; raw native recording is preserved separately.
  filter="[0:v]crop=960:490:0:0,scale=640:326,fps=25,pad=640:360:0:34:color=black,drawtext=text='ORIGINALE - video osservato':fontcolor=white:fontsize=16:x=12:y=9[a];[1:v]scale=640:326,fps=25,pad=640:360:0:34:color=black,drawtext=text='DEFOLD - geometria neutra (diagnostica)':fontcolor=white:fontsize=16:x=12:y=9[b];[a][b]hstack=inputs=2[out]"
  outs=[]
  for duration in (15,23):
   out=p/f"comparison-{duration}s.mp4"
   cmd=["ffmpeg","-v","error","-y","-ss","234.48","-i",str(p/"original.webm"),"-i",str(p/"native.webm"),"-filter_complex",filter,"-map","[out]","-t",str(duration),"-an","-c:v","h264_nvenc","-preset","p4","-bf","0","-pix_fmt","yuv420p","-movflags","+faststart",str(out)]
   subprocess.run(cmd,check=True)
   subprocess.run(["ffmpeg","-v","error","-i",str(out),"-f","null","-"],check=True)
   duration_actual=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(out)]));assert abs(duration_actual-duration)<.1
   outs.append({"name":out.name,"duration":duration_actual,"bytes":out.stat().st_size,"sha256":hashlib.sha256(out.read_bytes()).hexdigest()})
  r={"scope":"actual Defold native NVIDIA mesh import and camera replay, neutral geometry only; not synchronized gameplay","renderer":renderer,"native_frames":len(t),"native_duration":float(t[-1]-t[0]),"native_average_fps":float((len(t)-1)/(t[-1]-t[0])),"timestamp_monotonic":bool(np.all(np.diff(t)>0)),"pixel_delta":pixel_delta,"native_import_pass":True,"video_exports":outs,"state_sync_verified":False,"ssim_goal_verified":False,"fps60_verified":False}
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
   z.writestr("report.json",json.dumps(r,indent=2))
   for n in ["start.png","end.png","native.webm"]+[o["name"] for o in outs]:z.write(p/n,n)
  return r,buf.getvalue()
