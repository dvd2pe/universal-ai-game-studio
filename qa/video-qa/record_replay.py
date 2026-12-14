"""Capture actual native renderer with a bounded action trace. No video padding."""
import argparse,http.server,threading,time,json,hashlib,subprocess,shutil
from pathlib import Path
from functools import partial
from playwright.sync_api import sync_playwright
def main():
 p=argparse.ArgumentParser();p.add_argument('bundle',type=Path);p.add_argument('out',type=Path);p.add_argument('--trace',type=Path,required=True);p.add_argument('--seconds',type=int,default=60);p.add_argument('--fps',type=int,default=5);p.add_argument('--code');a=p.parse_args()
 a.out.mkdir(parents=True,exist_ok=True);frames=a.out/'frames';frames.mkdir(exist_ok=True)
 trace=json.loads(a.trace.read_text());events=trace['events'];assert all(0<=e['t']<a.seconds and e['t']+e['hold']<a.seconds-1/a.fps for e in events)
 class Quiet(http.server.SimpleHTTPRequestHandler):
  def log_message(self,*args):pass
 site=next(a.bundle.rglob('index.html')).parent
 srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(site)));threading.Thread(target=srv.serve_forever,daemon=True).start()
 rows=[];timing=[];errors=[];logs=[]
 try:
  with sync_playwright() as pw:
   opts={'headless':True,'args':['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']}
   if shutil.which('chromium'):opts['executable_path']=shutil.which('chromium')
   browser=pw.chromium.launch(**opts);ctx=browser.new_context(viewport={'width':960,'height':532},device_scale_factor=1);page=ctx.new_page()
   page.on('console',lambda m:logs.append(m.text()) if 'ALLEY_' in m.text() or 'QA_' in m.text() or 'ERROR:SCRIPT' in m.text() else None)
   page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'http://127.0.0.1:{srv.server_port}/index.html',wait_until='load',timeout=60000)
   for _ in range(120):
    if any('ALLEY_NATIVE_READY' in x for x in logs):break
    page.wait_for_timeout(250)
   assert any('ALLEY_NATIVE_READY' in x for x in logs),'engine not ready'
   canvas=page.locator('canvas');assert canvas.evaluate('(e)=>[e.width,e.height]')==[960,490];canvas.click(position={'x':480,'y':245})
   if a.code:
    assert len(a.code)==8 and all(c in '012345678' for c in a.code)
    for key in ['F9',*a.code,'F8']:
     page.keyboard.down(key);page.wait_for_timeout(160);page.keyboard.up(key);page.wait_for_timeout(120)
    assert any('QA_APPLIED '+a.code in x for x in logs),'candidate code unacknowledged'
   edges=sorted([(e['t'],e['key'],True) for e in events]+[(e['t']+e['hold'],e['key'],False) for e in events]);j=0;start=time.monotonic()
   for i in range(a.seconds*a.fps):
    target=i/a.fps
    while True:
     now=time.monotonic()-start
     while j<len(edges) and edges[j][0]<=min(now,target):
      t,k,down=edges[j];(page.keyboard.down if down else page.keyboard.up)(k);rows.append({'scheduled':t,'actual':time.monotonic()-start,'key':k,'down':down});j+=1
     if now>=target:break
     time.sleep(min(.01,target-now))
    t=time.monotonic()-start;canvas.screenshot(path=str(frames/f'{i:05d}.png'),timeout=5000);timing.append(t)
   while time.monotonic()-start<a.seconds:time.sleep(.01)
   assert j==len(edges) and not errors and not any('ERROR:SCRIPT' in x for x in logs),(j,len(edges),errors)
   elapsed=time.monotonic()-start;ctx.close();browser.close()
 finally:srv.shutdown();srv.server_close()
 max_lag=max(abs(t-i/a.fps) for i,t in enumerate(timing));max_event=max((abs(r['actual']-r['scheduled']) for r in rows),default=0)
 video=a.out/'candidate.mp4';subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-framerate',str(a.fps),'-i',str(frames/'%05d.png'),'-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(video)],check=True)
 receipt={'scope':'native observed replay; reference clock not established by this receipt','trace_sha256':hashlib.sha256(a.trace.read_bytes()).hexdigest(),'video_sha256':hashlib.sha256(video.read_bytes()).hexdigest(),'candidate_code':a.code,'frames':len(timing),'fps':a.fps,'duration':a.seconds,'elapsed':elapsed,'max_frame_lag_s':max_lag,'max_event_lag_s':max_event,'events':rows,'engine_log':logs[-100:],'runtime_errors':errors,'timing_pass':max_lag<=.2 and max_event<=.2}
 (a.out/'capture.json').write_text(json.dumps(receipt,indent=2));print(json.dumps({k:v for k,v in receipt.items() if k not in ('events','engine_log')}),flush=True)
 shutil.rmtree(frames)
if __name__=='__main__':main()
