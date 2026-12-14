"""Independent vector HUD prototype; explicit state inputs, not copied screenshot pixels."""
from dataclasses import dataclass
from PIL import Image,ImageDraw,ImageFont
import numpy as np, math
@dataclass(frozen=True)
class State:
 minute:int=21*60+35;cash:int=0;health:int=100;wanted:int=0;radio:str='FLASH FM';hint:str='brake';yaw:float=0.;driving:bool=True
 def validate(self):
  assert 0<=self.minute<1440 and 0<=self.cash<=99999999 and 0<=self.health<=100 and 0<=self.wanted<=6
  assert self.hint in ('brake','handbrake','storm','none')
  return self

def render_hud(rgb,state):
 state.validate();h,w=rgb.shape[:2];s=3;W,H=504,252
 overlay=Image.new('RGBA',(W*s,H*s));d=ImageDraw.Draw(overlay)
 def xy(p):return tuple(round(x*s) for x in p)
 def box(b,fill,outline=None,width=1):d.rectangle(xy(b),fill,outline,width*s)
 def ellipse(b,fill,outline=None,width=1):d.ellipse(xy(b),fill,outline,width*s)
 def poly(p,fill):d.polygon([xy(q) for q in p],fill)
 def line(p,fill,width=1):d.line([xy(q) for q in p],fill,width*s)
 def text(t,x,y,size,fill,bold=True,anchor='lt',stroke=.65):
  font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if bold else '')+'.ttf',round(size*s))
  d.text(xy((x,y)),t,font=font,fill=fill,anchor=anchor,stroke_width=round(stroke*s),stroke_fill=(16,18,22,255))
 text(f'{state.minute//60:02}:{state.minute%60:02}',445,13,10,(87,208,248,255),anchor='rt')
 text('$'+f'{state.cash:08d}',445,24,10,(41,217,158,255),anchor='rt')
 text(f'♥ {state.health}',445,35,10,(248,128,199,255),anchor='rt')
 for i in range(6):
  x=378+i*12.1;y=52;p=[]
  for j in range(10):a=-math.pi/2+j*math.pi/5;r=5 if j%2==0 else 2.2;p.append((x+r*math.cos(a),y+r*math.sin(a)))
  poly([(x+0.5,y+0.8) for x,y in p],(9,15,20,255));poly(p,(235,190,75,255) if i<state.wanted else (40,91,128,255))
 d.rounded_rectangle(xy((453,15,483,44)),radius=5*s,fill=(60,25,53,242),outline=(243,147,225,255),width=s)
 poly([(461,39),(466,31),(466,24),(469,22),(471,26),(473,20),(476,22),(479,27),(479,34),(474,40)],(30,165,184,255));poly([(467,24),(473,21),(478,25),(474,29),(468,28)],(94,222,230,255))
 if state.driving:text(state.radio,252,13,11,(169,228,246,255),anchor='mt')
 hints={'brake':['Press S or JOY 3','button to brake, or to','reverse if the vehicle','has stopped.'],'handbrake':['Press the RCTRL, SPC,','RMB or JOY 8 button to','apply the vehicle’s','handbrake.'],'storm':['Storm warning: All','bridges to the mainland','are closed.']}
 if state.hint!='none':
  rows=hints[state.hint];box((4,11,117,15+11*len(rows)),(7,8,7,233));line([(4,11),(117,11)],(125,110,93,255))
  for i,t in enumerate(rows):text(t,17,16+10.5*i,8.2,(222,221,214,255),False,stroke=0)
 mp=Image.new('RGBA',(48*s,48*s));md=ImageDraw.Draw(mp)
 md.rectangle((0,0,48*s,48*s),fill=(34,55,50,255));md.polygon([xy(q) for q in [(0,13),(43,0),(48,10),(0,26)]],fill=(223,228,226,255));md.polygon([xy(q) for q in [(0,29),(48,11),(48,24),(0,41)]],fill=(211,220,217,255));md.polygon([xy(q) for q in [(0,41),(48,25),(48,48),(0,48)]],fill=(95,166,135,255));md.line([xy((0,28)),xy((48,11))],fill=(20,28,30,255),width=3*s)
 mp=mp.rotate(math.degrees(state.yaw),resample=Image.Resampling.BICUBIC,fillcolor=(27,52,44,255));mask=Image.new('L',mp.size);ImageDraw.Draw(mask).ellipse((2*s,2*s,46*s,46*s),fill=255);ellipse((18,184,68,234),(15,15,18,255),(235,145,232,255),1);overlay.paste(mp,xy((19,185)),mask);ellipse((39.5,205.5,44.5,210.5),(243,245,237,255),(24,24,24,255),1)
 out=Image.fromarray(rgb).convert('RGBA');out.alpha_composite(overlay.resize((w,h),Image.Resampling.LANCZOS));return np.asarray(out.convert('RGB'))
