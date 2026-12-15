const {chromium}=require('playwright');
const fs=require('node:fs');const crypto=require('node:crypto');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1280,height:800}});
 const receipt={actions:[],frames:[],errors:[],scope:'normal public player diagnostic screenshots; no original asset download or offline mirror'};
 fs.mkdirSync('diagnostic',{recursive:true});
 page.on('pageerror',e=>receipt.errors.push(String(e).slice(0,200)));
 try{
 const nav=await page.goto('https://www.miniplay.com/embed/gta-vice-city',{waitUntil:'domcontentloaded',timeout:45000});receipt.http=nav?.status();
 if([401,403,429,451].includes(receipt.http)){receipt.blocked=true;return;}
 for(let i=0;i<5;i++){
  for(const frame of page.frames()){
   try{const b=frame.getByRole('button',{name:/^(play|play now|start game)$/i}).or(frame.getByRole('link',{name:/^(play|play now|start game)$/i})).first();if(!receipt.actions.length&&await b.isVisible()){await b.click({timeout:3000});receipt.actions.push('Play');}}catch{}
  }
  await page.waitForTimeout(6000);
  for(const frame of page.frames()){
   try{
    const c=frame.locator('canvas').first();if(!await c.isVisible())continue;
    const buf=await c.screenshot({path:'diagnostic/canvas-'+i+'.png',timeout:5000});
    receipt.frames.push({i,sha256:crypto.createHash('sha256').update(buf).digest('hex')});
    break;
   }catch{}
  }
 }
 }catch(e){receipt.error=String(e).slice(0,200)}
 finally{fs.writeFileSync('diagnostic/receipt.json',JSON.stringify(receipt,null,2));console.log('VISUAL_RECEIPT '+JSON.stringify(receipt));await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
