"""Import fixed reconstructed environment and independently modeled vehicle into Defold.
No fitting, no gameplay optimization. Replay of estimated rigid tracks."""
import base64,json,sys,math,struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
from scipy.spatial.distance import cdist
import trimesh
src=Path(sys.argv[1]);root=Path(sys.argv[2]);root.mkdir(parents=True,exist_ok=True)
S=np.diag([1.,-1.,-1.])
def write(p,s):
 p=root/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s)
def mesh(name,verts,faces,labels,palette):
 verts=np.asarray(verts)@S;faces=np.asarray(faces,dtype=np.int64);labels=np.asarray(labels,dtype=np.int64)
 assert faces.shape[1]==3 and len(faces)==len(labels) and labels.min()>=0 and labels.max()<len(palette)
 # Split by material. Compute repaired normals on each original vertex.
 a,b,c=verts[faces[:,0]],verts[faces[:,1]],verts[faces[:,2]]
 cross=np.cross(b-a,c-a);areas=np.linalg.norm(cross,axis=1);assert (areas>1e-12).all()
 normal=np.zeros_like(verts)
 for j in range(3):np.add.at(normal,faces[:,j],cross)
 bad=np.linalg.norm(normal,axis=1)<1e-9
 for j in np.argsort(areas):
  for k in faces[j]:
   if bad[k]:normal[k]=cross[j]
 normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-12)
 unique,inv=np.unique(np.c_[faces.ravel(),np.repeat(labels,3)],axis=0,return_inverse=True)
 assert len(unique)<65536
 v=verts[unique[:,0]].astype("<f4");n=normal[unique[:,0]].astype("<f4");f=inv.astype("<u2")
 assert np.isfinite(n).all() and (np.linalg.norm(n,axis=1)>.99).all()
 u=np.c_[(unique[:,1]+.5)/len(palette),np.full(len(unique),.5)].astype("<f4")
 raw=b"";views=[];access=[]
 for x,kind,ctype,target in [(v,"VEC3",5126,34962),(n,"VEC3",5126,34962),(u,"VEC2",5126,34962),(f,"SCALAR",5123,34963)]:
  raw+=b"\0"*((-len(raw))%4);off=len(raw);raw+=x.tobytes();views.append(dict(buffer=0,byteOffset=off,byteLength=x.nbytes,target=target));acc=dict(bufferView=len(views)-1,componentType=ctype,count=len(x),type=kind)
  if not access:acc.update(min=v.min(0).tolist(),max=v.max(0).tolist())
  access.append(acc)
 write("geo/"+name+".gltf",json.dumps({"asset":{"version":"2.0"},"buffers":[{"byteLength":len(raw),"uri":"data:application/octet-stream;base64,"+base64.b64encode(raw).decode()}],"bufferViews":views,"accessors":access,"materials":[{"name":"mat","doubleSided":True}],"meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1,"TEXCOORD_0":2},"indices":3,"material":0}]}],"nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0}))
 Image.fromarray(np.tile(np.clip(np.round(palette),0,255).astype(np.uint8)[None,:,:],(2,1,1))).save(root/("geo/"+name+".png"))
 write("geo/"+name+".model",f'mesh: "/geo/{name}.gltf"\nmaterials {{ name: "mat" material: "/geo/mesh.material" textures {{ sampler: "tex0" texture: "/geo/{name}.png" }} }}\n')
 write("geo/"+name+".go",f'components {{ id: "model" component: "/geo/{name}.model" }}\n')
 return {"vertices":len(v),"triangles":len(f)//3}
p=np.load(src/"scene-input.npz",allow_pickle=False)
m=trimesh.load(src/"mesh.glb",force="mesh",process=False)
X=np.c_[m.vertices[m.faces].mean(1)/[1.,.75,2.],np.abs(m.face_normals)*1.5];labels=cdist(X,p["centers"]).argmin(1)
labels[p["correction_ids"]]=p["correction_labels"]
import hashlib
assert hashlib.sha256(labels.astype("uint8").tobytes()).hexdigest()==str(p["labels_sha256"])
env=mesh("environment",m.vertices,m.faces,labels,p["palette"])
v=trimesh.load(src/"vehicle.glb",force="mesh",process=False)
colors=np.asarray(v.visual.vertex_colors)[:,:3]
face_color=colors[v.faces[:,0]];assert np.array_equal(colors[v.faces],np.repeat(face_color[:,None],3,axis=1))
palette,ids=np.unique(face_color,axis=0,return_inverse=True)
car=mesh("vehicle",v.vertices,v.faces,ids,palette)
write("geo/mesh.vp",'''#version 140
in vec4 position;
in vec3 normal;
in vec2 texcoord0;
uniform vs_uniforms { mat4 mtx_worldview; mat4 mtx_proj; mat4 mtx_normal; };
out vec3 var_normal;
out vec2 var_texcoord0;
void main(){gl_Position=mtx_proj*mtx_worldview*position;var_normal=normalize((mtx_normal*vec4(normal,0.0)).xyz);var_texcoord0=texcoord0;}
''')
write("geo/mesh.fp",'''#version 140
in vec3 var_normal;
in vec2 var_texcoord0;
uniform sampler2D tex0;
out vec4 color;
void main(){vec3 n=normalize(var_normal);float l=.35+.65*abs(dot(n,normalize(vec3(-.4,.8,.5))));color=vec4(texture(tex0,var_texcoord0).rgb*l,1.);}
''')
write("geo/mesh.material",'''name: "mesh"
tags: "model"
vertex_program: "/geo/mesh.vp"
fragment_program: "/geo/mesh.fp"
vertex_space: VERTEX_SPACE_LOCAL
vertex_constants { name: "mtx_worldview" type: CONSTANT_TYPE_WORLDVIEW }
vertex_constants { name: "mtx_proj" type: CONSTANT_TYPE_PROJECTION }
vertex_constants { name: "mtx_normal" type: CONSTANT_TYPE_NORMAL }
samplers { name: "tex0" wrap_u: WRAP_MODE_CLAMP_TO_EDGE wrap_v: WRAP_MODE_CLAMP_TO_EDGE filter_min: FILTER_MODE_MIN_NEAREST filter_mag: FILTER_MODE_MAG_NEAREST }
''')
a=np.load(src/"priors.npz",allow_pickle=False);K=a["K"];E=a["E"];ids=a["frame_ids"];h,w=a["depth"].shape[1:]
from scipy.spatial.transform import Slerp
T=np.arange(24);R=Slerp(ids,Rotation.from_matrix(E[:,:,:3]))(T).as_matrix();t=np.stack([np.interp(T,ids,E[:,i,3]) for i in range(3)],axis=1)
cp=(-np.einsum("tji,tj->ti",R,t))@S;cq=Rotation.from_matrix(S@R.transpose(0,2,1)@S).as_quat()
vp=p["poses"][:,:3]@S;vq=Rotation.from_matrix(S@Rotation.from_euler("y",p["poses"][:,3]).as_matrix()@S).as_quat()
def vec(x):return "vmath.vector3("+",".join(map(str,x))+")"
def quat(x):return "vmath.quat("+",".join(map(str,x))+")"
poses=["{p="+vec(cp[i])+",q="+quat(cq[i])+",v="+vec(vp[i])+",r="+quat(vq[i])+"}" for i in range(24)]
write("main/camera.camera",f"aspect_ratio: {960/490}\nfov: {2*math.atan(h/(2*float(np.median(K[:,1,1]))))}\nnear_z: 0.02\nfar_z: 30\northographic_projection: 0\n")
write("main/camera.go",'components { id: "camera" component: "/main/camera.camera" }\n')
lua="local poses={"+",".join(poses)+"}\n"+'''
local function pose(self,t)
 local i=math.min(23,math.floor(t)+1);local a,b=poses[i],poses[i+1];local f=t-(i-1)
 go.set_position(vmath.lerp(f,a.p,b.p),"/camera")
 go.set_rotation(vmath.slerp(f,a.q,b.q),"/camera")
 go.set_position(vmath.lerp(f,a.v,b.v),"/vehicle")
 go.set_rotation(vmath.slerp(f,a.r,b.r),"/vehicle")
 local k=math.floor(t)
 if self.last~=k then
  self.last=k
  local p=go.get_position("/vehicle")
  local q=go.get_rotation("/vehicle")
  print(string.format("SCENE4D_STATE %d %.8f %.8f %.8f %.8f %.8f %.8f %.8f",k,p.x,p.y,p.z,q.x,q.y,q.z,q.w))
 end
end
function init(self)
 msg.post(".","acquire_input_focus");self.t=0;self.running=false;self.last=-1;pose(self,0)
 print("NEURAL_MESH_READY")
end
function on_input(self,id,a)
 if id==hash("start") and a.pressed then self.t=0;self.running=true;self.last=-1;pose(self,0);print("NEURAL_REPLAY_START") end
 if id==hash("next") and a.pressed then self.running=false;self.t=math.min(23,self.t+1);pose(self,self.t) end
end
function update(self,dt)
 if self.running then
  self.t=math.min(23,self.t+dt);pose(self,self.t)
  if self.t>=23 then self.running=false;print("NEURAL_REPLAY_END")end
 end
end
'''
write("main/controller.script",lua)
write("main/controller.go",'components { id: "controller" component: "/main/controller.script" }\n')
def inst(n,path):return f'instances {{ id: "{n}" prototype: "/{path}" position {{ x: 0 y: 0 z: 0 }} rotation {{ x: 0 y: 0 z: 0 w: 1 }} scale3 {{ x: 1 y: 1 z: 1 }} }}\n'
write("main/main.collection",'name: "main"\n'+inst("environment","geo/environment.go")+inst("vehicle","geo/vehicle.go")+inst("camera","main/camera.go")+inst("controller","main/controller.go"))
write("input/game.input_binding",'key_trigger { input: KEY_F8 action: "start" }\nkey_trigger { input: KEY_F7 action: "next" }\n')
write("game.project","[project]\ntitle = NeuralScene4DQA\nversion = 1.0\n[bootstrap]\nmain_collection = /main/main.collectionc\n[display]\nwidth = 960\nheight = 490\nvsync = 1\n[model]\nmax_count = 64\n[input]\ngame_binding = /input/game.input_bindingc\n")
print("SCENE4D_BUILD "+json.dumps({"environment":env,"vehicle":car,"keyframes":24,"scope":"estimated rigid tracks, no synchronized state"}))
