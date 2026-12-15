"""Synthetic canonical object gsplat qualification, not GTA SSIM. Bounded L4 probe."""
import modal
app=modal.App("car-canonical-gsplat-qualification")
image=(modal.Image.debian_slim(python_version="3.10")
       .pip_install("torch==2.4.0","torchvision==0.19.0",extra_index_url="https://download.pytorch.org/whl/cu121")
       .pip_install("https://github.com/nerfstudio-project/gsplat/releases/download/v1.5.3/gsplat-1.5.3%2Bpt24cu121-cp310-cp310-linux_x86_64.whl","numpy==1.26.4"))
@app.function(image=image,gpu="L4",timeout=120,retries=0,scaledown_window=2)
def qualify():
    import torch,time,json
    from gsplat import rasterization
    torch.manual_seed(7)
    t=time.perf_counter()
    dev="cuda"
    n=256
    means=(torch.rand(n,3,device=dev)-.5)*.8
    means[:,2]+=2.0
    q=torch.zeros(n,4,device=dev);q[:,0]=1
    scales=torch.full((n,3),.035,device=dev)
    opacity=torch.full((n,),.8,device=dev)
    truth=torch.rand(n,3,device=dev)
    view=torch.eye(4,device=dev).repeat(2,1,1);view[1,0,3]=.1
    K=torch.tensor([[100.,0.,48.],[0.,100.,48.],[0.,0.,1.]],device=dev).repeat(2,1,1)
    def render(colors):
        rgb,alpha,_=rasterization(means,q,scales,opacity,colors,view,K,96,96)
        return rgb,alpha
    with torch.no_grad():target,_=render(truth)
    logits=torch.zeros(n,3,device=dev,requires_grad=True)
    opt=torch.optim.Adam([logits],lr=.15);losses=[]
    for i in range(16):
        opt.zero_grad()
        out,alpha=render(logits.sigmoid())
        loss=(out-target).square().mean()
        loss.backward();opt.step();losses.append(float(loss.detach()))
    torch.cuda.synchronize()
    assert losses[-1]<losses[0]*.6 and float(alpha.max())>.5
    print("CAR_GSPLAT_PASS",json.dumps(dict(scope="synthetic multi-view canonical object only",device=torch.cuda.get_device_name(),points=n,iterations=16,loss_start=losses[0],loss_end=losses[-1],elapsed_s=time.perf_counter()-t)))
@app.local_entrypoint()
def main():
    qualify.remote()
