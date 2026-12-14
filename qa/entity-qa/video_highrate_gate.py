"""Strict native 30/60 FPS video scorer; never interpolate, pad or reuse frames."""
import argparse,csv,hashlib,json,subprocess
from pathlib import Path
import numpy as np
from gpu_batch_ssim import cpu_scores,gpu_scores
W,H=960,490
def digest(p):
 h=hashlib.sha256()
 with open(p,"rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def pts(p):
 d=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=best_effort_timestamp_time","-of","json",str(p)]))
 t=np.array([float(x["best_effort_timestamp_time"]) for x in d["frames"]])
 assert len(t)>1 and np.all(np.diff(t)>0)
 return t-t[0]
def grid(t,start,fps,duration):
 n=duration*fps;target=start+np.arange(n)/fps
 lo=int(np.searchsorted(t,start-.45/fps))
 # Continuous source frames: no duplicate index, skipped frame, or nearest-image selection.
 chosen=t[lo:lo+n]
 assert len(chosen)==n,"insufficient original frames"
 err=np.abs(chosen-target)
 assert float(err.max())<=.45/fps,"native frame timestamps do not match fixed clock"
 assert np.max(np.diff(chosen))<=1.5/fps,"dropped frame"
 return lo,lo+n-1,float(err.max())
def stream(p,lo,hi):
 vf=f"select=between(n\\,{lo}\\,{hi}),crop={W}:{H}:0:0"
 c=subprocess.Popen(["ffmpeg","-nostdin","-v","error","-i",str(p),"-vf",vf,"-frames:v",str(hi-lo+1),"-pix_fmt","rgb24","-fps_mode","passthrough","-threads","1","-f","rawvideo","pipe:1"],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 try:
  for i in range(hi-lo+1):
   b=c.stdout.read(W*H*3);assert len(b)==W*H*3,"short native frame"
   yield np.frombuffer(b,dtype=np.uint8).reshape(H,W,3)
 finally:
  c.stdout.close();code=c.wait(timeout=20);assert code==0
def verify_receipt(path,video_hash,fps):
 r=json.loads(Path(path).read_text())
 assert r["video_sha256"]==video_hash and r["engine_render_rate_verified"] is True and r["engine_render_fps"]>=fps and r["dropped_frames"]==0 and r["clock_verified"] is True
 return r
def render(a,b,ga,gb,n,fps,out):
 def filter(i,g):
  lo=g[0];hi=lo+n*fps-1
  return f"[{i}:v]select=between(n\\,{lo}\\,{hi}),crop={W}:{H}:0:0,setpts=N/({fps}*TB),scale=640:326,setsar=1[v{i}]"
 filt=filter(0,ga)+";"+filter(1,gb)+";[v0][v1]hstack=inputs=2[v]"
 subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-i",str(a),"-i",str(b),"-filter_complex_threads","1","-filter_complex",filt,"-map","[v]","-frames:v",str(n*fps),"-fps_mode","passthrough","-an","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-movflags","+faststart",str(out)],check=True)
 assert len(pts(out))==n*fps
def run(a):
 out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
 ha,hb=digest(a.reference),digest(a.candidate)
 ga=grid(pts(a.reference),a.reference_start,a.fps,60);gb=grid(pts(a.candidate),a.candidate_start,a.fps,60)
 verified=False
 if a.reference_receipt and a.candidate_receipt and a.sync_receipt:
  rr=verify_receipt(a.reference_receipt,ha,a.fps);cr=verify_receipt(a.candidate_receipt,hb,a.fps)
  s=json.loads(Path(a.sync_receipt).read_text())
  assert s["reference_sha256"]==ha and s["candidate_sha256"]==hb and s["trace_sha256"]==rr["trace_sha256"]==cr["trace_sha256"]
  assert s["initial_state_equivalent"] is True and s["event_coverage_complete"] is True and s["max_clock_error_s"]<=.5/a.fps and s["entity_state_validation_pass"] is True
  verified=True
 score=[];tiles=[];xs=[];ys=[];parity=[]
 def batch():
  x,y=np.stack(xs),np.stack(ys)
  f,t=gpu_scores(x,y,a.batch,"float64") if a.backend=="cuda" else cpu_scores(x,y)
  if a.backend=="cuda" and (not score or len(score)+len(f)==60*a.fps):
   cf,ct=cpu_scores(x,y);e=float(max(np.max(np.abs(f-cf)),np.max(np.abs(t-ct))));assert e<1e-8;parity.append(e)
  score.extend(f.tolist());tiles.extend(t.tolist());xs.clear();ys.clear()
 for x,y in zip(stream(a.reference,*ga[:2]),stream(a.candidate,*gb[:2])):
  xs.append(x);ys.append(y)
  if len(xs)==a.batch:batch()
 if xs:batch()
 assert len(score)==60*a.fps
 t=np.asarray(tiles);np.save(out/"tiles.npy",t)
 with (out/"frames.csv").open("w",newline="") as f:
  w=csv.writer(f);w.writerow(["frame","time_s","ssim","red","yellow","green"])
  for i,(s,v) in enumerate(zip(score,t)):w.writerow([i,i/a.fps,s,int((v<.8).sum()),int(((v>=.8)&(v<.9)).sum()),int((v>=.9).sum())])
 r={"scope":"state-synchronized" if verified else "fixed-clock diagnostic only","reference_sha256":ha,"candidate_sha256":hb,"fps":a.fps,"native_frames":len(score),"max_grid_error_s":max(ga[2],gb[2]),"backend":a.backend,"parity":parity,"durations":{},"goal_pass":False}
 for n in (15,30,60):
  m=t[:n*a.fps];v=score[:n*a.fps];p=out/f"comparison-{n}s.mp4";render(a.reference,a.candidate,ga,gb,n,a.fps,p)
  r["durations"][str(n)]={"frames":len(v),"mean_ssim":float(np.mean(v)),"min_frame":float(min(v)),"min_region":float(m.min()),"red":int((m<.8).sum()),"yellow":int(((m>=.8)&(m<.9)).sum()),"green":int((m>=.9).sum()),"video_sha256":digest(p)}
 if a.baseline:
  p=Path(a.baseline);old=json.loads((p/"report.json").read_text());prev=np.load(p/"tiles.npy",allow_pickle=False)
  assert old["reference_sha256"]==ha and old["fps"]==a.fps and old["scope"]=="state-synchronized" and prev.shape==t.shape
  r["regressions"]=int((t<prev-1e-6).sum())
  r["goal_pass"]=bool(verified and r["regressions"]==0 and min(score)>=.9 and t.min()>=.9)
 (out/"report.json").write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
 return 0 if not a.require_goal or r["goal_pass"] else 2
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("reference");p.add_argument("candidate");p.add_argument("out");p.add_argument("--fps",type=int,choices=[30,60],default=60);p.add_argument("--reference-start",type=float,default=0);p.add_argument("--candidate-start",type=float,default=0);p.add_argument("--backend",choices=["cpu","cuda"],default="cuda");p.add_argument("--batch",type=int,choices=[1,4,8,16],default=1);p.add_argument("--reference-receipt");p.add_argument("--candidate-receipt");p.add_argument("--sync-receipt");p.add_argument("--baseline");p.add_argument("--require-goal",action="store_true");raise SystemExit(run(p.parse_args()))
