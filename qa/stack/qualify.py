"""Public synthetic qualification only: never claims GTA integration."""
import argparse, hashlib, json, time, os
from pathlib import Path
import numpy as np
def sam2(out):
    import torch,cv2
    from sam2.build_sam import build_sam2_video_predictor
    torch.set_num_threads(2)
    root=out/'frames';root.mkdir(exist_ok=True)
    truth=[]
    for i in range(5):
        a=np.full((256,256,3),45,np.uint8); mask=np.zeros((256,256),np.uint8)
        cv2.ellipse(mask,(90+12*i,125),(37,24),0,0,360,1,-1)
        a[mask>0]=(25,180,240)
        cv2.imwrite(str(root/f'{i:05d}.jpg'),a);truth.append(mask>0)
    checkpoint=os.environ['SAM2_CHECKPOINT']
    predictor=build_sam2_video_predictor('configs/sam2.1/sam2.1_hiera_t.yaml',checkpoint,device='cpu',apply_postprocessing=False)
    trials=[]
    for method in ('box','points','mask'):
        start=time.monotonic()
        try:
            with torch.inference_mode():
                state=predictor.init_state(video_path=str(root),offload_video_to_cpu=True,offload_state_to_cpu=True)
                if method=='box': predictor.add_new_points_or_box(state,frame_idx=0,obj_id=1,box=np.array([50,98,130,152],np.float32))
                elif method=='points': predictor.add_new_points_or_box(state,frame_idx=0,obj_id=1,points=np.array([[90,125],[65,125],[30,30]],np.float32),labels=np.array([1,1,0],np.int32))
                else: predictor.add_new_mask(state,frame_idx=0,obj_id=1,mask=truth[0])
                scores={}
                for i,ids,logits in predictor.propagate_in_video(state):
                    m=logits[0,0].cpu().numpy()>0;t=truth[i]
                    scores[i]=float((m&t).sum()/max(1,(m|t).sum()))
            passed=len(scores)==5 and min(scores.values())>=.70
            trials.append(dict(method=method,ious=scores,passed=passed,seconds=time.monotonic()-start))
            if passed:break
        except Exception as e:trials.append(dict(method=method,error=repr(e),passed=False,seconds=time.monotonic()-start))
    return dict(component='sam2',scope='synthetic_temporal_fixture',checks={'checkpoint_loaded':True,'five_frame_iou':any(x['passed'] for x in trials)},trials=trials,checkpoint_sha256=hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest())
def mvs(out):
    import cv2
    rng=np.random.default_rng(42);a=rng.integers(0,255,(160,320),dtype=np.uint8);a=cv2.GaussianBlur(a,(3,3),0)
    d=12;b=np.zeros_like(a);b[:,:-d]=a[:,d:]
    trials=[]
    for block in (5,7,9,11):
        alg=cv2.StereoSGBM_create(minDisparity=0,numDisparities=32,blockSize=block,P1=8*block**2,P2=32*block**2,uniquenessRatio=5)
        disp=alg.compute(a,b).astype(float)/16
        core=disp[12:-12,50:-30];valid=core>0;err=float(np.median(np.abs(core[valid]-d))) if valid.any() else 1e9
        coverage=float(valid.mean());passed=coverage>.9 and err<=.5
        trials.append(dict(block=block,coverage=coverage,error_px=err,passed=passed))
        if passed:break
    return dict(component='mvs',scope='synthetic_rectified_stereo_not_dense_multiview',checks={'stereo_disparity':any(x['passed'] for x in trials)},trials=trials)
def optuna_probe(out):
    import cv2,optuna
    rng=np.random.default_rng(42);clean=rng.integers(0,255,(128,128),dtype=np.uint8);noisy=cv2.GaussianBlur(clean,(5,5),1.2).astype(float)
    def score(p):
        restored=noisy+p*(noisy-cv2.GaussianBlur(noisy,(5,5),1.2));return float(np.mean((restored-clean)**2))
    base=score(0);study=optuna.create_study(sampler=optuna.samplers.TPESampler(seed=42));study.optimize(lambda t:score(t.suggest_float('sharpen',0,4)),n_trials=24)
    return dict(component='optuna',scope='synthetic_image_parameter_search',checks={'improved':study.best_value<base,'trials':len(study.trials)==24},base=base,best=study.best_value,parameters=study.best_params)
def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['sam2','mvs','optuna']);p.add_argument('out');a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    try:r={'sam2':sam2,'mvs':mvs,'optuna':optuna_probe}[a.stage](out)
    except Exception as e:r=dict(component=a.stage,scope='failed_fixture',checks={'executed':False},error=repr(e))
    r['seconds']=time.monotonic()-start;r['production_green']=False
    (out/'receipt.json').write_text(json.dumps(r,indent=2));print(json.dumps(r));return 0 if all(r['checks'].values()) else 1
if __name__=='__main__':raise SystemExit(main())
