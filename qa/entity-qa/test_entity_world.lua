local E=require("entity_world")
local n=0
local function ok(x,msg)assert(x,msg);n=n+1 end
local function near(a,b)return math.abs(a-b)<1e-8 end
local function make()
 local w=E.new();local p=E.spawn(w,"p","player",E.vec(-1.5,0,0),0)
 local v=E.spawn(w,"v","vehicle",E.vec(0,0,0),0,{solid=true,radius=1})
 local npc=E.spawn(w,"n","npc",E.vec(8,0,0),0,{route={E.vec(8,0,-3),E.vec(8,0,0)}})
 E.spawn(w,"cam","camera",E.vec(),0);E.spawn(w,"ui","ui",E.vec(),0)
 E.spawn(w,"wall","landscape",E.vec(6,0,-3),0,{solid=true,half=E.vec(.5,2,1)})
 return w,p,v,npc
end
local w,p,v,npc=make()
for i=0,359 do local a=i*math.pi/180;p.yaw=a;local x,h=E.world_part(p,{p=E.vec(0,0,-1),yaw=0});ok(near(x.x-p.p.x,-math.sin(a)) and near(x.z-p.p.z,-math.cos(a)) and near(E.wrap(h-a),0),"rotation "..i)end
p.yaw=0;ok(E.toggle(w,p,"v"));for i=1,43 do E.step(w)end
ok(p.state=="in_vehicle" and v.occupant=="p" and p.parent=="v","enter")
for i=1,120 do E.step(w,{p={throttle=1,steer=1}})end
ok(v.speed>0 and math.abs(v.yaw)>.1 and near(p.yaw,v.yaw) and near(p.p.x,v.p.x),"car and occupant transform")
ok(not E.toggle(w,p),"moving exit rejected")
for i=1,500 do E.step(w)end
ok(E.toggle(w,p));for i=1,43 do E.step(w)end
ok(p.state=="idle" and not v.occupant and not p.vehicle,"exit")
local p2=E.spawn(w,"p2","player",E.vec(50,0,0),0);ok(not E.toggle(w,p2,"v"),"distance")
for i=0,35 do local a=i*math.pi/18;E.step(w,{p2={x=-math.sin(a),z=-math.cos(a)}});ok(near(E.wrap(p2.yaw-a),0),"walk heading")end
local start=p2.p.x;E.step(w,{p2={x=1,z=0,run=true}});ok(p2.p.x>start and p2.animation=="run")
ok(npc.p.z~=0,"NPC route movement")
local c=E.camera(w,"cam","p2",math.pi/2,.2,6,2);ok(near(E.wrap(c.yaw-p2.yaw-math.pi/2),0) and near(c.p.y-p2.p.y,2))
local h=E.hud(w,"p2");ok(h.mode=="run" and h.health==100 and near(h.heading,p2.yaw))
local blocked=E.spawn(w,"blocked","player",E.vec(5,0,-3),0);for i=1,60 do E.step(w,{blocked={x=1,z=0}})end;ok(blocked.p.x<5.21,"collision")
local a,ap=make();local b,bp=make();for i=1,60 do E.update(a,1/60,{p={x=0,z=-1}})end;for i=1,30 do E.update(b,1/30,{p={x=0,z=-1}})end
ok(a.tick==b.tick and near(ap.p.z,bp.p.z),"fixed-step determinism")
ok(E.snapshot(w).entities.n.kind=="npc")
for i=0,23 do
 local a=i*math.pi/12
 local e={p=E.vec(3,-2,7),yaw=a,pitch=a/2,roll=-a/3}
 local p,q=E.transform(e,{p=E.vec(1,2,3),yaw=.2,pitch=.3,roll=.4})
 ok(near((p.x-3)^2+(p.y+2)^2+(p.z-7)^2,14),"3D rigid transform")
 ok(near(q.x^2+q.y^2+q.z^2+q.w^2,1),"unit quaternion")
end
local p3,q3=E.transform({p=E.vec(),yaw=0,pitch=math.pi/2,roll=0},{p=E.vec(0,0,-1)})
ok(near(p3.y,1) and near(p3.z,0),"pitch")
local wj=E.new();local jp=E.spawn(wj,"p","player",E.vec(),0)
local maxy=0
for i=1,180 do E.step(wj,{p={jump=i<=10,x=.5,z=-1}});maxy=math.max(maxy,jp.p.y)end
ok(maxy>1 and jp.grounded and near(jp.p.y,0),"jump gravity and landing")
local starts,lands=0,0
for _,e in ipairs(wj.events)do if e.event=="jump_start" then starts=starts+1 elseif e.event=="land" then lands=lands+1 end end
ok(starts==1 and lands==1,"jump event sequence")
E.reward(wj,"p",125);E.set_wanted(wj,"p",4);E.damage(wj,"p",30)
local hud=E.hud(wj,"p");ok(hud.cash==125 and hud.wanted==4 and hud.health==70,"live HUD values")
E.set_wanted(wj,"p",99);E.reward(wj,"p",-200);E.damage(wj,"p",99);hud=E.hud(wj,"p")
ok(hud.wanted==6 and hud.cash==0 and hud.health==0,"HUD clamped")
local wb=E.new();local car=E.spawn(wb,"car","vehicle",E.vec(),0,{radius=.7,solid=true})
for i=1,180 do E.step(wb,{car={throttle=1}})end
local v0=car.speed;ok(v0>3,"acceleration")
for i=1,60 do E.step(wb,{car={brake=true}})end
ok(near(car.speed,0),"brake")
for i=1,60 do E.step(wb,{car={throttle=-1}})end
ok(car.speed<0,"reverse")
local wc=E.new();local c=E.spawn(wc,"car","vehicle",E.vec(),0,{solid=true,radius=.6})
E.spawn(wc,"barrier","landscape",E.vec(0,0,-4),0,{solid=true,half=E.vec(2,2,.2)})
for i=1,240 do E.step(wc,{car={throttle=1}})end
ok(c.p.z>=-3.200001 and c.damage>0 and c.collision_count>0,"impact stop and damage")
local impact=false;for _,e in ipairs(wc.events)do if e.event=="collision:barrier" then impact=true end end
ok(impact,"collision event")
local clock=wj.minute_of_day;wj.clock_scale=60;for i=1,120 do E.step(wj)end
ok(near(wj.minute_of_day-clock,60),"world clock")
print("ENTITY_LOGIC_PASS "..n.." assertions")
