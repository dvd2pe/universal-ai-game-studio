"""Add independent component families to the archived native pilot.
All candidates are compiled native scenes; no reference image is an input to this builder.
"""
import math,json,sys,re,random
from pathlib import Path
from PIL import Image,ImageDraw,ImageFilter
root=Path(sys.argv[1]); main=root/"main"; geo=root/"geo"
p=main/"controller.script"; lua=p.read_text(); coll=(main/"main.collection").read_text()
assert 'local qa_geometry=' in lua and 'id: "hud"' not in coll
def replace(a,b):
 global lua
 assert a in lua,a
 lua=lua.replace(a,b,1)
def box(id,k,x,y,z,sx,sy,sz):
 global coll
 assert f'id: "{id}"' not in coll
 coll+=f'instances {{ id: "{id}" prototype: "/geo/{k}.go" position {{ x: {x} y: {y} z: {z} }} rotation {{ x: 0 y: 0 z: 0 w: 1 }} scale3 {{ x: {sx} y: {sy} z: {sz} }} }}\n'
def material(name,base,texture):
 texture.save(geo/(name+".png"))
 (geo/(name+".model")).write_text((geo/(base+".model")).read_text().replace(f"/geo/{base}.png",f"/geo/{name}.png"))
 (geo/(name+".go")).write_text(f'components {{ id: "model" component: "/geo/{name}.model" }}\n')
def noise(name,col,amp):
 rng=random.Random(name); im=Image.new("RGB",(256,256)); data=[]
 for y in range(256):
  for x in range(256):
   n=rng.gauss(0,amp)+3*math.sin(x/11)+2*math.cos(y/19)
   data.append(tuple(max(0,min(255,round(c+n))) for c in col))
 im.putdata(data);return im
# Independent repeated facade/window parts. Do not copy textures from the reference.
material("cream","far",noise("cream",(226,185,132),4))
material("shopglass","glass",noise("shopglass",(58,57,44),3))
material("stone","trim",noise("stone",(158,115,77),5))
material("asphalt2","road",noise("asphalt2",(148,119,86),12))
material("wallleft2","left",noise("wallleft2",(75,65,48),4))
material("wallright2","right",noise("wallright2",(101,57,37),6))
far=[]
def fbox(id,k,x,y,z,sx,sy,sz):
 box(id,k,x,y,z,sx,sy,sz);far.append((id,x,y,z,sx,sy,sz))
# Shared facade geometry placed in front of actual surface; consistent depth scaling.
fbox("sf_front","cream",0,5.4,-35.89,21.8,10.8,.12)
for row in range(4):
 for col in range(12):
  x=-9.65+1.75*col;y=3.0+row*1.77
  fbox(f"sf_recess_{row}_{col}","stone",x,y,-35.77,1.18,.98,.12)
  fbox(f"sf_glass_{row}_{col}","shopglass",x,y,-35.67,.88,.69,.08)
  fbox(f"sf_mullion_{row}_{col}","stone",x,y,-35.61,.075,.69,.035)
for j in range(5):fbox(f"sf_floor_{j}","stone",0,2.1+j*1.77,-35.60,21.9,.13,.14)
for j in range(10):
 x=-9.6+j*2.12
 fbox(f"sf_shop_{j}","shopglass",x,.95,-35.66,1.68,1.65,.16)
 fbox(f"sf_shop_column_{j}","cream",x-.94,1.04,-35.52,.23,2.03,.22)
fbox("sf_canopy","stone",0,2.03,-35.43,21.8,.19,.56)
# Independent material variants; models remain part of the 3D world.
pat=r'instances \{ id: "(ground|left_wall|right_wall)" prototype: "([^"]+)" position \{ x: ([^ ]+) y: ([^ ]+) z: ([^ ]+) \} rotation \{ x: [^ ]+ y: [^ ]+ z: [^ ]+ w: [^ ]+ \} scale3 \{ x: ([^ ]+) y: ([^ ]+) z: ([^ ]+) \} \}'
world=[]
for m in list(re.finditer(pat,coll)):
 id,_,*v=m.groups();k={"ground":"asphalt2","left_wall":"wallleft2","right_wall":"wallright2"}[id]
 box("sf_"+id,k,*map(float,v));world.append(id)
assert len(world)==3
# Geometry at car-relative transforms: glass/trim/lamps are additional actual parts.
car=[]
def cbox(id,k,x,y,z,sx,sy,sz):
 box(id,k,x,y,z,sx,sy,sz);car.append((id,x,y,z,sx,sy,sz))
cbox("sf_trunk","car",0,.87,1.41,1.85,.075,1.22)
cbox("sf_rear_strip","dark",0,.57,2.125,1.85,.22,.07)
cbox("sf_bumper","chrome",0,.38,2.18,1.96,.14,.08)
for side in [-1,1]:
 tag="l" if side<0 else "r"
 cbox("sf_tail_"+tag,"rear",side*.68,.66,2.18,.48,.19,.08)
 cbox("sf_tail_trim_"+tag,"chrome",side*.68,.54,2.20,.52,.035,.035)
 cbox("sf_side_"+tag,"chrome",side*.99,.69,-.02,.04,.055,3.55)
 for j,z in enumerate((-1.22,1.30)):
  cbox(f"sf_hub_{tag}{j}","chrome",side*1.10,.35,z,.05,.30,.30)
# Dynamic HUD nodes, independent vector artwork and standard typeface.
(main/"hud.gui").write_text('script: "/main/hud.gui_script"\nmaterial: "/builtins/materials/gui.material"\nfonts { name: "default" font: "/builtins/fonts/default.font" }\nmax_nodes: 256\n')
(main/"hud.go").write_text('components { id: "hud" component: "/main/hud.gui" }\n')
coll+='instances { id: "hud" prototype: "/main/hud.go" position { x: 0 y: 0 z: 0 } rotation { x: 0 y: 0 z: 0 w: 1 } scale3 { x: 1 y: 1 z: 1 } }\n'
(main/"main.collection").write_text(coll)
(main/"hud.gui_script").write_text('''local function box(s,x,y,w,h,r,g,b,a)
 local n=gui.new_box_node(vmath.vector3(x,y,0),vmath.vector3(w,h,0))
 gui.set_color(n,vmath.vector4(r,g,b,a or 1));s.nodes[#s.nodes+1]=n;return n
end
local function text(s,t,x,y,z,r,g,b)
 local n=gui.new_text_node(vmath.vector3(x,y,0),t)
 gui.set_font(n,"default");gui.set_scale(n,vmath.vector3(z,z,1));gui.set_color(n,vmath.vector4(r,g,b,1));s.nodes[#s.nodes+1]=n;return n
end
local function circle(s,x,y,d,r,g,b)
 local n=gui.new_pie_node(vmath.vector3(x,y,0),vmath.vector3(d,d,0))
 gui.set_color(n,vmath.vector4(r,g,b,1));s.nodes[#s.nodes+1]=n;return n
end
function init(self)
 self.nodes={}
 self.time=text(self,"21:16",809,456,1.05,.35,.8,1)
 self.money=text(self,"$00000000",785,434,.9,.03,.87,.61)
 self.health=text(self,"♥ 100",813,412,1.05,1,.48,.77)
 for j=0,5 do text(self,"*",720+22*j,390,1.5,.16,.43,.63) end
 box(self,893,434,60,58,.93,.40,.79,1);box(self,893,434,54,52,.16,.1,.19,1)
 box(self,889,430,23,26,.14,.65,.72,1);box(self,900,442,16,13,.35,.86,.90,1)
 circle(self,82,82,97,.9,.45,.82);circle(self,82,82,89,.1,.12,.1);circle(self,82,82,83,.77,.81,.76)
 local r=box(self,82,86,74,14,.10,.14,.12,1);gui.set_rotation(r,vmath.vector3(0,0,15))
 local s=box(self,80,61,64,12,.13,.20,.16,1);gui.set_rotation(s,vmath.vector3(0,0,15))
 self.arrow=box(self,82,83,7,10,1,1,1,1)
 self.radio=text(self,"FLASH FM",480,456,.92,.44,.77,.88)
 self.car=text(self,"Admiral",839,74,1.12,.33,.76,.93)
 self.hint=box(self,134,429,204,62,.015,.02,.02,.82)
 self.lines={text(self,"Press RET or F to enter",134,449,.65,.85,.85,.85),text(self,"or exit a vehicle.",134,428,.65,.85,.85,.85)}
 for _,n in ipairs(self.nodes)do gui.set_enabled(n,false)end
end
function on_message(self,id,m)
 if id==hash("struct_hud") then
  for _,n in ipairs(self.nodes)do gui.set_enabled(n,m.visible)end
  if m.visible then
   gui.set_enabled(self.car,m.driving);gui.set_enabled(self.radio,m.driving)
   gui.set_enabled(self.hint,m.hint);for _,n in ipairs(self.lines)do gui.set_enabled(n,m.hint)end
   gui.set_text(self.time,m.clock);gui.set_rotation(self.arrow,vmath.vector3(0,0,-math.deg(m.yaw)))
  end
 end
end
''')
def rows(items):return ",".join('{id="/%s",x=%s,y=%s,z=%s,sx=%s,sy=%s,sz=%s}'%r for r in items)
prefix='local sf_far={'+rows(far)+'}\nlocal sf_car={'+rows(car)+'}\n'
prefix+='''local function bit(mask,b)return math.floor((mask or 0)/b)%2==1 end
local function show(id,on) msg.post(id.."#model",on and "enable" or "disable")end
local function structural(self)
 local mask=self.struct_mask or 0
 for _,g in ipairs(sf_far)do
  go.set_position(vmath.vector3(g.x*(self.qa_width or 1),g.y,g.z*(self.qa_depth or 1)),g.id)
  go.set_scale(vmath.vector3(g.sx*(self.qa_width or 1),g.sy,g.sz*(self.qa_depth or 1)),g.id)
  show(g.id,bit(mask,1))
 end
 for _,id in ipairs({"ground","left_wall","right_wall"})do
  go.set_position(go.get_position("/"..id),"/sf_"..id)
  go.set_scale(go.get_scale("/"..id),"/sf_"..id)
  show("/"..id,not bit(mask,8));show("/sf_"..id,bit(mask,8))
 end
 for _,g in ipairs(sf_car)do show(g.id,bit(mask,16))end
end
'''
lua=prefix+lua
replace('elseif g.group=="far" then z=z*self.qa_depth;x=x*self.qa_width;sx=sx*self.qa_width','elseif g.group=="far" then z=z*self.qa_depth;x=x*self.qa_width;sx=sx*self.qa_width;if bit(self.struct_mask,1) then sz=sz*self.qa_depth end')
replace(' print("QA_APPLIED "..self.qa_code)',' self.struct_code=self.qa_code;structural(self)\n print("QA_APPLIED "..self.qa_code)')
replace(' local base=self.driving and self.car or self.person',' for _,g in ipairs(sf_car)do\n  local sc=self.qa_car or 1;go.set_position(self.car+vmath.rotate(q,vmath.vector3(g.x*sc,g.y*sc,g.z*sc)),g.id);go.set_rotation(q,g.id);go.set_scale(vmath.vector3(g.sx*sc,g.sy*sc,g.sz*sc),g.id)\n end\n local base=self.driving and self.car or self.person')
replace(' go.set_position(base+vmath.rotate(heading,vmath.vector3(self.qa_shift or 0.42,self.qa_height or 1.95,self.qa_dist or 7.9)),"/camera")\n go.set_rotation(heading*vmath.quat_rotation_x(self.qa_pitch or -0.025),"/camera")',''' local height,dist,shift,pitch=self.qa_height or 1.95,self.qa_dist or 7.9,self.qa_shift or .42,self.qa_pitch or -.025
 if bit(self.struct_mask,2) then
  -- Follow rotation continuously but constrain the camera to the navigable alley.
  local yaw=self.driving and math.max(-.12,math.min(.12,self.yaw*.4)) or 0
  heading=vmath.quat_rotation_y(yaw)
  if not self.driving then dist=4.4;height=1.65;shift=.22;pitch=-.035
  elseif self.phase==4 then dist=5.1;height=2.1;pitch=-.12 end
 end
 local cp=base+vmath.rotate(heading,vmath.vector3(shift,height,dist))
 if bit(self.struct_mask,2) then cp.x=math.max(-2.0,math.min(2.0,cp.x)) end
 go.set_position(cp,"/camera");go.set_rotation(heading*vmath.quat_rotation_x(pitch),"/camera")
 local minutes=math.floor(21*60+16+(self.world_time or 0))
 msg.post("/hud#hud","struct_hud",{visible=bit(self.struct_mask,4),driving=self.driving,hint=(self.phase==1 or self.phase==5 or self.phase==6),yaw=self.yaw,clock=string.format("%02d:%02d",math.floor(minutes/60)%24,minutes%60)})
''')
replace(' self.qa_active=true;self.keys={};self.speed=0;self.yaw=-.20',' self.phase=n;self.qa_active=true;self.keys={};self.speed=0;self.yaw=-.20')
replace(' position(self)\n print("QA_PHASE "..n)',' if bit(self.struct_mask,2) and n>=5 then self.car=vmath.vector3(.8,0,-3.4);self.person=vmath.vector3(n==5 and -1.3 or -.9,0,-4.7) end\n position(self)\n print("QA_PHASE "..n)')
replace(' position(self)\n print("ALLEY_NATIVE_READY")',' self.struct_mask=0;self.struct_code="43445303";self.world_time=0;structural(self);position(self)\n print("ALLEY_NATIVE_READY")')
replace(' if a.pressed then\n  for i=0,9',''' if a.pressed then
  if id==hash("struct_mask") then
   local n=tonumber(self.qa_code);if not n or n<0 or n>31 then print("STRUCT_BAD");return end
   self.struct_mask=n;self.qa_code=self.struct_code or "43445303";qa_apply(self);print("STRUCT_MASK "..n);return
  end
  for i=0,9''')
replace(' if self.qa_active then return end\n self.acc=',' if self.qa_active then return end\n self.world_time=(self.world_time or 0)+dt/60\n self.acc=')
p.write_text(lua)
bind=root/"input/game.input_binding"
with bind.open("a") as f:f.write('key_trigger { input: KEY_F7 action: "struct_mask" }\n')
# model count includes inactive alternatives as well.
q=root/"game.project";s=q.read_text().replace("max_count = 512","max_count = 1024");q.write_text(s)
print("STRUCTURAL_FAMILIES_READY",json.dumps({"far":len(far),"camera":1,"hud":1,"world":len(world),"car":len(car),"source_reference_pixels":0}))
