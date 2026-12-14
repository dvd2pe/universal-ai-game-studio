-- Independent entity/state simulation, Lua 5.1 compatible. Units are provisional, not measured game parity.
local M={}
local pi=math.pi
local function wrap(a)return (a+pi)%(2*pi)-pi end
local function clamp(v,a,b)return math.max(a,math.min(b,v))end
local function vec(x,y,z)return {x=x or 0,y=y or 0,z=z or 0}end
local function add(a,b)return vec(a.x+b.x,a.y+b.y,a.z+b.z)end
local function rot(a,h)local c,s=math.cos(h),math.sin(h);return vec(c*a.x+s*a.z,a.y,-s*a.x+c*a.z)end
local function dist(a,b)return math.sqrt((a.x-b.x)^2+(a.y-b.y)^2+(a.z-b.z)^2)end
local function heading(x,z)if z==0 then return x<0 and pi/2 or -pi/2 end;local h=math.atan(x/z);return wrap(z>0 and h+pi or h)end
local function finite(x)return type(x)=="number" and x==x and math.abs(x)<math.huge end
M.wrap=wrap;M.rotate=rot;M.vec=vec
function M.new()
 local w={entities={},ids={},tick=0,time=0,events={},acc=0,dt=1/120,minute_of_day=21*60+16,clock_scale=1}
 return w
end
function M.spawn(w,id,kind,p,yaw,opts)
 assert(type(id)=="string" and not w.entities[id]);opts=opts or {}
 assert(({player=true,npc=true,vehicle=true,landscape=true,prop=true,camera=true,ui=true})[kind])
 assert(finite(p.x) and finite(p.y) and finite(p.z) and finite(yaw or 0))
 local e={id=id,kind=kind,p=vec(p.x,p.y,p.z),yaw=wrap(yaw or 0),pitch=0,roll=0,velocity=vec(),state="idle",health=100,speed=0,radius=opts.radius or .3,parts=opts.parts or {},parent=nil,vehicle=nil,occupant=nil,target=nil,route=opts.route or {},waypoint=1,solid=opts.solid or false,half=opts.half,transition=0,animation="idle",ground_y=p.y,vertical_speed=0,grounded=true,jump_latch=false,cash=0,wanted=0,damage=0,collision_count=0}
 w.entities[id]=e;w.ids[#w.ids+1]=id;return e
end
local function qmul(a,b)
 return {x=a.w*b.x+a.x*b.w+a.y*b.z-a.z*b.y,y=a.w*b.y-a.x*b.z+a.y*b.w+a.z*b.x,z=a.w*b.z+a.x*b.y-a.y*b.x+a.z*b.w,w=a.w*b.w-a.x*b.x-a.y*b.y-a.z*b.z}
end
function M.orientation(yaw,pitch,roll)
 local y,x,z=(yaw or 0)/2,(pitch or 0)/2,(roll or 0)/2
 return qmul(qmul({x=0,y=math.sin(y),z=0,w=math.cos(y)},{x=math.sin(x),y=0,z=0,w=math.cos(x)}),{x=0,y=0,z=math.sin(z),w=math.cos(z)})
end
function M.rotate_q(p,q)
 local t=qmul(qmul(q,{x=p.x,y=p.y,z=p.z,w=0}),{x=-q.x,y=-q.y,z=-q.z,w=q.w})
 return vec(t.x,t.y,t.z)
end
function M.transform(e,part)
 local q=M.orientation(e.yaw,e.pitch,e.roll)
 local localq=M.orientation(part.yaw,part.pitch,part.roll)
 return add(e.p,M.rotate_q(part.p,q)),qmul(q,localq)
end
function M.world_part(e,part)
 local p,q=M.transform(e,part)
 return p,wrap(e.yaw+(part.yaw or 0)),q
end
local function emit(w,e,event)w.events[#w.events+1]={tick=w.tick,id=e.id,event=event}end
local function overlap(e,p,o)
 if o.half then
  local q=rot(vec(p.x-o.p.x,p.y-o.p.y,p.z-o.p.z),-o.yaw)
  return math.abs(q.x)<o.half.x+e.radius and math.abs(q.z)<o.half.z+e.radius and math.abs(q.y)<o.half.y+1
 end
 return dist(p,o.p)<e.radius+o.radius
end
local function move(w,e,p,ignore)
 for _,id in ipairs(w.ids)do local o=w.entities[id]
  if o~=e and o.id~=ignore and o.id~=e.occupant and o.solid and overlap(e,p,o)then return false,o end
 end
 e.p=p;return true
end
function M.toggle(w,p,vehicle)
 if not p.grounded or p.health<=0 then return false,"not_available" end
 if p.state=="in_vehicle" then
  local v=w.entities[p.vehicle];if not v or math.abs(v.speed)>.5 then return false,"moving" end
  local target=add(v.p,rot(vec(-1.5,0,0),v.yaw))
  local old=p.p;if not move(w,p,target,v.id)then return false,"blocked_exit" end;p.p=old
  p.target=target;p.state="exiting";p.transition=.35;emit(w,p,"exit_start");return true
 elseif p.state=="idle" or p.state=="walk" or p.state=="run" then
  local v=w.entities[vehicle or ""]
  if not v or v.kind~="vehicle" or v.occupant or v.reserved or dist(p.p,v.p)>3 or math.abs(v.speed)>.5 then return false,"unavailable" end
  v.reserved=p.id;p.vehicle=v.id;p.state="entering";p.transition=.35;emit(w,p,"enter_start");return true
 end
 return false,"busy"
end
local function pedestrian(w,e,cmd,dt)
 if e.state=="entering" or e.state=="exiting" then
  e.transition=e.transition-dt
  if e.transition<=0 then
   local v=w.entities[e.vehicle]
   if e.state=="entering" then v.occupant=e.id;v.reserved=nil;e.parent=v.id;e.p=vec(v.p.x,v.p.y,v.p.z);e.yaw=v.yaw;e.state="in_vehicle";emit(w,e,"enter_complete")
   else e.p=e.target;e.yaw=v.yaw;v.occupant=nil;e.vehicle=nil;e.parent=nil;e.target=nil;e.state="idle";emit(w,e,"exit_complete") end
  end
 elseif e.state=="in_vehicle" then
  local v=w.entities[e.vehicle];e.p=vec(v.p.x,v.p.y,v.p.z);e.yaw=v.yaw
 else
  local dx,dz=cmd.x or 0,cmd.z or 0
  local m=math.sqrt(dx*dx+dz*dz)
  local jump=cmd.jump and not e.jump_latch;e.jump_latch=not not cmd.jump
  if jump and e.grounded then e.vertical_speed=4.8;e.grounded=false;emit(w,e,"jump_start")end
  if cmd.turn then e.yaw=wrap(e.yaw+cmd.turn*dt)end
  if m>1e-8 then
   e.yaw=heading(dx,dz);local s=cmd.run and 4.5 or 2.5
   e.velocity=vec(dx/m*s,0,dz/m*s);e.state=cmd.run and "run" or "walk"
   if not move(w,e,add(e.p,vec(e.velocity.x*dt,0,e.velocity.z*dt)))then e.velocity=vec();e.state="idle" end
  else e.velocity=vec();e.state="idle" end
  if not e.grounded then
   e.vertical_speed=e.vertical_speed-9.81*dt
   local y=e.p.y+e.vertical_speed*dt
   if y<=e.ground_y then e.p.y=e.ground_y;e.vertical_speed=0;e.grounded=true;emit(w,e,"land")
   else e.p.y=y;e.state=e.vertical_speed>0 and "jump" or "fall" end
  end
 end
 e.animation=e.state
end
function M.step(w,commands)
 local dt=w.dt;commands=commands or {};w.tick=w.tick+1;w.time=w.tick*dt;w.minute_of_day=(w.minute_of_day+dt*w.clock_scale)%1440
 -- Vehicles first, passengers follow same tick.
 for _,id in ipairs(w.ids)do local e=w.entities[id]
  if e.kind=="vehicle" then
   local cmd=commands[id] or (e.occupant and commands[e.occupant]) or {}
   if e.reserved then cmd={}end
   e.speed=clamp((e.speed+(cmd.throttle or 0)*5*dt)*math.exp(-dt*.8),-3,8)
   if cmd.brake then local sign=e.speed<0 and -1 or 1;e.speed=sign*math.max(0,math.abs(e.speed)-12*dt)end
   e.yaw=wrap(e.yaw+(cmd.steer or 0)*e.speed*.35*dt)
   local v=rot(vec(0,0,-e.speed),e.yaw);e.velocity=v
   local ok,other=move(w,e,add(e.p,vec(v.x*dt,0,v.z*dt)))
   if not ok then
    local impact=math.abs(e.speed)
    if impact>.25 then e.collision_count=e.collision_count+1;e.damage=clamp(e.damage+impact*1.5,0,100);e.health=100-e.damage;emit(w,e,"collision:"..other.id) end
    e.speed=0;e.velocity=vec()
   end
   e.state=math.abs(e.speed)<.01 and "parked" or e.speed>0 and "forward" or "reverse"
  end
 end
 for _,id in ipairs(w.ids)do local e=w.entities[id]
  if e.kind=="player" or e.kind=="npc" then
   local cmd=commands[id] or {}
   if e.kind=="npc" and not commands[id] and #e.route>0 and (e.state=="idle" or e.state=="walk" or e.state=="run") then
    local target=e.route[e.waypoint];if dist(e.p,target)<.1 then e.waypoint=e.waypoint%#e.route+1;target=e.route[e.waypoint]end
    cmd={x=target.x-e.p.x,z=target.z-e.p.z}
   end
   pedestrian(w,e,cmd,dt)
  end
 end
end
function M.update(w,dt,commands)
 assert(finite(dt) and dt>=0 and dt<=.25,"invalid timestep")
 w.acc=w.acc+dt
 while w.acc+1e-12>=w.dt do w.acc=w.acc-w.dt;M.step(w,commands)end
end
function M.camera(w,id,target,orbit,pitch,distance,height)
 local c,e=w.entities[id],w.entities[target];assert(c.kind=="camera" and e)
 c.yaw=wrap(e.yaw+orbit);c.pitch=clamp(pitch,-1.4,1.4);c.p=add(e.p,rot(vec(0,height,distance),c.yaw));return c
end
function M.reward(w,id,amount)
 local e=w.entities[id];assert(finite(amount));e.cash=math.max(0,e.cash+math.floor(amount));emit(w,e,"cash_changed")
end
function M.set_wanted(w,id,level)
 local e=w.entities[id];assert(finite(level));e.wanted=clamp(math.floor(level),0,6);emit(w,e,"wanted_changed")
end
function M.damage(w,id,amount)
 local e=w.entities[id];assert(finite(amount) and amount>=0);e.health=clamp(e.health-amount,0,100);emit(w,e,"health_changed")
end
function M.hud(w,id)
 local e=w.entities[id];local v=e.vehicle and w.entities[e.vehicle]
 local minute=math.floor(w.minute_of_day)
 return {health=e.health,cash=e.cash,wanted=e.wanted,clock=string.format("%02d:%02d",math.floor(minute/60),minute%60),mode=e.state,speed=v and v.speed or 0,vehicle_damage=v and v.damage or 0,heading=e.yaw,position=vec(e.p.x,e.p.y,e.p.z),tick=w.tick}
end
function M.snapshot(w)
 local s={tick=w.tick,entities={}}
 for _,id in ipairs(w.ids)do local e=w.entities[id];s.entities[id]={kind=e.kind,p=vec(e.p.x,e.p.y,e.p.z),yaw=e.yaw,pitch=e.pitch,roll=e.roll,state=e.state,vehicle=e.vehicle,occupant=e.occupant,animation=e.animation,speed=e.speed}end
 return s
end
return M
