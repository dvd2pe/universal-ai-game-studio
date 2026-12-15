// Public embed normal UI only; bounded low-resolution runtime diagnostic.
// No asset export, no offline copy, no access-control bypass.
const {chromium}=require('playwright');
const {PNG}=require('pngjs');
const fs=require('node:fs'),crypto=require('node:crypto');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const timeout=(p,ms)=>Promise.race([p,new Promise((_,r)=>{const t=setTimeout(()=>r(new Error('deadline '+ms)),ms);t.unref()})]);
function classify(buf){
 const img=PNG.sync.read(buf),w=320,h=188;
 let nonblack=0,pink=0,green=0,gy=0,bar=0;
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
  const p=(Math.floor(y*img.height/h)*img.width+Math.floor(x*img.width/w))*4;
  const R=img.data[p],G=img.data[p+1],B=img.data[p+2];
  if(Math.max(R,G,B)>30)nonblack++;
  if(R>150&&B>130&&R>G+25&&B>G+15){pink++;if(y>h*.63&&y<h*.68)bar++}
  if(x>112&&x<208&&y>56&&y<94&&G>R+35&&G>B+20&&G>75){green++;gy+=y}
 }
 nonblack/=w*h;pink/=w*h;gy=green?gy/green/h:null;
 return {state:nonblack>.4&&pink>.012&&green>70?(gy>.39?'main-menu':'new-game-menu'):nonblack<.05&&bar>15?'loading':'unknown',nonblack,pink,green,gy,bar};
}
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:640,height:400},deviceScaleFactor:1});
 const r={scope:'public launch and ordinary controls only',viewport:[640,400],actions:[],samples:[],errors:[],resources:{},gameplay_verified:false};
 fs.mkdirSync('diagnostic',{recursive:true});let started=false,menuCount=0,loadingSeen=false,skipCount=0,probeCount=0;
 const t0=Date.now();
 page.on('pageerror',e=>r.errors.push(String(e).slice(0,200)));
 page.on('response',p=>{try{const ext=new URL(p.url()).pathname.split('.').pop().toLowerCase();if(['wasm','ifp','dff','txd','img','dir','data','bin','scm','col','gxt','ogg','wav','mp3','zip'].includes(ext)){const k=ext+':'+p.status();r.resources[k]=(r.resources[k]||0)+1;}}catch{}});
 try{
 const nav=await page.goto('https://www.miniplay.com/embed/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});r.http=nav?.status();
 if([401,403,429,451].includes(r.http)){r.blocked=true;return}
 const cdp=await page.context().newCDPSession(page);
 for(let i=0;i<48&&Date.now()-t0<390000;i++){
  if(!started)for(const f of page.frames()){
   const b=f.getByRole('button',{name:/^(play|play now|start game)$/i}).or(f.getByRole('link',{name:/^(play|play now|start game)$/i})).first();
   try{if(await b.isVisible()){await b.click({timeout:3000});r.actions.push('Play');started=true;break}}catch{}
  }
  await page.waitForTimeout(3000);
  let c=null;
  for(const f of page.frames()){const l=f.locator('canvas').first();if(await l.isVisible().catch(()=>false)){c=l;break}}
  if(!c)continue;
  try{
   const box=await timeout(c.boundingBox(),5000);if(!box||box.width<300||box.height<180)continue;
   const shot=await timeout(cdp.send('Page.captureScreenshot',{format:'png',clip:{x:box.x,y:box.y,width:box.width,height:box.height,scale:1},captureBeyondViewport:false}),15000);
   const b=Buffer.from(shot.data,'base64'),v=classify(b),s={i,t:(Date.now()-t0)/1000,...v,hash:hash(b)};
   r.samples.push(s);console.log('LOWRES_STATE '+JSON.stringify(s));fs.writeFileSync('diagnostic/frame-'+i+'.png',b);
   if(v.state==='loading')loadingSeen=true;
   if((v.state==='main-menu'||v.state==='new-game-menu')&&menuCount<6){
     await page.mouse.click(box.x+box.width*.5,box.y+box.height*v.gy);await page.keyboard.press('Enter');r.actions.push({i,action:'highlighted menu click + Enter',state:v.state});menuCount++;
   }else if(loadingSeen&&v.state==='unknown'&&v.nonblack>.12&&skipCount<3){
     await page.keyboard.press('Enter');r.actions.push({i,action:'ordinary cutscene skip attempt Enter'});skipCount++;
    }else if(loadingSeen&&v.state==='unknown'&&v.nonblack>.85&&skipCount===3&&probeCount<2){
     // Previous visually inspected frame 15 onwards shows Tommy, HUD and vehicle tutorial.
     // Sample before and after each ordinary input; visual inspection still required.
     const commands=['KeyF','KeyW'];
     const key=commands[probeCount];const t=Date.now();
     // Keep existing canvas focus; do not click or toggle the entry/exit key again.
     await page.keyboard.down(key);await page.waitForTimeout(probeCount===0?180:7000);await page.keyboard.up(key);if(probeCount===0)await page.waitForTimeout(6000);
     r.actions.push({i,action:'ordinary control probe',key,elapsed_ms:Date.now()-t});probeCount++;
   }else if(probeCount===2&&v.state==='unknown'&&v.nonblack>.75){
     // The prior run showed the Admiral and the on-screen W-to-accelerate tutorial.
     // Measure wall-clock input sequence, not simulated game time or achieved FPS.
     const t=Date.now();const route=[['KeyW'],['KeyW'],['KeyW','KeyD'],['KeyW'],['KeyS'],['KeyW']];
     let n=r.actions.filter(a=>a.action==='driving probe').length;
     if(n<route.length){
       for(const key of route[n])await page.keyboard.down(key);
       await page.waitForTimeout(10000);
       for(const key of route[n])await page.keyboard.up(key);
       r.actions.push({i,action:'driving probe',keys:route[n],elapsed_ms:Date.now()-t});
     }
   }
  }catch(e){r.errors.push(String(e).slice(0,180));console.log('SAMPLE_ERROR '+String(e).slice(0,180))}
 }
 }catch(e){r.error=String(e).slice(0,200)}
 finally{r.elapsed_s=(Date.now()-t0)/1000;fs.writeFileSync('diagnostic/receipt.json',JSON.stringify(r,null,2));console.log('LOWRES_RECEIPT '+JSON.stringify(r));await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
