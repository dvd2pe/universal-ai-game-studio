const {chromium}=require('playwright');
const fs=require('node:fs');const crypto=require('node:crypto');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1280,height:800}});
 const result={scope:'ordinary public game launch and visual diagnostic, no asset export',actions:[],frames:[],errors:[],resources:{}};
 fs.mkdirSync('diagnostic',{recursive:true});
 page.on('pageerror',e=>result.errors.push(String(e).slice(0,200)));
 page.on('response',r=>{try{let u=new URL(r.url()),ext=(u.pathname.match(/\.([a-z0-9]{1,8})$/i)||[])[1]?.toLowerCase();if(['wasm','ifp','dff','txd','img','dir','data','bin','scm','col','gxt','ogg','wav','mp3','zip'].includes(ext)){let k=ext+':'+r.status();result.resources[k]=(result.resources[k]||0)+1;}}catch{}});
 async function canvas(){for(const f of page.frames()){const c=f.locator('canvas').first();if(await c.isVisible().catch(()=>false))return c;}return null;}
 async function snap(name){try{const b=await page.screenshot({path:'diagnostic/'+name+'.png',timeout:8000});result.frames.push({name,sha256:crypto.createHash('sha256').update(b).digest('hex')});}catch(e){result.errors.push('Screenshot '+name+': '+String(e).slice(0,160));}}
 try{
 const nav=await page.goto('https://www.miniplay.com/embed/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});result.http=nav?.status();
 if([401,403,429,451].includes(result.http)){result.blocked=true;return;}
 for(let i=0;i<5&&!result.actions.length;i++){
 for(const f of page.frames()){
 const b=f.getByRole('button',{name:/^(play|play now|start game)$/i}).or(f.getByRole('link',{name:/^(play|play now|start game)$/i})).first();
 try{if(await b.isVisible()){await b.click({timeout:3000});result.actions.push('Play');break;}}catch{}
 }if(!result.actions.length)await page.waitForTimeout(3000);}
 await page.waitForTimeout(22000);await snap('01-menu');
 const c=await canvas();if(!c)return;
 const box=await c.boundingBox();
 await c.click({position:{x:box.width*0.5,y:box.height*0.403},timeout:5000});
 await page.keyboard.press('Enter');result.actions.push('Start Game');
 await page.waitForTimeout(2500);await snap('02-new-game');
 await page.keyboard.press('Enter');result.actions.push('New Game');
 for(let i=0;i<6;i++){await page.waitForTimeout(15000);await snap('loading-'+i);}
 }catch(e){result.error=String(e).slice(0,300);}
 finally{fs.writeFileSync('diagnostic/receipt.json',JSON.stringify(result,null,2));console.log('GTA_LOADING_RECEIPT '+JSON.stringify(result));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
