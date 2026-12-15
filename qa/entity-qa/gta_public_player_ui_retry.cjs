// Normal public UI interaction only. No direct iframe URL guessing or access bypass.
const {chromium}=require('playwright');
const crypto=require('node:crypto');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const context=await browser.newContext({viewport:{width:1366,height:900},locale:'en-US'});
 const page=await context.newPage();
 const report={clickDiagnostics:[],scope:'ordinary public UI; metadata only',actions:[],resources:[],errors:[],gameplay_verified:false};
 const seen=new Set();
 context.on('page',p=>{p.on('pageerror',e=>report.errors.push(String(e).slice(0,160)))});
 page.on('pageerror',e=>report.errors.push(String(e).slice(0,160)));
 context.on('response',r=>{try{const u=new URL(r.url()),ext=(u.pathname.match(/\.([a-z0-9]{1,10})$/i)||[])[1]?.toLowerCase(),mime=(r.headers()['content-type']||'').split(';')[0];if(!['wasm','dff','txd','img','dir','ifp','scm','col','gxt','data','pak','bin','mem'].includes(ext)&&mime!=='application/wasm')return;const key=[u.hostname,ext,mime,r.status()].join('|');if(!seen.has(key)){seen.add(key);report.resources.push({host:u.hostname,ext,mime,status:r.status()});}}catch{}});
 async function clickNormal(patterns,phase){
   for(const p of context.pages()) for(const f of p.frames()) {
     for(const pattern of patterns){
       const loc=f.getByRole('button',{name:pattern}).or(f.getByRole('link',{name:pattern}));
       const count=Math.min(await loc.count().catch(()=>0),5);
       for(let i=0;i<count;i++){const l=loc.nth(i);try{if(await l.isVisible()&&await l.isEnabled()){const label=(await l.innerText({timeout:1500}).catch(()=>'' )).trim().slice(0,80);await l.click({timeout:3000});report.actions.push({phase,label});return true;}}catch{}}
     }
   }return false;
 }
 try{
 const nav=await page.goto(process.env.PLAYER_URL||'https://www.miniplay.com/game/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});
 report.http=nav?.status();
 if([401,403,429,451].includes(report.http)){report.blocked=true;return;}
 await page.waitForTimeout(5000);
 // Prefer privacy-preserving consent choices, only using presented buttons.
 await clickNormal([/^(reject all|decline all|reject optional|continue without accepting|reject|no thanks|do not consent)$/i],'consent');
 await page.waitForTimeout(2500);
 await clickNormal([/^close$/i],'dismiss-visible-dialog');
 for(let i=0;i<2;i++){
  let clicked=false;
  // The text visible on screen need not equal the accessibility name.
  for(const loc of [page.locator('button,a,[role=button]').filter({hasText:/Grand Theft Auto:\s*Vice City\s*PLAY NOW/i}),page.getByText(/^PLAY NOW$/i)]){
   for(let j=0;j<Math.min(await loc.count().catch(()=>0),4);j++){
    const l=loc.nth(j);
    try{
     if(!await l.isVisible())continue;
     const details=await l.evaluate(e=>({tag:e.tagName,text:(e.innerText||'').trim().slice(0,100),label:e.getAttribute('aria-label'),role:e.getAttribute('role')}));
     try{await l.click({timeout:5000});report.actions.push({phase:'play-visible',label:details.text});clicked=true;break;}
     catch(e){report.clickDiagnostics.push({...details,error:String(e).slice(0,450)});}
    }catch{}
   }
   if(clicked)break;
  }
  if(!clicked)clicked=await clickNormal([/^Grand Theft Auto: Vice City\s+PLAY NOW$/i,/^(play|play now|play game|start game|start|jugar|jugar ahora)$/i],'play');
  if(!clicked)break;await page.waitForTimeout(15000);
 }
 report.pages=[];
 for(const p of context.pages()){
  const entry={host:new URL(p.url()).hostname,frames:[]};
  for(const f of p.frames()){
   try{
    const canvases=await f.locator('canvas').evaluateAll(cs=>cs.map(c=>({width:c.width,height:c.height,visible:c.getBoundingClientRect().width>0&&c.getBoundingClientRect().height>0})));
    const videos=await f.locator('video').evaluateAll(vs=>vs.map(v=>({width:v.videoWidth,height:v.videoHeight,paused:v.paused,ready:v.readyState,visible:v.getBoundingClientRect().width>0&&v.getBoundingClientRect().height>0})));
    const controls=await f.locator('button,a,[role=button]').evaluateAll(ls=>ls.filter(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0).map(e=>(e.innerText||e.getAttribute('aria-label')||e.title||'').trim().replace(/\s+/g,' ')).filter(s=>s&&s.length<100&&/play|start|consent|reject|accept|privacy|continue|close|game/i.test(s)).slice(0,15));
    let changing=false;
    if(canvases.some(c=>c.visible&&c.width>=320&&c.height>=200)){
      const loc=f.locator('canvas').first();
      try{const a=hash(await loc.screenshot({timeout:2500}));await p.waitForTimeout(1200);const b=hash(await loc.screenshot({timeout:2500}));changing=a!==b;}catch{}
    }
    const host=new URL(f.url()).hostname;
    if(canvases.length||videos.some(v=>v.visible)||controls.length||host==='www.miniplay.com')entry.frames.push({host,canvases,videos:videos.filter(v=>v.visible),controls,changing});
   }catch{}
  }
  report.pages.push(entry);
 }
 report.canvas_observed=report.pages.some(p=>p.frames.some(f=>f.canvases.some(c=>c.visible&&c.width>=320&&c.height>=200)));
 report.canvas_changes=report.pages.some(p=>p.frames.some(f=>f.changing));
 report.wasm_observed=report.resources.some(r=>r.status===200&&(r.ext==='wasm'||r.mime==='application/wasm'));
 // Canvas movement is not sufficient to certify actual gameplay.
 }catch(e){report.error=String(e).slice(0,300);}
 finally{report.errors=report.errors.slice(0,8);console.log('PUBLIC_PLAYER_UI_RECEIPT '+JSON.stringify(report));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
