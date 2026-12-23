// Windows clipboard encodes line breaks as CRLF; compare all other characters exactly.
const nativeClipboardText = text => process.platform === 'win32' ? text.replace(/\r\n/g, '\n') : text;
// Optional Chromium smoke, fully local HTTP fixtures. No provider, token or billing.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62141',web=path.join(__dirname,'..','web');
const long='Фонари качались над площадью. '.repeat(11)+'\n\n— Вы танцуете?\n«Неужели?», подумала она.\n— Только сегодня.\n\n*Она протянула ладонь.*';
async function smoke(browser,width){
 const context=await browser.newContext({viewport:{width,height:800},permissions:['clipboard-read','clipboard-write']});
 let release=()=>{}, started=()=>{};
 const page=await context.newPage(),errors=[],sends=[],polls=[],checks=[];
 const thread='now';let hasStream=true,stored={id:thread,rev:0,text:'',requestId:'',sentText:''},stopPoll=false,mode='ok';
 let gate,stage='Начало ответа.',entries=Array.from({length:18},(_,i)=>({role:i%2?'assistant':'user',content:'Ранее, '+i+'. '+('Сохрани этот абзац. '.repeat(12)),model:'mock'}));
 function pauseSend(){gate=new Promise(r=>release=r);return new Promise(r=>started=r);}
 page.on('pageerror',err=>errors.push(String(err)));page.on('dialog',d=>d.accept());
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url());assert.equal(u.origin,site);const k=u.pathname;
  if(['/','/chat.js','/memory.js','/style.css'].includes(k)){
   const f=k==='/'?'index.html':k.slice(1);return r.fulfill({contentType:f.endsWith('html')?'text/html':f.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,f))});
  }
  const b=r.request().method()==='POST'?r.request().postDataJSON():{};let out={};
  if(k==='/favicon.ico')return r.fulfill({status:204});
  if(k==='/health')out={instance:'test',database:{status:'ready'}};
  else if(k==='/api/state')out={safe:false,offline:false,key:'session',files:[],chats:[{id:thread,title:'Сцена'}],...(hasStream?{streaming:true}:{})};
  else if(k==='/api/history')out={messages:entries};
  else if(k==='/api/models')out={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};
  else if(k==='/api/draft-get')out={draft:stored};
  else if(k==='/api/draft-save'){stored={...b,rev:stored.rev+1};out={draft:stored};}
  else if(k==='/api/recall-preview')out={memories:[],turns:[]};
  else if(k==='/api/request-progress'){
   polls.push(b);assert.deepEqual(Object.keys(b),['requestId']);
   if(stopPoll)return r.abort('failed');
   out=polls.length===1?{status:'not_found'}:{status:'pending',text:stage,reasoning_content:'DO_NOT_RENDER',reasoning:'PRIVATE_FIELD'};
  }else if(k==='/api/send'){
   sends.push(b);started();await gate;
   if(mode==='drop')return r.abort('failed');
   entries.push({role:'user',content:b.text},{role:'assistant',content:long,model:'fake/model'});
   out={id:thread,answer:long};
  }else if(k==='/api/request-status'){checks.push(b);out={status:'unknown'};}
  else throw Error('Unexpected request '+k);
  await r.fulfill({json:out});
 });
 async function waitText(selector,needle){await page.waitForFunction(([s,t])=>document.querySelector(s)?.textContent.includes(t),[selector,needle]);}
 try{
  await page.goto(site);const input=page.locator('#text'),pending=page.locator('article.pending');
  await input.fill('Пиши сцену');let sent=pauseSend();await page.locator('#send').click();await sent;
  assert.equal(sends.length,1);assert.equal(sends[0].stream,true);
  await waitText('article.pending p','Начало ответа.');assert.equal(await pending.count(),1);
  assert.equal(await pending.getAttribute('aria-live'),'off');assert(await pending.locator('small').isVisible());
  assert.equal((await pending.locator('small').textContent()),'Предварительный текст');
  await page.evaluate(()=>{window.originalPartial=document.querySelector('article.pending p').firstChild;
    window.readNode=document.querySelector('article.assistant p');});
  stage+=' И следующая строка.';await waitText('article.pending p','следующая строка');
  assert(await page.evaluate(()=>window.originalPartial===document.querySelector('article.pending p').firstChild));
  assert(await pending.locator('.bookPreview').count());
  const top=await page.locator('#scroll').evaluate(el=>{el.scrollTop=80;return el.scrollTop;});
  stage='Первый абзац.\nВторой абзац.\n<think>INTERNAL_TAG';
  await waitText('article.pending p','Второй абзац.');
  assert(!/DO_NOT_RENDER|PRIVATE_FIELD|INTERNAL_TAG/.test(await page.locator('#messages').textContent()));
  assert.equal(await page.locator('#scroll').evaluate(el=>el.scrollTop),top);
  assert(polls.every(p=>p.requestId===sends[0].requestId));release();
  await waitText('#notice','Ответ сохранён');
  assert.equal(await pending.count(),0);assert.equal(await page.locator('#scroll').evaluate(el=>el.scrollTop),top);
  assert(await page.evaluate(()=>window.readNode===document.querySelector('article.assistant p')));
  const prose=page.locator('article.assistant p').last();
  assert.equal(await prose.textContent(),long);assert.equal(await prose.getAttribute('class'),'bookProse');
  assert.equal(await prose.locator('.bookThought').count(),1);assert.equal(await prose.locator('.bookSpeech').count(),2);
  assert.equal(await prose.locator('em.stageAction').count(),1);
  await prose.evaluate(n=>{const r=document.createRange();r.selectNodeContents(n);let s=getSelection();s.removeAllRanges();s.addRange(r);});await page.keyboard.press('Control+c');
  assert.equal(nativeClipboardText(await page.evaluate(()=>navigator.clipboard.readText())),long);
  assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
  assert.equal(await page.evaluate(()=>bookLines('Код: `const s=1`\n'+('строка '.repeat(60))+'\n— Первая\n— Вторая',0)),null);
  const previous=polls.length;
  if(width<=780)await page.locator('#panel').click();await page.locator('#streamAnswer').uncheck();
  if(width<=780)await page.locator('#closeSide').click();
  await input.fill('Без потока');sent=pauseSend();await page.locator('#send').click();await sent;release();
  await waitText('#notice','Ответ сохранён');assert(!('stream' in sends[1]));assert.equal(polls.length,previous);
  if(width<=780)await page.locator('#panel').click();await page.locator('#streamAnswer').check();
  if(width<=780)await page.locator('#closeSide').click();
  mode='drop';stopPoll=true;await input.fill('Удержи черновик');sent=pauseSend();await page.locator('#send').click();await sent;
  await page.waitForTimeout(1250);assert.equal(polls.length,previous+1);release();
  await waitText('#notice','неизвестен');assert.equal(await input.inputValue(),'Удержи черновик');
  assert.equal(await pending.count(),0);assert.deepEqual(checks,[{requestId:sends[2].requestId}]);assert.equal(sends.length,3);
  assert.equal(stored.requestId,sends[2].requestId);hasStream=false;await page.reload();
  await waitText('#notice','неизвестен');assert(await page.locator('#streamOption').isHidden());assert.equal(sends.length,3);assert.deepEqual(errors,[]);
 }finally{release();await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try{for(const w of [320,390,1440])await smoke(browser,w);console.log('PASS 320/390/1440: one provisional article, redacted answer-only updates, stable scroll, book prose exact copy, stream-off fallback, lost reply recovery, no model call.');}
 finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
