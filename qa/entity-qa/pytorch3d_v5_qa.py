"""PyTorch3D native CUDA differentiable mesh qualification.
The fixed independent fixture tests geometry and color gradients with a held-out camera."""
import time
def run():
 import torch
 from pytorch3d import __version__
 from pytorch3d.structures import Meshes
 from pytorch3d.renderer import (PerspectiveCameras,look_at_view_transform,
   RasterizationSettings,MeshRasterizer,MeshRenderer,SoftSilhouetteShader,
   TexturesVertex,SoftPhongShader,PointLights,BlendParams)
 device=torch.device("cuda");assert torch.cuda.is_available()
 # Independently authored asymmetric tetrahedron, known ground truth.
 v=torch.tensor([[-.65,-.45,-.15],[.65,-.45,-.15],[.10,.65,-.15],[.08,.04,.65]],device=device)
 f=torch.tensor([[0,2,1],[0,1,3],[1,2,3],[2,0,3]],device=device)
 rgb=torch.tensor([[.8,.15,.1],[.12,.8,.2],[.12,.2,.9],[.85,.7,.15]],device=device)
 R,T=look_at_view_transform(dist=3,elev=[10,20,5,15],azim=[0,60,130,220],device=device)
 def render(v,c,idx):
  n=len(idx);cam=PerspectiveCameras(device=device,R=R[idx],T=T[idx],focal_length=1.6)
  meshes=Meshes(verts=[v]*n,faces=[f]*n,textures=TexturesVertex(verts_features=c[None].expand(n,-1,-1)))
  blend=BlendParams(sigma=1e-4,gamma=1e-4,background_color=(0.,0.,0.))
  raster=MeshRasterizer(cameras=cam,raster_settings=RasterizationSettings(image_size=96,blur_radius=.00092,faces_per_pixel=16,bin_size=0))
  lights=PointLights(device=device,location=[[0.,0.,-3.]],ambient_color=((.8,.8,.8),),diffuse_color=((.2,.2,.2),),specular_color=((0.,0.,0.),))
  return MeshRenderer(rasterizer=raster,shader=SoftPhongShader(device=device,cameras=cam,lights=lights,blend_params=blend))(meshes)
 with torch.no_grad():target=render(v,rgb,[0,1,2,3]).detach()
 torch.manual_seed(42);verts=torch.nn.Parameter(v+.08*torch.randn_like(v));logits=torch.nn.Parameter(torch.zeros_like(rgb))
 opt=torch.optim.Adam([{"params":[verts],"lr":.003},{"params":[logits],"lr":.08}])
 def loss(idx):return (render(verts,logits.sigmoid(),idx)-target[idx]).square().mean()
 with torch.no_grad():initial=float(loss([3]))
 torch.cuda.synchronize();start=time.monotonic();grad={}
 for i in range(100):
  opt.zero_grad();value=loss([0,1,2]);value.backward()
  if i==0:
   grad={"vertices":float(verts.grad.abs().sum()),"colors":float(logits.grad.abs().sum())}
   assert all(x>0 for x in grad.values())
  opt.step()
 torch.cuda.synchronize()
 with torch.no_grad():final=float(loss([3]))
 assert final<initial*.85,(initial,final)
 return {"scope":"actual PyTorch3D CUDA mesh fitting fixture, no gameplay or SuGaR certification","version":__version__,"gpu":torch.cuda.get_device_name(0),"iterations":100,"train_views":3,"heldout_views":1,"gradient_l1":grad,"heldout_mse_initial":initial,"heldout_mse_final":final,"seconds":time.monotonic()-start}
