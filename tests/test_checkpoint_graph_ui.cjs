// Real Chromium with local-only API fixtures; no model, token, or network.
const {chromium}=require('playwright');const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62144',web=path.join(__dirname,'..','web'),cid='a'.repeat(32);
const checkpoint={conversationId:cid,firstMessageId:1,lastMessageId:2025,version:21,digest:'d'.repeat(64),text:'Контрольная точка художественной сцены.\nМесто: сад.\nКлюч у Тэнмиюки. <img src=bad>'};
const one={memoryId:'b'.repeat(32),version:1,kind:'fact',text:'Завод и машина <img src=bad>',sourceTitle:'Дневник',importance:'important',status:'current',updatedAt:'2026-12-23T01:00:00Z',sourceId:cid,messageId:1,sourceCount:2};
const two={memoryId:'c'.repeat(32),version:2,kind:'lesson',text:'Обсудили ремонт автомобиля',sourceTitle:'Дневник',importance:'ordinary',status:'closed',updatedAt:'2026-12-22T01:00:00Z',sourceId:cid,messageId:2,sourceCount:1};
async function test(browser,width){
 const context=await browser.newContext({viewport:{width,height:820}});let sent=[], stored={id:cid,rev:0,text:'',requestId:'',sentText:''};
 try{
 const page=await context.newPage(),errors=[],calls=[],replies=[{role:'user',content:'Сцена: сад.'},{role:'assistant',content:'*Стою у двери.*'}];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
 await page.route('**/*',async r=>{
   const u=new URL(r.request().url());assert.equal(u.origin,site);const k=u.pathname;
   if(['/','/chat.js','/memory.js','/style.css'].includes(k)){const file=k==='/'?'index.html':k.slice(1);return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});}
   if(k==='/favicon.ico')return r.fulfill({status:204});const b=r.request().postDataJSON();calls.push(k);let result;
   switch(k){
    case '/health':result={database:{status:'ready'},instance:'graph-fixture'};break;
    case '/api/state':result={safe:false,offline:false,key:'session',windows:true,checkpoints:true,semantic:{state:'ready',label:'Локальный смысловой поиск готов'},files:[],chats:[{id:cid,title:'Дневник'}]};break;
    case '/api/models':result={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};break;
    case '/api/history':result={messages:replies};break;
    case '/api/draft-get':result={draft:stored};break;
    case '/api/draft-save':stored={...b,rev:stored.rev+1};result={draft:stored};break;
    case '/api/memory-search':result={entries:[one,two]};break;
    case '/api/experience-list':result={entries:[],more:false};break;
    case '/api/memory-graph':result={nodes:[one,two],edges:[{source:one.memoryId,target:two.memoryId,reason:'Явное решение и его последствие',kind:'decision-outcome'}],conflicts:[{memoryId:one.memoryId,version:1,experienceId:'d'.repeat(32),current:'Действующая запись',proposed:'Авторская поправка <img src=bad>',sourceId:cid,messageId:3}],duplicates:[{memoryIds:[one.memoryId,two.memoryId],count:2}],more:false};break;
    case '/api/scene-checkpoint':assert.equal(b.id,cid);result={checkpoint};break;
    case '/api/recall-preview':result={memories:[],turns:[],...(b.text==='Продолжи сцену'?{checkpoint}:{})};break;
    case '/api/send':sent.push(b);replies.push({role:'user',content:b.text},{role:'assistant',content:'Продолжение сцены.'});result={id:cid,answer:'Продолжение сцены.',chats:[{id:cid,title:'Дневник'}]};break;
    default:throw Error(k);
   }
   return r.fulfill({json:result});
 });
 await page.goto(site);await page.locator('article.assistant').waitFor();
 if(width<=780)await page.locator('#panel').click();
 await page.locator('#memoryPanel > summary').click();await page.getByText('Локальный смысловой поиск готов',{exact:true}).waitFor();
 assert(!calls.includes('/api/memory-graph'));assert(!calls.includes('/api/scene-checkpoint'));
 await page.locator('#memoryGraph > summary').click();await page.locator('.memoryGraphNode').first().waitFor();
 assert.equal(await page.locator('.memoryGraphNode').count(),2);assert.equal(await page.locator('#memoryGraph line').count(),1);
 await page.locator('.memoryGraphNode').first().focus();await page.keyboard.press('Enter');
 assert((await page.locator('.graphDetail').textContent()).includes(one.text));assert.equal(await page.locator('#memoryGraph line').getAttribute('data-relation'),'decision-outcome');
 assert(await page.locator('.graphDetail').getByText('Дословных совпадений в проверенной выборке: 2',{exact:true}).isVisible());assert(await page.locator('.graphDetail').getByRole('button',{name:'К сообщению №1',exact:true}).isVisible());
 await page.getByText('Уточнения и совпадения',{exact:true}).click();assert(await page.getByText('Авторская поправка <img src=bad>',{exact:true}).isVisible());assert(await page.getByText('Точное совпадение · 2 записи',{exact:true}).isVisible());assert.equal(await page.locator('.graphEvidence img').count(),0);
 assert(await page.getByRole('button',{name:'К поправке №3'}).isVisible());
 assert.equal(await page.locator('.graphDetail img').count(),0);assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
 await page.locator('#sceneCheckpoint > summary').click();await page.getByText(checkpoint.text,{exact:true}).waitFor();assert.equal(await page.locator('.checkpointText img').count(),0);
 if(width<=780)await page.locator('#closeSide').click();
 await page.locator('#text').fill('Продолжи сцену');await page.locator('#send').click();await page.locator('#recallDialog').waitFor();
 assert((await page.locator('#recallProof').textContent()).includes(checkpoint.text));assert.equal(await page.locator('#recallProof img').count(),0);
 await page.getByRole('button',{name:'Отмена',exact:true}).click();assert.equal(sent.length,0);assert.equal(await page.locator('#text').inputValue(),'Продолжи сцену');
 await page.locator('#send').click();await page.locator('#recallDialog').waitFor();await page.getByRole('button',{name:'Отправить',exact:true}).last().click();
 await page.waitForFunction(()=>document.querySelector('#messages').textContent.includes('Продолжение сцены.'));
 assert.equal(sent.length,1);const {text,...ref}=checkpoint;assert.deepEqual(sent[0].checkpoint,ref);assert.equal(sent[0].checkpointConfirmed,true);assert(!('memory' in sent[0]));
 assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [390,1440])await test(browser,width);console.log('PASS 390/1440: local graph/scene checkpoint, no auto attachment, exact consent and cancellation.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
