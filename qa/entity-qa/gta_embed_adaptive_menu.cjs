// Normal public menu controls with framebuffer-based state detection. No asset export.
const {chromium}=require('playwright');
const fs=require('node:fs');const crypto=require('node:crypto');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1280,height:800}});
 const r={scope:'public player test only',samples:[],actions:[],resources:{},errors:[],gameplay_verified:false};
 fs.mkdirSync('diagnostic',{recursive:true});
 page.on('pageerror',e=>r.errors.push(String(e).slice(0,200)));
 page.on('response',p=>{try{const ext=new URL(p.url()).pathname.split('.').pop().toLowerCase();if(['wasm','ifp','dff','txd','img','dir','data','bin','scm','col','gxt','ogg','wav','mp3','zip'].includes(ext)){const k=ext+':'+p.status();r.resources[k]=(r.resources[k]||0)+1;}}catch{}});
 try{
 const nav=await page.goto('https://www.miniplay.com/embed/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});r.http=nav?.status();
 if([401,403,429,451].includes(r.http)){r.blocked=true;return;}
 const cdp=await page.context().newCDPSession(page);
 let menuActions=0,started=false;
 for(let i=0;i<35;i++){
   for(const f of page.frames()){
     const b=f.getByRole('button',{name:/^(play|play now|start game)$/i}).or(f.getByRole('link',{name:/^(play|play now|start game)$/i})).first();
     try{if(!started&&await b.isVisible()){await b.click({timeout:3000});r.actions.push('Play');started=true;break;}}catch{}
   }
   await page.waitForTimeout(5000);
   let c=null;
   for(const f of page.frames()){const l=f.locator('canvas').first();if(await l.isVisible().catch(()=>false)){c=l;break;}}
   if(!c)continue;
   try{
    const box=await c.boundingBox();if(!box||box.width<320||box.height<200)continue;
    const shot=await cdp.send('Page.captureScreenshot',{format:'png',clip:{x:box.x,y:box.y,width:box.width,height:box.height,scale:1},captureBeyondViewport:false});
    const v=await page.evaluate(async data=>{const img=new Image();img.src='data:image/png;base64,'+data;await img.decode();const cv=document.createElement('canvas');cv.width=320;cv.height=188;const x=cv.getContext('2d');x.drawImage(img,0,0,320,188);const p=x.getImageData(0,0,320,188).data;let nonblack=0,green=0,gy=0,pink=0,bar=0;for(let j=0;j<p.length;j+=4){const n=j/4,a=n%320,b=Math.floor(n/320),R=p[j],G=p[j+1],B=p[j+2];if(Math.max(R,G,B)>30)nonblack++;if(R>150&&B>130&&R>G+25&&B>G+15){pink++;if(b>188*.63&&b<188*.68)bar++;}if(a>112&&a<208&&b>56&&b<94&&G>R+35&&G>B+20&&G>75){green++;gy+=b;}}return {nonblack:nonblack/(320*188),pink:pink/(320*188),green,gy:green?gy/green/188:null,bar};},shot.data);
    const state=v.nonblack>.4&&v.pink>.012&&v.green>100?(v.gy>.39?'main-menu':'new-game-menu'):v.nonblack<.05&&v.bar>15?'loading':'unknown';
    const sample={i,state,...v,hash:crypto.createHash('sha256').update(Buffer.from(shot.data,'base64')).digest('hex')};r.samples.push(sample);console.log('STATE '+JSON.stringify(sample));
    if(i===0||state!==r.samples.at(-2)?.state||i%5===0)fs.writeFileSync('diagnostic/frame-'+i+'.png',Buffer.from(shot.data,'base64'));
    if((state==='main-menu'||state==='new-game-menu')&&menuActions<6){
       await c.click({position:{x:box.width*.5,y:box.height*v.gy},timeout:3000});await page.keyboard.press('Enter');r.actions.push({i,state,command:'click highlighted menu + Enter'});menuActions++;
    }
   }catch(e){r.errors.push(String(e).slice(0,180));}
 }
 }catch(e){r.error=String(e).slice(0,200)}
 finally{fs.writeFileSync('diagnostic/receipt.json',JSON.stringify(r,null,2));console.log('GTA_ADAPTIVE_RECEIPT '+JSON.stringify(r));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
