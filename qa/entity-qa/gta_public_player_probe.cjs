// Read-only public browser smoke test. No resource body export, no bypass.
const {chromium}=require('playwright');
const crypto=require('node:crypto');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
(async()=>{
const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const page=await browser.newPage({viewport:{width:1280,height:800}});
const events=[],errors=[], seen=new Set();
let phase='navigation';
page.on('response',r=>{try{const u=new URL(r.url());const type=r.headers()['content-type']||'';const ext=(u.pathname.match(/\.([a-z0-9]{1,10})$/i)||[])[1]||''; const key=[u.hostname,type,ext,r.status()].join('|'); if(!seen.has(key)){seen.add(key);events.push({host:u.hostname,type:type.split(';')[0],ext,status:r.status(),phase});}}catch{}});
page.on('pageerror',e=>errors.push(String(e).slice(0,200)));
const result={scope:'public player observation only; no asset copying or offline mirror',url:process.env.PLAYER_URL};
try{
const nav=await page.goto(result.url,{waitUntil:'domcontentloaded',timeout:45000});
result.http=nav?.status();
if([401,403,429,451].includes(result.http)){result.blocked=true;return;}
await page.waitForTimeout(3000);
for(const frame of page.frames()){
for(const label of [/^(accept all|aceptar todas|aceptar|allow all cookies)$/i,/^(play|jugar|jugar ahora|play now|start game|iniciar juego)$/i]){
try{const button=frame.getByRole('button',{name:label}).first();if(await button.isVisible({timeout:1500})) {await button.click({timeout:2000});}}catch{}
}}
phase='player';
await page.waitForTimeout(20000);
result.frames=[];
for(const frame of page.frames()){
try{const url=new URL(frame.url());const body=await frame.locator('body').innerText({timeout:1500}).catch(()=> '');
const canvases=await frame.locator('canvas').evaluateAll(cs=>cs.map(c=>({width:c.width,height:c.height,visible:c.getBoundingClientRect().width>0&&c.getBoundingClientRect().height>0})));
const features=await frame.evaluate(()=>({wasm:typeof WebAssembly!=='undefined',resources:performance.getEntriesByType('resource').map(e=>{try{return new URL(e.name).pathname.split('.').pop().toLowerCase()}catch{return ''}}).filter(x=>['wasm','dff','txd','img','dir','pak','data','bin','js','mem','zip','mp3','ogg','wav','scm','ifp','col','gxt','mp4'].includes(x))})).catch(()=>null);
let canvasChange=null;
const loc=frame.locator('canvas').first();
if(canvases.some(c=>c.visible&&c.width>=320&&c.height>=200)){try{const a=hash(await loc.screenshot({timeout:3000}));await page.waitForTimeout(1500);const b=hash(await loc.screenshot({timeout:3000}));canvasChange=a!==b;}catch{}}
result.frames.push({host:url.hostname,path:url.pathname,canvases,features,canvasChange,text:body.replace(/\s+/g,' ').slice(0,220)});
}catch{}}
result.canvas_observed=result.frames.some(f=>f.canvases.some(c=>c.visible&&c.width>=320&&c.height>=200));
result.canvas_changes=result.frames.some(f=>f.canvasChange===true);
result.wasm_response=events.some(e=>e.status===200&&(e.ext==='wasm'||e.type==='application/wasm'));
result.renderware_response=events.some(e=>e.status===200&&['dff','txd','img','dir','ifp','scm','col'].includes(e.ext));
result.gameplay_verified=false;
}catch(e){result.error=String(e).slice(0,300)}
finally{result.network=events.slice(0,100);result.errors=errors.slice(0,8);console.log('PUBLIC_PLAYER_RECEIPT '+JSON.stringify(result));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
