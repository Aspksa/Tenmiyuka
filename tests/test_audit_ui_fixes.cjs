// Real local HTTP + SQLite and disposable synthetic data; no external model.
const {chromium}=require('playwright');const {spawn}=require('node:child_process');const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict');const {once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys, shutil, pathlib
import main, storage, cloudru
from memory import Memory
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize();mem=Memory(main.DB);cid=''
for i in range(50):cid=main.DB.append_turn(cid,'Вопрос '+str(i),'**Итог**\\n- Ответ '+str(i),'fake/model')
for i in range(30):mem.save({'kind':'fact','text':'Проверочная запись '+str(i)})
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    return {'choices':[{'finish_reason':'stop','message':{'content':'**Итог**\\n- Новый ответ'}}]}
cloudru.request=cloud
cloudru.complete_stream=lambda key,model,messages,emit:(emit('Новый ответ') or '**Итог**\\n- Новый ответ')
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser,release;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-audit-ui-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});const [addr]=await once(server.stdout,'data');const site='http://127.0.0.1:'+String(addr).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820}});const requests=[];const errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url().split('/api/')[1]);});
 await page.goto(site);await page.locator('#messages article.assistant').last().waitFor();await page.waitForFunction(()=>document.querySelectorAll('#messages article').length===40);
 assert.equal(await page.locator('#messages article').count(),40);assert(await page.locator('#olderPage').isVisible());assert.equal(await page.locator('#messages article.assistant p strong').last().textContent(),'Итог');assert((await page.locator('#messages article.assistant p').last().textContent()).includes('**Итог**'));assert.equal(await page.locator('#messages article.assistant p').last().evaluate(e=>{const r=document.createRange();r.selectNodeContents(e);const sel=getSelection();sel.removeAllRanges();sel.addRange(r);const value=sel.toString();sel.removeAllRanges();return value;}),'**Итог**\n- Ответ 49');
 await page.locator('#olderPage').click();await page.waitForFunction(()=>document.querySelectorAll('#messages article').length===80);assert.equal(await page.locator('#messages article').count(),80);
 await page.locator('#panel').click();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();await page.waitForFunction(()=>document.querySelector('#connection').textContent.includes('Подключено'));if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();assert.equal(await page.locator('#activeModel').getAttribute('title'),'fake/model');assert.equal(await page.locator('#setup svg').count(),1);
 await page.locator('#text').fill('Новый вопрос');const histories=requests.filter(k=>k==='history').length;await page.locator('#send').click();await page.getByText('Новый ответ',{exact:false}).last().waitFor();await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
 assert.equal(requests.filter(k=>k==='history').length,histories,'fresh completion must not reload history');assert.equal(await page.locator('#messages article').count(),82);
 // Actual paginated memory; disappearance in another tab must remove selection.
 await page.locator('#panel').click();await page.locator('#memoryPanel > summary').click();await page.locator('.memoryRecord').first().waitFor();assert.equal(await page.locator('.memoryRecord').count(),25);await page.getByRole('button',{name:'Показать ещё',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.memoryRecord').length===30);assert.equal(await page.locator('.memoryRecord').count(),30);
 const first=page.locator('.memoryRecord input').first();await first.check();const ref=await page.evaluate(()=>window.TenMemory.payload().memory[0]);await page.evaluate(ref=>request('memory-revoke',ref),ref);await page.evaluate(()=>window.TenMemory.refresh());assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
 // Chart fixture tied to source #2 of the real DB, local source navigation only.
 const cid=await page.evaluate(()=>current);const day='2026-12-23',observed={day,turns:1,applications:0,success:0,failure:0,liked:0,disliked:0,sources:[{metric:'turns',conversationId:cid,messageId:2,answerId:2}]};
 const totals={turns:1,applications:0,success:0,failure:0,liked:0,disliked:0};const periods=Array.from({length:15},(_,i)=>({model:'model/'+i,days:7,series:[observed],current:totals,previous:totals,currentFrom:'2026-12-17',through:day}));periods.push(...periods.map(r=>({...r,days:30,currentFrom:'2026-11-24'})));
 await page.route('**/api/memory-ledger',r=>r.fulfill({json:{entries:[],evolution:{patterns:[],trials:[],branches:{character:0,wisdom:0,understanding:0,humor:0},profile:{facets:[]},timeline:{periods,pendingOutcomes:[],durability:[],history:[],nextSteps:[]},localChecks:{checks:[]}},lessonTrials:{entries:[]}}}));
 await page.locator('#openGrowth').click();await page.getByText('Дерево развития',{exact:true}).waitFor();await page.getByText('Подробнее о развитии',{exact:true}).click();await page.getByText('Рост за неделю и месяц',{exact:true}).click();assert.equal(await page.getByLabel('Модель графика').locator('option').count(),15);await page.getByLabel('Показатель графика').selectOption('turns');const plot=page.getByRole('slider');await plot.press('End');const link=page.getByRole('button',{name:'Обмены: сообщение №2'});await link.waitFor();await page.evaluate(()=>window.TenMemory.refresh());assert(await link.isVisible());assert(await plot.evaluate(e=>document.activeElement===e));
 await link.click();await page.waitForFunction(()=>document.activeElement?.dataset?.messageId==='2');assert(await page.locator('#newerPage').isVisible());assert.equal(await page.locator('#messages article[data-message-id="2"]').count(),1);await page.locator('#newerPage').click();await page.waitForFunction(()=>document.querySelectorAll('#messages article').length>40);
 // Create a second synthetic conversation, and hold the next committed reply
 // in transit so the same tab can remove only the unrelated conversation/key.
 const original=await page.evaluate(()=>current);await page.locator('#new').click();await page.locator('#text').fill('Отдельный диалог');await page.locator('#send').click();await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));const second=await page.evaluate(()=>current);assert.notEqual(original,second);
 await page.locator('#historyButton').click();await page.locator('#threads button').filter({hasText:'Вопрос 0'}).click();await page.waitForFunction(id=>current===id,original);
 const paused=new Promise(r=>release=r);let received=false;await page.route('**/api/send',async route=>{const response=await route.fetch();received=true;await paused;await route.fulfill({response});});
 await page.locator('#text').fill('Последняя проверка');await page.locator('#send').click();for(let n=0;n<500&&!received;n++)await new Promise(r=>setTimeout(r,20));assert(received,'the in-flight response was held');
 await page.locator('#historyButton').click();const other=page.locator('#threads .row').filter({hasText:'Отдельный диалог'});assert(await other.getByRole('button',{name:'Удалить'}).isEnabled());assert(await page.locator('#threads .row').filter({hasText:'Вопрос 0'}).getByRole('button',{name:'Удалить'}).isDisabled());await other.getByRole('button',{name:'Удалить'}).click();await page.waitForFunction(id=>!state.chats.some(c=>c.id===id),second);
 await page.locator('#panel').click();await page.locator('#forget').click();await page.waitForFunction(()=>state.key==='none');if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();release();await page.waitForFunction(()=>!busy);assert.equal(await page.evaluate(()=>current),original);assert.equal(await page.evaluate(()=>state.key),'none');
 assert.deepEqual(errors,[]);console.log('PASS audit UI: bounded/incremental history, source focus, memory pages/revoked selection, 15 models, graph refresh and literal-safe Markdown');
 }finally{if(release)release();if(browser)await browser.close();if(server){const exit=once(server,'exit');server.kill();await exit;}await fs.rm(root,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exitCode=1;});
