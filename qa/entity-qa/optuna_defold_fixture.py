"""Optuna-to-Defold live integration fixture. No private artifact or gameplay search."""
import io,json,sys,tempfile,time,subprocess,threading,http.server,functools,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
def build(root):
 import trimesh
 p=Path(root);p.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory() as td:
  s=Path(td);trimesh.creation.box(extents=[.6,.8,.5]).export(s/"mesh.glb")
  K=np.array([[[350.,0,240],[0,350.,120],[0,0,1.]]]*2)
  E=np.array([np.c_[np.eye(3),[0.,0.,3.]]]*2)
  np.savez(s/"priors.npz",K=K,E=E,frame_ids=[0,23],depth=np.ones((2,240,480),np.float32))
  code=Path(__file__).with_name("build_neural_mesh_defold.py").read_text()
  assert "v.shape==(24561,3)" in code
  code=code.replace("v.shape==(24561,3) and len(f)==120000","v.shape==(8,3) and len(f)==36")
  old=sys.argv;sys.argv=["build",str(s),str(p)]
  try:exec(compile(code,"known_native_geometry_builder","exec"),{"__name__":"__main__"})
  finally:sys.argv=old
 script=p/"main/controller.script";lua=script.read_text()
 anchor='function on_input(self,id,a)'
 assert anchor in lua
 lua=lua.replace(anchor,anchor+'''
 if a.pressed then
  for i=0,11 do
   if id==hash("variant"..i) then
    local x=math.floor(i/4);local s=i%4
    go.set_position(vmath.vector3((x-1)*.38,0,0),"/mesh")
    go.set_scale(vmath.vector3(.7+s*.2,1,.8+s*.1),"/mesh")
    print("OPTUNA_FIXTURE_VARIANT "..i)
    return
   end
  end
 end
 ''')
 script.write_text(lua)
 (p/"input/game.input_binding").write_text("".join('key_trigger { input: KEY_F%d action: "variant%d" }\n'%(i+1,i) for i in range(12)))
 g=p/"game.project";g.write_text(g.read_text().replace("width = 960","width = 480").replace("height = 490","height = 240").replace("NeuralGeometryQA","OptunaFixture"))
def test(bundle):
 import optuna
 from skimage.metrics import structural_similarity
 from playwright.sync_api import sync_playwright
 optuna.logging.set_verbosity(optuna.logging.WARNING)
 site=next(Path(bundle).rglob("index.html")).parent
 class Quiet(http.server.SimpleHTTPRequestHandler):
  def log_message(self,*a):pass
 server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(site)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
   page=browser.new_page(viewport={"width":480,"height":282},device_scale_factor=1)
   logs=[];errors=[];page.on("console",lambda m:logs.append(m.text));page.on("pageerror",lambda e:errors.append(str(e)))
   page.goto(f"http://127.0.0.1:{server.server_port}/index.html",wait_until="load")
   for _ in range(120):
    if any("NEURAL_MESH_READY" in x for x in logs):break
    page.wait_for_timeout(250)
   assert any("NEURAL_MESH_READY" in x for x in logs),"Defold native ready absent"
   canvas=page.locator("canvas");assert canvas.count()==1
   canvas.click(position={"x":240,"y":120})
   def render(i):
    n=len(logs);key=f"F{i+1}";page.keyboard.down(key);page.wait_for_timeout(130);page.keyboard.up(key)
    for _ in range(60):
     if any(x.strip().endswith("OPTUNA_FIXTURE_VARIANT "+str(i)) for x in logs[n:]):break
     page.wait_for_timeout(35)
    else:raise RuntimeError("native acknowledgment missing for "+str(i))
    page.wait_for_timeout(180);a=np.asarray(Image.open(io.BytesIO(canvas.screenshot())).convert("RGB"))
    assert a.shape==(240,480,3)
    return a
   target=render(10);baseline=render(0)
   assert np.max(np.abs(target.astype(float)-baseline))>20
   seen=set();rows=[]
   study=optuna.create_study(direction="maximize",sampler=optuna.samplers.GridSampler({"position":[0,1,2],"scale":[0,1,2,3]},seed=42))
   def objective(t):
    x=t.suggest_int("position",0,2);s=t.suggest_int("scale",0,3);i=4*x+s;assert i not in seen;seen.add(i)
    img=render(i);score=float(structural_similarity(target,img,channel_axis=2,data_range=255))
    rows.append({"variant":i,"score":score,"native_pixel_sha256":hashlib.sha256(img.tobytes()).hexdigest()})
    return score
   study.optimize(objective,n_trials=12)
   assert len(seen)==12 and study.best_params=={"position":2,"scale":2} and study.best_value>.9999
   assert not errors and not any("ERROR:SCRIPT" in x for x in logs),errors
   result={"scope":"actual Defold WASM and Optuna native objective on a new owned cube fixture; no GTA search or promotion","rendered_trials":len(rows),"unique_candidates":len(seen),"expected_variant":10,"best_params":study.best_params,"best_ssim":study.best_value,"baseline_ssim":float(structural_similarity(target,baseline,channel_axis=2,data_range=255)),"native_acknowledgements":14,"rows":rows}
   browser.close();print("OPTUNA_DEFOLD_FIXTURE_RECEIPT "+json.dumps(result),flush=True)
 finally:server.shutdown();server.server_close()
if __name__=="__main__":
 {"build":build,"test":test}[sys.argv[1]](sys.argv[2])
