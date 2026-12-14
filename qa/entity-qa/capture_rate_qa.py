"""Capture actual display at target rate; certify measured timestamps and motion freshness separately."""
import argparse,hashlib,json,math,os,subprocess,time
from pathlib import Path
import cv2,numpy as np
from playwright.sync_api import sync_playwright
W,H=960,540
def screen_origin(page,ctx):
 # Locate the real framebuffer on the X display; never assume browser chrome is absent.
 session=ctx.new_cdp_session(page);wid=session.send("Browser.getWindowForTarget")["windowId"]
 session.send("Browser.setWindowBounds",{"windowId":wid,"bounds":{"width":1100,"height":680,"left":0,"top":0}})
 assert page.evaluate("()=>[innerWidth,innerHeight,devicePixelRatio]")==[960,540,1]
 page.evaluate("""()=>{for(const [id,pos,col] of [['qa-corner-a','left:0;top:0','#ff00f1'],['qa-corner-b','right:0;bottom:0','#0aff00']]){let e=document.createElement('div');e.id=id;e.style.cssText='position:fixed;z-index:2147483647;width:20px;height:20px;pointer-events:none;'+pos+';background:'+col;document.documentElement.append(e)}}""")
 page.wait_for_timeout(500)
 data=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-f","x11grab","-video_size","1280x720","-i",os.environ["DISPLAY"]+"+0,0","-frames:v","1","-pix_fmt","rgb24","-threads","1","-f","rawvideo","pipe:1"])
 im=np.frombuffer(data,np.uint8).reshape(720,1280,3)
 corners=[]
 for rgb in [(255,0,241),(10,255,0)]:
  yy,xx=np.where((im==rgb).all(axis=2))
  assert len(xx)==400 and xx.max()-xx.min()==19 and yy.max()-yy.min()==19,"clipped or obscured viewport"
  corners.append((int(xx.min()),int(yy.min())))
 x,y=corners[0];assert corners[1]==(x+940,y+520),corners
 page.evaluate("()=>{document.getElementById('qa-corner-a').remove();document.getElementById('qa-corner-b').remove()}")
 page.wait_for_timeout(250)
 return f"{x},{y}"
def audit(path,seconds,fps,motion=True):
 p=Path(path);q=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=best_effort_timestamp_time","-of","json",str(p)]))
 pts=np.asarray([float(f["best_effort_timestamp_time"]) for f in q["frames"]],dtype=float)
 assert len(pts)>1 and np.all(np.diff(pts)>0),"invalid frame timestamps"
 dt=np.diff(pts);span=pts[-1]-pts[0];rate=(len(pts)-1)/span
 c=cv2.VideoCapture(str(p));prev=None;changes=[];n=0
 while True:
  ok,f=c.read()
  if not ok:break
  small=cv2.resize(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),(240,135),interpolation=cv2.INTER_AREA).astype(np.int16)
  if prev is not None:changes.append(float(np.abs(small-prev).mean()))
  prev=small;n+=1
 c.release();assert n==len(pts)
 changed=sum(x>.25 for x in changes);fresh=changed/span
 cadence=rate>=fps*.97 and len(pts)>=seconds*fps*.95 and np.quantile(dt,.95)<=1.5/fps and dt.max()<=3/fps
 return dict(frames=n,seconds=float(span),requested_fps=fps,actual_capture_fps=float(rate),p95_gap_ms=float(np.quantile(dt,.95)*1000),max_gap_ms=float(dt.max()*1000),changed_frames_per_s=float(fresh),motion_luma_threshold=.25,display_cadence_pass=bool(cadence),motion_freshness_pass=bool(fresh>=fps*.85) if motion else None,gate_pass=bool(cadence and motion and fresh>=fps*.85),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
def capture(out,seconds,fps,url=None):
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 video=out/"capture.mkv"
 with sync_playwright() as pw:
  browser=pw.chromium.launch(headless=False,args=["--no-sandbox","--window-position=0,0","--window-size=1100,680"])
  ctx=browser.new_context(viewport={"width":960,"height":540},device_scale_factor=1);page=ctx.new_page()
  if url:
   page.goto(url,wait_until="domcontentloaded",timeout=60000)
   # Source readiness and state must be established separately, not by a generic timer.
   raise RuntimeError("actual game capture requires verified game readiness and trace adapter")
  page.set_content("""<style>html,body{margin:0;overflow:hidden;background:#000}canvas{display:block}</style><canvas width=960 height=540></canvas><script>let c=document.querySelector('canvas'),x=c.getContext('2d'),n=0;window.ticks=[];function draw(t){window.ticks.push(t);x.fillStyle='#182437';x.fillRect(0,0,960,540);x.fillStyle='#eee';x.fillRect((n*17)%960,30,96,460);x.fillStyle='#09c';x.fillRect(0,(n*11)%540,960,36);n++;requestAnimationFrame(draw)}requestAnimationFrame(draw)</script>""")
  page.wait_for_timeout(1200)
  viewport=page.evaluate("()=>[innerWidth,innerHeight,devicePixelRatio]")
  assert viewport==[W,H,1],viewport
  origin=screen_origin(page,ctx)
  page.evaluate("()=>{window.ticks=[]}")
  cmd=["ffmpeg","-nostdin","-v","error","-y","-f","x11grab","-framerate",str(fps),"-video_size",f"{W}x{H}","-draw_mouse","0","-i",os.environ["DISPLAY"]+"+"+origin,"-t",str(seconds),"-an","-c:v","libx264","-preset","ultrafast","-crf","0","-threads","2","-pix_fmt","yuv444p","-fps_mode","passthrough",str(video)]
  proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE);_,err=proc.communicate(timeout=seconds+30)
  assert proc.returncode==0,err.decode()[-500:]
  ticks=page.evaluate("()=>window.ticks");ctx.close();browser.close()
 r=audit(video,seconds,fps)
 gaps=np.diff(ticks);r["browser_raf_fps"]=float(1000/np.median(gaps));r["scope"]="moving independent canvas fixture; actual display capture; not original game"
 (out/"capture-report.json").write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
 assert r["gate_pass"],"capture cadence or motion freshness below target"
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("out");p.add_argument("--seconds",type=int,default=10);p.add_argument("--fps",type=int,choices=[30,60],default=60);a=p.parse_args();capture(a.out,a.seconds,a.fps)
