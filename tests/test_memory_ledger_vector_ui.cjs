// Real Chromium with local-only API fixtures. No provider or account data.
const {chromium}=require('playwright');const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62145',web=path.join(__dirname,'..','web'),cid='a'.repeat(32);
const rows=[{memoryId:'b'.repeat(32),version:2,action:'changed',when:'2026-12-23T04:00:00Z',category:'knowledge',importance:'important',evidence:'author_confirmed',current:true,text:'Проверенный факт <img src=bad>',sourceTitle:'Дневник',warning:'Перепроверь дату'},{memoryId:'b'.repeat(32),version:1,action:'baseline',when:'2026-12-20T04:00:00Z',category:null,importance:null,evidence:'metadata_only',current:false,text:null,sourceTitle:null,warning:null}];
async function test(browser,width){
 const context=await browser.newContext({viewport:{width,height:820}});let steps=0;let release;const calls=[];
 const base={total:10,indexed:1,skipped:0,remaining:9,chunks:2,complete:false,modelReady:true};
 let status={...base};
 try{
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url());assert.equal(u.origin,site);const k=u.pathname;
  if(['/','/chat.js','/memory.js','/style.css'].includes(k)){const file=k==='/'?'index.html':k.slice(1);return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});}
  if(k==='/favicon.ico')return r.fulfill({status:204});const b=r.request().postDataJSON();calls.push(k);let result;
  switch(k){
   case '/health':result={database:{status:'ready'},instance:'vector-fixture'};break;
   case '/api/state':result={safe:false,offline:false,key:'session',windows:true,ledger:true,vectorIndex:true,semantic:{state:'ready',label:'Локальная модель готова'},files:[],chats:[{id:cid,title:'Дневник'}]};break;
   case '/api/models':result={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};break;
   case '/api/history':result={messages:[{role:'user',content:'Привет'},{role:'assistant',content:'Здравствуй.'}]};break;
   case '/api/draft-get':result={draft:{id:cid,rev:0,text:'',requestId:'',sentText:''}};break;
   case '/api/memory-search':case '/api/experience-list':result={entries:[],more:false};break;
   case '/api/memory-ledger':result={entries:rows,more:false};break;
   case '/api/semantic-index-status':result={...status};break;
   case '/api/semantic-index-step':steps++;assert.equal(b.confirmed,true);await new Promise(r=>release=r);status={...status,indexed:status.indexed+2,remaining:status.remaining-2,chunks:status.chunks+4};result={...status,processedChunks:4,busy:false};break;
   default:throw Error(k);
  }
  return r.fulfill({json:result});
 });
 await page.goto(site);await page.locator('article.assistant').waitFor();if(width<=780)await page.locator('#panel').click();
 await page.locator('#memoryPanel > summary').click();await page.getByText('Локальная модель готова',{exact:true}).waitFor();
 assert(!calls.includes('/api/memory-ledger'));assert(!calls.includes('/api/semantic-index-step'));
 await page.locator('#memoryLedger > summary').click();await page.getByText('Проверенный факт <img src=bad>',{exact:true}).waitFor();assert.equal(await page.locator('#memoryLedger img').count(),0);assert(await page.getByText('Перепроверь дату',{exact:true}).isVisible());assert(await page.getByText('Текст предыдущей версии не хранится в журнале.',{exact:true}).isVisible());
 await page.locator('#vectorIndex > summary').click();await page.getByText('Готово: 1 · пропущено: 0 · осталось: 9 · векторов: 2',{exact:true}).waitFor();assert.equal(steps,0);
 await page.locator('#vectorIndex button').click();await page.waitForFunction(()=>document.querySelector('#vectorIndex button').textContent.includes('Остановить после пакета'));
 while(steps===0)await page.waitForTimeout(20);await page.locator('#vectorIndex button').click();release();
 await page.getByText('Готово: 3 · пропущено: 0 · осталось: 7 · векторов: 6',{exact:true}).waitFor();await page.waitForTimeout(400);assert.equal(steps,1);assert.equal(await page.locator('#vectorIndex progress').evaluate(e=>e.value),3);
 assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});assert(!calls.includes('/api/send'));assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));assert.deepEqual(errors,[]);
 }finally{if(release)release();await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [390,1440])await test(browser,width);console.log('PASS 390/1440: local source ledger, no automatic vector rebuilding, explicit one-step then stop, no attachment/network send.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
