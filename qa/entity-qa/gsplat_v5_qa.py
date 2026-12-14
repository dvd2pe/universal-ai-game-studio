"""V5 gsplat multiview adapter. Fixture qualifies real CUDA gradients, not game SSIM."""
import time
def run():
 import torch,gsplat
 from gsplat import rasterization
 torch.manual_seed(42);dev="cuda";assert torch.cuda.is_available()
 x,y=torch.meshgrid(torch.linspace(-1,1,25,device=dev),torch.linspace(-.75,.75,19,device=dev),indexing="xy")
 p=torch.stack([x.flatten(),y.flatten(),torch.full_like(x.flatten(),3.)],1)
 p=torch.cat([p,torch.stack([x.flatten()*.3-.25,y.flatten()*.45,torch.full_like(x.flatten(),2.3)],1)])
 n=len(p);q=torch.zeros(n,4,device=dev);q[:,0]=1
 true_scale=torch.full((n,3),.055,device=dev);opacity=torch.full((n,),.8,device=dev)
 c=torch.stack([.5+.35*torch.sin(p[:,0]*8),.5+.35*torch.cos(p[:,1]*9),.5+.3*torch.sin(p[:,0]*7+p[:,1]*8)],1)
 cams=torch.eye(4,device=dev).repeat(5,1,1);cams[:,0,3]=torch.tensor([-.2,.15,-.1,.1,.24],device=dev)
 K=torch.tensor([[125.,0,80],[0,125.,60],[0,0,1.]],device=dev).repeat(5,1,1)
 def render(m,sc,co,idx,packed=True):
  return rasterization(m,q,sc,opacity,co,cams[idx],K[idx],160,120,packed=packed)[0]
 with torch.no_grad():target=render(p,true_scale,c,[0,1,2,3,4]).detach()
 means=torch.nn.Parameter(p+.015*torch.randn_like(p))
 ls=torch.nn.Parameter(torch.log(true_scale*.8));logits=torch.nn.Parameter(torch.zeros_like(c))
 opt=torch.optim.Adam([{"params":[means],"lr":.003},{"params":[ls],"lr":.015},{"params":[logits],"lr":.12}])
 def pred(idx,packed=True):return render(means,ls.exp(),logits.sigmoid(),idx,packed)
 with torch.no_grad():
  init=float((pred([4])-target[[4]]).square().mean())
  a=pred([0,1,2],True);b=pred([0,1,2],False);parity=float((a-b).abs().max())
 assert parity<1e-4,parity
 torch.cuda.synchronize();t=time.monotonic();grad={}
 for i in range(100):
  opt.zero_grad();out=pred([0,1,2,3]);loss=(out-target[:4]).square().mean();loss.backward()
  if i==0:grad={name:float(v.grad.abs().sum()) for name,v in [("means",means),("scale",ls),("color",logits)]};assert all(x>0 for x in grad.values())
  opt.step()
 torch.cuda.synchronize();elapsed=time.monotonic()-t
 with torch.no_grad():final=float((pred([4])-target[[4]]).square().mean())
 assert final<init*.5,(init,final)
 return {"scope":"synthetic self-render inverse optimization fixture; no GTA, mesh export or Defold claims","gsplat":gsplat.__version__,"gpu":torch.cuda.get_device_name(0),"gaussians":n,"train_views":4,"heldout_views":1,"iterations":100,"gradient_l1":grad,"packed_dense_max_error":parity,"heldout_initial_mse":init,"heldout_final_mse":final,"training_seconds":elapsed,"peak_memory_bytes":torch.cuda.max_memory_allocated()}
