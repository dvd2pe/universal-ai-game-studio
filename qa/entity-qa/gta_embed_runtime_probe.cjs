// Official publicly published embed; ordinary menu interaction only.
const {chromium}=require('playwright');
const crypto=require('node:crypto');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1280,height:800}});
 const result={http:null,actions:[],samples:[],resourceTypes:{},errors:[],gameplay_verified:false};
 page.on('pageerror',e=>result.errors.push(String(e).slice(0,200)));
 page.on('response',r=>{try{let u=new URL(r.url()),ext=(u.pathname.match(/\.([a-z0-9]{1,8})$/i)||[])[1]?.toLowerCase()||'none';if(!['wasm','ifp','dff','txd','img','dir','data','bin','scm','col','gxt','ogg','wav','mp3','zip','js'].includes(ext))return;let k=ext+':'+r.status();result.resourceTypes[k]=(result.resourceTypes[k]||0)+1;}catch{}});
 try{
 const nav=await page.goto('https://www.miniplay.com/embed/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});result.http=nav?.status();
 if([401,403,429,451].includes(result.http)){result.blocked=true;return;}
 const start=Date.now();
 for(let i=0;i<8;i++){
   for(const f of page.frames()){
     const play=f.getByRole('button',{name:/^(play|start game|play now)$/i}).or(f.getByRole('link',{name:/^(play|start game|play now)$/i})).first();
     try{if(!result.actions.length&&await play.isVisible()){await play.click({timeout:3000});result.actions.push('Play');}}catch{}
   }
   await page.waitForTimeout(10000);
   for(const f of page.frames()){
    try{
     const c=f.locator('canvas').first();
     if(!await c.isVisible())continue;
     const a=await c.screenshot({timeout:5000});
     // Read decoded screenshot pixels inside the browser, no asset extraction or screenshot publication.
     const sample=await page.evaluate(async data=>{const img=new Image();img.src='data:image/png;base64,'+data;await img.decode();let c=document.createElement('canvas');c.width=128;c.height=80;let x=c.getContext('2d');x.drawImage(img,0,0,128,80);let p=x.getImageData(0,0,128,80).data;let hist=new Set(),nonblack=0,bright=0;for(let i=0;i<p.length;i+=4){hist.add((p[i]>>4)*256+(p[i+1]>>4)*16+(p[i+2]>>4));if(p[i]+p[i+1]+p[i+2]>30)nonblack++;if(p[i]+p[i+1]+p[i+2]>600)bright++;}return {colors:hist.size,nonblack:nonblack/10240,bright:bright/10240};},a.toString('base64'));
     result.samples.push({t:(Date.now()-start)/1000,hash:hash(a),...sample,body:(await f.locator('body').innerText({timeout:1500}).catch(()=> '')).replace(/\s+/g,' ').slice(0,200)});
     break;
    }catch{}
   }
   if(i===5 && result.samples.some(s=>s.colors>20&&s.nonblack>.1)){
      const f=page.frames().find(f=>f.url().includes('ext.minijuegosgratis.com'));
      if(f){try{await f.locator('canvas').first().click({timeout:3000});await page.keyboard.press('Enter');result.actions.push('Canvas focus + Enter');}catch(e){result.errors.push(String(e).slice(0,200));}}
   }
 }
 result.distinct_frames=new Set(result.samples.map(s=>s.hash)).size;
 result.render_nonblack=result.samples.some(s=>s.colors>20&&s.nonblack>.1);
 // This still does not prove a specific GTA scene or controllability without visual evidence.
 }catch(e){result.error=String(e).slice(0,300);}
 finally{console.log('GTA_EMBED_RUNTIME '+JSON.stringify(result));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
