"""Fixed-clock video QA; never certify unsynchronized or incomplete footage."""
import argparse,csv,hashlib,json,math,subprocess
from pathlib import Path
import cv2,numpy as np
W,H=960,490
DURATIONS=(15,30,60)
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def probe(p):
 d=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,avg_frame_rate,r_frame_rate:format=duration','-of','json',str(p)]));s=d['streams'][0];s['duration']=float(d['format']['duration']);return s
def source_rate(p):
 n,d=p['avg_frame_rate'].split('/');return float(n)/float(d) if float(d)>0 else 0
def frames(p,start,n,fps):
 cmd=['ffmpeg','-nostdin','-v','error','-ss',str(start),'-i',str(p),'-t',str(n),'-vf',f'crop={W}:{H}:0:0,fps={fps}','-pix_fmt','rgb24','-f','rawvideo','-threads','1','pipe:1']
 pr=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 try:
  for i in range(n*fps):
   b=pr.stdout.read(W*H*3)
   if len(b)!=W*H*3:raise RuntimeError(f'short video at frame {i}')
   yield np.frombuffer(b,dtype=np.uint8).reshape(H,W,3)
  if pr.stdout.read(1):raise RuntimeError('unexpected trailing frame')
 finally:
  pr.stdout.close()
  pr.wait(timeout=10)
  if pr.returncode!=0:raise RuntimeError('decode failed')
def ssim_map(a,b,backend='cpu'):
 if backend=='cuda':
  import cupy as xp
  from cupyx.scipy.ndimage import gaussian_filter
  a=xp.asarray(a,dtype=xp.float64);b=xp.asarray(b,dtype=xp.float64)
  g=lambda x:gaussian_filter(x,sigma=(1.5,1.5,0),truncate=5/1.5,mode='reflect')
 else:
  xp=np;a=a.astype(np.float64);b=b.astype(np.float64)
  g=lambda x:cv2.GaussianBlur(x,(11,11),1.5,borderType=cv2.BORDER_REFLECT)
 u,v=g(a),g(b);va,vb=xp.maximum(0,g(a*a)-u*u),xp.maximum(0,g(b*b)-v*v);cov=g(a*b)-u*v
 m=((2*u*v+6.5025)*(2*cov+58.5225)/((u*u+v*v+6.5025)*(va+vb+58.5225))).mean(axis=2)
 return xp.asnumpy(m) if backend=='cuda' else m
def tiles(m):return np.array([m[y:y+32,x:x+32].mean() for y in range(0,H,32) for x in range(0,W,32)])
def stats(x):return dict(red=int((x<.8).sum()),yellow=int(((x>=.8)&(x<.9)).sum()),green=int((x>=.9).sum()),mean=float(x.mean()),min=float(x.min()))
def assess(current,previous,synchronized,coverage,fps,source_fps):
 complete=all(d in coverage for d in DURATIONS)
 previous_ok=previous is not None and previous.shape==current.shape
 reg=int((current<previous-1e-6).sum()) if previous_ok else None
 return dict(synchronized=synchronized,coverage_complete=complete,full_rate=fps>=25 and source_fps>=25,baseline_comparable=previous_ok,regressions=reg,goal_pass=bool(synchronized and complete and fps>=25 and source_fps>=25 and previous_ok and reg==0 and np.all(current>=.9)))
def compare_mp4(a,b,sa,sb,n,out,sync):
 tag='SYNC' if sync else 'DIAGNOSTIC'
 f=(f'[0:v]crop={W}:{H}:0:0,scale=640:326,fps=25,setsar=1,pad=640:360:0:34:color=0x161b22,drawtext=text=REFERENCE {tag}:x=16:y=9:fontsize=19:fontcolor=white[l];'
 f'[1:v]crop={W}:{H}:0:0,scale=640:326,fps=25,setsar=1,pad=640:360:0:34:color=0x161b22,drawtext=text=CANDIDATE {tag}:x=16:y=9:fontsize=19:fontcolor=white[r];[l][r]hstack=inputs=2[v]')
 subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',str(sa),'-i',str(a),'-ss',str(sb),'-i',str(b),'-filter_complex_threads','1','-filter_complex',f,'-map','[v]','-t',str(n),'-an','-c:v','libx264','-profile:v','baseline','-level','3.1','-preset','veryfast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],check=True)
 subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(out),'-f','null','-'],check=True)
 assert abs(probe(out)['duration']-n)<.05
def main():
 p=argparse.ArgumentParser();p.add_argument('reference',type=Path);p.add_argument('candidate',type=Path);p.add_argument('out',type=Path);p.add_argument('--reference-start',type=float,default=0);p.add_argument('--candidate-start',type=float,default=0);p.add_argument('--fps',type=int,choices=[5,25],default=5);p.add_argument('--backend',choices=['cpu','cuda'],default='cpu');p.add_argument('--sync-receipt',type=Path);p.add_argument('--baseline',type=Path);p.add_argument('--require-goal',action='store_true');a=p.parse_args()
 a.out.mkdir(parents=True,exist_ok=True);cv2.setNumThreads(1)
 pa,pb=probe(a.reference),probe(a.candidate);assert all(p['width']==W and p['height']>=H for p in (pa,pb));assert min(a.reference_start,a.candidate_start)>=0
 hashes={'reference':sha(a.reference),'candidate':sha(a.candidate)}
 sync=False;sync_reason='No verified shared event/clock receipt'
 if a.sync_receipt:
  r=json.loads(a.sync_receipt.read_text());events=r['events'];assert events and all(e['reference_action']==e['candidate_action'] and abs(e['reference_s']-e['candidate_s'])<=.04 for e in events)
  assert r['video_sha256']==hashes and r['reference_start']==a.reference_start and r['candidate_start']==a.candidate_start and 0<=r['max_clock_error_s']<=.04 and r['verified_duration_s']>=60 and len(r['shared_trace_sha256'])==64 and r['event_coverage_complete'] is True
  sync=True;sync_reason='Bound event and video hashes, verified clock receipt supplied'
 avail=min(pa['duration']-a.reference_start,pb['duration']-a.candidate_start);coverage=[n for n in DURATIONS if avail>=n];results={str(n):{'status':'INSUFFICIENT_REAL_FOOTAGE'} for n in DURATIONS}
 alltiles=[];rows=[];prev_a=prev_b=None;parity=[]
 if coverage:
  n=max(coverage)
  for i,(x,y) in enumerate(zip(frames(a.reference,a.reference_start,n,a.fps),frames(a.candidate,a.candidate_start,n,a.fps))):
   m=ssim_map(x,y,a.backend)
   if a.backend=='cuda' and i in (0,n*a.fps-1):
    e=float(np.max(np.abs(m-ssim_map(x,y,'cpu'))));assert e<1e-8;parity.append(e)
   t=tiles(m);alltiles.append(t);motion=None
   if prev_a is not None:
    da=np.mean(np.abs(x.astype(np.int16)-prev_a.astype(np.int16)));db=np.mean(np.abs(y.astype(np.int16)-prev_b.astype(np.int16)));motion=float(abs(da-db)/255)
   rows.append(dict(frame=i,t=i/a.fps,ssim=float(m.mean()),motion_delta_error=motion,**{k:v for k,v in stats(t).items() if k in ('red','yellow','green')}));prev_a,prev_b=x,y
  assert len(rows)==n*a.fps
  mat=np.stack(alltiles);np.save(a.out/'tiles.npy',mat)
  with (a.out/'frames.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
  for n in coverage:
   m=mat[:n*a.fps];rr=rows[:n*a.fps];mp=a.out/f'comparison-{n}s.mp4';compare_mp4(a.reference,a.candidate,a.reference_start,a.candidate_start,n,mp,sync)
   results[str(n)]=dict(status='MEASURED' if sync else 'DIAGNOSTIC_ONLY',frames=len(rr),frame_ssim=float(np.mean([r['ssim'] for r in rr])),motion_delta_error=float(np.mean([r['motion_delta_error'] for r in rr[1:]])),tiles=stats(m),mp4_sha256=sha(mp))
  prev=None
  if a.baseline:
   meta=json.loads((a.baseline/'report.json').read_text());assert meta['video_sha256']['reference']==hashes['reference'] and meta['reference_start']==a.reference_start and meta['fps']==a.fps and meta['gate']['synchronized'] and sync
   prev=np.load(a.baseline/'tiles.npy',allow_pickle=False)
  gate=assess(mat,prev,sync,coverage,a.fps,min(source_rate(pa),source_rate(pb)))
 else:gate=dict(goal_pass=False,synchronized=False,coverage_complete=False)
 report=dict(video_sha256=hashes,reference_start=a.reference_start,candidate_start=a.candidate_start,fps=a.fps,source_fps=[source_rate(pa),source_rate(pb)],backend=a.backend,cuda_parity=parity,available_seconds=avail,sync_reason=sync_reason,durations=results,gate=gate)
 (a.out/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));return 0 if not a.require_goal or gate['goal_pass'] else 2
if __name__=='__main__':raise SystemExit(main())
