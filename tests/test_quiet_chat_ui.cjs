// Real Chromium with local-only test replies. Optionally save review screenshots.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62143',web=path.join(__dirname,'..','web'),id='a'.repeat(32);
const answer='*Тэнмиюка отложила книгу. Тёплый свет ложился на золотое кольцо у окна.*\n\n— Радость в мелочах, хозяин. Расскажи, как прошёл твой день.\n\nЯ бы начала с самого интересного. Не обязательно торопиться.';
const initial=Array.from({length:6},(_,i)=>[{role:'user',content:'Продолжим разговор '+(i+1)+'?',model:'mock/model'},{role:'assistant',content:answer+'\n\n'+('Обычная длинная строка для проверки чтения. '.repeat(7)),model:'mock/model'}]).flat();
const draft={id,rev:0,text:'',requestId:'',sentText:''};
async function test(browser,width){
 const context=await browser.newContext({viewport:{width,height:820}});
 try{
  const page=await context.newPage();const errors=[];const messages=structuredClone(initial), d={...draft};let sends=0, release;
  page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',dlg=>dlg.accept());
  await page.route('**/*',async r=>{
   const u=new URL(r.request().url());assert.equal(u.origin,site);
   if(['/','/chat.js','/memory.js','/style.css'].includes(u.pathname)){
    const file=u.pathname==='/'?'index.html':u.pathname.slice(1);
    return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
   }
   if(u.pathname==='/favicon.ico')return r.fulfill({status:204});
   const b=r.request().postDataJSON();let result;
   switch(u.pathname){
    case '/health':result={status:'ready',mode:'normal',python:'3.13',sqlite:'3',node:true,port:62143,database:{status:'ready',launches:1},instance:'quiet-fixture'};break;
    case '/api/state':result={safe:false,offline:false,key:'session',windows:true,files:['README.md'],chats:[{id,title:'Вечер во дворце'}]};break;
    case '/api/models':result={key:'session',selected:'mock/model',models:[{id:'mock/model',billable:false}]};break;
    case '/api/draft-get':result={draft:{...d,id:b.id||id}};break;
    case '/api/draft-save':Object.assign(d,b,{rev:d.rev+1});result={draft:{...d}};break;
    case '/api/history':result={messages};break;
    case '/api/recall-preview':result={memories:[],turns:[]};break;
    case '/api/send':sends++;await new Promise(r=>release=r);messages.push({role:'user',content:b.text,model:'mock/model'},{role:'assistant',content:answer,model:'mock/model'});result={id,answer,chats:[{id,title:'Вечер во дворце'}]};break;
    default:throw Error(u.pathname);
   }
   return r.fulfill({json:result});
  });
  await page.goto(site);await page.locator('article.assistant').first().waitFor();await page.waitForFunction(()=>!document.querySelector('#text').disabled);
  assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
  if(width>780){assert(await page.locator('#side').isVisible());await page.locator('#panel').click();assert(!(await page.locator('#side').isVisible()));await page.locator('#panel').click();assert(await page.locator('#side').isVisible());}
  else{assert(!(await page.locator('#side').isVisible()));await page.locator('#panel').click();assert(await page.locator('#side').isVisible());assert(await page.locator('.chat').evaluate(n=>n.inert));await page.locator('#closeSide').click();assert(!(await page.locator('.chat').evaluate(n=>n.inert)));}
  assert(await page.locator('#send').evaluate(n=>n.getBoundingClientRect().width>=44 && n.getBoundingClientRect().height>=44));
  assert.equal(await page.locator('article.assistant .speaker svg').count(),6);
  assert.equal(await page.locator('article.assistant .stageAction').first().evaluate(n=>getComputedStyle(n).fontStyle),'italic');
  await page.locator('#scroll').evaluate(n=>n.scrollTop=180);await page.locator('#jumpLatest').waitFor();
  await page.locator('#jumpLatest').click();assert(await page.locator('#scroll').evaluate(n=>n.scrollHeight-n.clientHeight-n.scrollTop<3));
  if(process.env.REVIEW_DIR){await fs.mkdir(process.env.REVIEW_DIR,{recursive:true});await page.screenshot({path:path.join(process.env.REVIEW_DIR,'chat-'+width+'.png')});}
  await page.locator('#text').fill('Продолжим, Тэнмиюка.');await page.locator('#send').click();await page.waitForFunction(()=>document.querySelector('article.pending'));
  await page.locator('#scroll').evaluate(n=>n.scrollTop=160);await page.locator('#jumpLatest').waitFor();const before=await page.locator('#scroll').evaluate(n=>n.scrollTop);
  assert.equal(sends,1);release();await page.waitForFunction(()=>!document.querySelector('article.pending') && document.querySelectorAll('article.assistant').length===7);
  // Wait for final state rebuild, including restored reading position.
  await page.waitForFunction(()=>!document.querySelector('#text').disabled);
  assert(Math.abs(await page.locator('#scroll').evaluate(n=>n.scrollTop)-before)<8);
  assert(await page.locator('#jumpLatest').isVisible());await page.locator('#jumpLatest').click();assert(await page.locator('#scroll').evaluate(n=>n.scrollHeight-n.clientHeight-n.scrollTop<3));
  assert.equal(sends,1);assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [320,390,1100,1440])await test(browser,width);console.log('PASS 320/390/1100/1440: responsive chat, accessible controls, panel, scene typography, stable scroll, jump and one send.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
