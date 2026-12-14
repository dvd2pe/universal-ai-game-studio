"""Build independent untextured Defold scene from measured compact neural mesh.
A camera-path geometry diagnostic, NOT synchronized gameplay or a playable replica."""
import sys,json,math,base64,struct
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image
import trimesh
src=Path(sys.argv[1]);root=Path(sys.argv[2]);root.mkdir(parents=True,exist_ok=True)
def write(path,s):
 p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s)
m=trimesh.load(src/"mesh.glb",force="mesh",process=False)
S=np.diag([1,-1,-1]);v=(np.asarray(m.vertices)@S).astype("<f4")
f=np.asarray(m.faces).astype("<u2").ravel()
# Repair cancellation at non-manifold vertices using the largest incident face normal.
n=(np.asarray(m.vertex_normals)@S).astype(np.float64)
lens=np.linalg.norm(n,axis=1);bad=lens<1e-8
faces=f.reshape(-1,3).astype(int);cross=np.cross(v[faces[:,1]]-v[faces[:,0]],v[faces[:,2]]-v[faces[:,0]])
areas=np.linalg.norm(cross,axis=1);assert (areas>1e-10).all()
for j in np.argsort(areas):
 for k in faces[j]:
  if bad[k]:n[k]=cross[j]
lens=np.linalg.norm(n,axis=1);assert (lens>1e-10).all()
n=(n/lens[:,None]).astype("<f4")
assert np.max(np.abs(np.linalg.norm(n,axis=1)-1))<1e-5
print("NORMALS_REPAIRED",int(bad.sum()))
assert v.shape==(24561,3) and len(f)==120000 and f.max()<len(v)
# Split vertices only at material boundaries. A 48-entry uniform-color palette is not a copied image.
a=np.load(src/"material_families.npz",allow_pickle=False);labels=a["labels"];palette=a["palette"]
assert len(labels)==len(f)//3 and palette.shape==(48,3)
pairs=np.c_[f.astype(int),np.repeat(labels,3)]
unique,inverse=np.unique(pairs,axis=0,return_inverse=True)
assert len(unique)<65536
v=v[unique[:,0]];n=n[unique[:,0]];f=inverse.astype("<u2")
uv=np.c_[(unique[:,1]+.5)/48,np.full(len(unique),.5)].astype("<f4")
print("PALETTE_NATIVE_GEOMETRY",len(v),len(f)//3)
raw=b"";views=[];access=[]
for a,kind,ctype,target in [(v,"VEC3",5126,34962),(n,"VEC3",5126,34962),(uv,"VEC2",5126,34962),(f,"SCALAR",5123,34963)]:
 raw+=b"\0"*((-len(raw))%4);start=len(raw);raw+=a.tobytes()
 views.append(dict(buffer=0,byteOffset=start,byteLength=a.nbytes,target=target))
 acc=dict(bufferView=len(views)-1,componentType=ctype,count=len(a),type=kind)
 if len(access)==0:acc.update(min=v.min(0).tolist(),max=v.max(0).tolist())
 access.append(acc)
write("geo/mesh.gltf",json.dumps({"asset":{"version":"2.0"},"buffers":[{"byteLength":len(raw),"uri":"data:application/octet-stream;base64,"+base64.b64encode(raw).decode()}],"bufferViews":views,"accessors":access,"materials":[{"name":"mat","doubleSided":True}],"meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1,"TEXCOORD_0":2},"indices":3,"material":0}]}],"nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0}))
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
Image.fromarray(np.tile(np.clip(np.round(palette),0,255).astype(np.uint8)[None,:,:],(2,1,1))).save(root/"geo/neutral.png")
write("geo/mesh.model",'mesh: "/geo/mesh.gltf"\nmaterials { name: "mat" material: "/geo/mesh.material" textures { sampler: "tex0" texture: "/geo/neutral.png" } }\n')
write("geo/mesh.go",'components { id: "model" component: "/geo/mesh.model" }\n')
a=np.load(src/"priors.npz",allow_pickle=False);K=a["K"];E=a["E"];ids=a["frame_ids"];h,w=a["depth"].shape[1:]
# Coordinate basis conversion and a centered pinhole approximation. No image alignment.
fov=2*math.atan(h/(2*float(np.median(K[:,1,1]))))
write("main/camera.camera",f"aspect_ratio: {960/490}\nfov: {fov}\nnear_z: 0.02\nfar_z: 30\northographic_projection: 0\n")
write("main/camera.go",'components { id: "camera" component: "/main/camera.camera" }\n')
poses=[]
for idx,e in zip(ids,E):
 R=e[:3,:3];t=e[:3,3];p=S@(-R.T@t);q=Rotation.from_matrix(S@R.T@S).as_quat()
 poses.append("{t=%d,p=vmath.vector3(%s),q=vmath.quat(%s)}"%(idx,",".join(map(str,p)),",".join(map(str,q))))
lua="local poses={"+",".join(poses)+"}\n"+'''local function pose(self,t)
 local a,b=poses[1],poses[#poses]
 for i=1,#poses-1 do if t<=poses[i+1].t then a,b=poses[i],poses[i+1];break end end
 local f=math.max(0,math.min(1,(t-a.t)/(b.t-a.t)))
 go.set_position(vmath.lerp(f,a.p,b.p),"/camera")
 go.set_rotation(vmath.slerp(f,a.q,b.q),"/camera")
end
function init(self)
 msg.post(".","acquire_input_focus")
 self.t=0;self.running=false;pose(self,0)
 print("NEURAL_MESH_READY")
end
function on_input(self,id,a)
 if id==hash("start") and a.pressed then self.t=0;self.running=true;pose(self,0);print("NEURAL_REPLAY_START") end
 if id==hash("next") and a.pressed then self.running=false;self.t=math.min(23,self.t+1);pose(self,self.t);print("NEURAL_POSE "..self.t) end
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
write("main/main.collection",'name: "main"\n'+inst("mesh","geo/mesh.go")+inst("camera","main/camera.go")+inst("controller","main/controller.go"))
write("input/game.input_binding",'key_trigger { input: KEY_F8 action: "start" }\nkey_trigger { input: KEY_F7 action: "next" }\n')
write("game.project","[project]\ntitle = NeuralMaterialQA\nversion = 1.0\n[bootstrap]\nmain_collection = /main/main.collectionc\n[display]\nwidth = 960\nheight = 490\nvsync = 1\n[model]\nmax_count = 64\n[input]\ngame_binding = /input/game.input_bindingc\n")
print("NEURAL_DEFOLD_IMPORT_SOURCE",json.dumps({"vertices":len(v),"triangles":len(f)//3,"poses":len(poses),"fov":fov,"reference_textures":0}))
