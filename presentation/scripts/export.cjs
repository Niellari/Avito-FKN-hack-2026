// npm install --no-save playwright; node scripts/export.cjs
const path=require('node:path');
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
(async()=>{
 const root=path.resolve(__dirname,'..');
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try {
 const page=await browser.newPage({viewport:{width:1600,height:900},deviceScaleFactor:1});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const network=[];page.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url());});
 await page.goto(pathToFileURL(path.join(root,'index.html')).href);
 await page.evaluate(()=>document.fonts.ready);
 await page.emulateMedia({reducedMotion:'reduce'});
 fs.mkdirSync(path.join(root,'.build'),{recursive:true});
 const count=await page.locator('.slide').count();
 const overflow=[];
 for(let n=1;n<=count;n++){
  await page.evaluate(n=>{current=n-1;updateSlide();},n);
  await page.waitForTimeout(100);
  const problems=await page.locator('.slide.active').evaluate(s=>{
   const r=s.getBoundingClientRect();return [...s.querySelectorAll('h1,h2,h3,p,pre,blockquote,article,footer,a')].flatMap(e=>{
    const x=e.getBoundingClientRect();return x.right>r.right+1||x.left<r.left-1||x.bottom>r.bottom+1||x.top<r.top-1||e.scrollWidth>e.clientWidth+2?[{tag:e.tagName,text:e.textContent.slice(0,65),width:e.clientWidth,scrollWidth:e.scrollWidth}]:[];
   });
  });
  if(problems.length)overflow.push({slide:n,problems});
  await page.screenshot({path:path.join(root,`.build/slide-${n}.png`)});
 }
 // Проверка клавиш и кликов штатного навигатора шаблона.
 await page.keyboard.press('Home');if(await page.locator('#current').textContent()!=='1')throw Error('Home navigation');
 await page.keyboard.press('ArrowRight');if(await page.locator('#current').textContent()!=='2')throw Error('Arrow navigation');
 await page.locator('#nextBtn').click({force:true});if(await page.locator('#current').textContent()!=='3')throw Error('Button navigation');
 await page.keyboard.press('End');if(await page.locator('#current').textContent()!==String(count))throw Error('End navigation');
 await page.pdf({path:path.join(root,'FKN_Ficha_Defense.pdf'),preferCSSPageSize:true,printBackground:true});
 const report={slides:count,errors,externalRequests:network,overflow};fs.writeFileSync(path.join(root,'.build/validation.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report,null,2));
 if(errors.length||network.length||overflow.length)process.exitCode=1;
 } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
