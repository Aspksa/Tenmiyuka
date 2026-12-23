// Real local HTTP & SQLite: no Cloud.ru calls, no fixtures pretending history dates.
const {chromium}=require('playwright');const {spawn}=require('node:child_process');const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict');const {once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys, shutil, pathlib
import main, storage
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize();cid=''
for i in range(45):cid=main.DB.append_turn(cid,'Первая беседа '+str(i),'**Ответ** '+str(i)+'\\n\\n'+('Длинный текст с точкой и живым диалогом. '*40),'fake/model')
second=''
for i in range(5):second=main.DB.append_turn(second,'Вторая беседа '+str(i),'Ещё немного текста. '*20,'fake/model')
with main.DB._write() as con:
    con.execute("UPDATE messages SET created_utc=? WHERE id<=?",('2026-12-20T12:00:00+00:00',20))
    con.execute("UPDATE messages SET created_utc=? WHERE id>20 AND id<=90",('2026-12-21T12:00:00+00:00',))
    con.execute("UPDATE messages SET created_utc=? WHERE id>90",('2026-12-22T12:00:00+00:00',))
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-chat2-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});const [addr]=await once(server.stdout,'data');const site='http://127.0.0.1:'+String(addr).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const context=await browser.newContext({viewport:{width:390,height:820},timezoneId:'UTC',permissions:['clipboard-read','clipboard-write'],reducedMotion:'reduce'});
 const page=await context.newPage();const errors=[];const routes=[];page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>{if(r.url().includes('/api/'))routes.push(r.url().split('/api/')[1]);});
 await page.goto(site);await page.locator('#messages article.assistant').last().waitFor();await page.waitForFunction(()=>!document.querySelector('#text').disabled);
 const second=await page.evaluate(()=>current);assert(second);assert.equal(await page.locator('.chatDay').count(),1);assert.match(await page.locator('.chatDay').first().textContent(),/22 декабря 2026/);
 const menu=page.locator('article.assistant').last().locator('.messageActions');assert.equal(await menu.locator('.messageModel').isVisible(),false);await menu.locator('summary').click();assert.equal(await menu.locator('.messageModel').textContent(),'Модель: fake/model');assert(await menu.locator('.messageModel').isVisible());
 const raw=await page.locator('article.assistant').last().locator('p').textContent();await menu.locator('.messageCopy').click();assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),raw);await page.keyboard.press('Escape');assert.equal(await menu.getAttribute('open'),null);
 const input=page.locator('#text'),height=await input.evaluate(e=>e.getBoundingClientRect().height);
 await input.fill('Слово '.repeat(130));assert(await input.evaluate(e=>e.getBoundingClientRect().height)>height+25);assert(await input.evaluate(e=>e.getBoundingClientRect().height)<=231);await input.fill('');assert(await input.evaluate(e=>e.getBoundingClientRect().height)<=height+2);
 const open=async title=>{await page.locator('#historyButton').click();await page.locator('#threads button').filter({hasText:title}).click();await page.waitForFunction(t=>document.querySelector('#title').textContent.includes(t)&&!busy,title);};
 await open('Первая беседа 0');const first=await page.evaluate(()=>current);assert.notEqual(first,second);await page.locator('#olderPage').click();await page.waitForFunction(()=>document.querySelectorAll('#messages article').length===80);await page.locator('#olderPage').click();await page.waitForFunction(()=>document.querySelectorAll('#messages article').length===90);assert.equal(await page.locator('.chatDay').count(),2);
 assert.match(await page.locator('.chatDay').first().textContent(),/20 декабря 2026/);assert.match(await page.locator('.chatDay').last().textContent(),/21 декабря 2026/);
 await page.evaluate(()=>{const s=document.querySelector('#scroll'),target=document.querySelector('article[data-message-id="12"]');s.scrollTop+=target.getBoundingClientRect().top-s.getBoundingClientRect().top+70;});
 await page.waitForFunction(async()=>{const r=await request('chat-position-get',{id:current});return r.position?.messageId===12&&Math.abs(r.position.offset+70)<=2;});
 await open('Вторая беседа 0');assert.equal(await page.evaluate(()=>current),second);await open('Первая беседа 0');
 const restored=()=>page.evaluate(()=>{const t=document.querySelector('article[data-message-id="12"]'),s=document.querySelector('#scroll');return t?t.getBoundingClientRect().top-s.getBoundingClientRect().top:null;});
 assert(Math.abs((await restored())+70)<=3,'exact anchor offset after switching');
 await page.reload();await page.waitForFunction(()=>current!==''&&document.querySelector('article[data-message-id="12"]')&&!busy);assert(Math.abs((await restored())+70)<=3,'exact anchor offset after reload');
 await page.locator('#jumpLatest').click();await page.waitForFunction(()=>!busy&&document.querySelector('article[data-message-id="90"]')&&!document.querySelector('#newerPage').offsetWidth);await page.waitForFunction(async()=>{const r=await request('chat-position-get',{id:current});return r.position?.latest===true;});
 for(const width of [320,390,800,1440]){await page.setViewportSize({width,height:820});const assistant=page.locator('article.assistant').last();await assistant.locator('.messageActions summary').click();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert(await assistant.locator('.messageModel').isVisible());await page.keyboard.press('Escape');if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'chat-two-'+width+'.png')});}
 assert(!routes.includes('send'));assert.deepEqual(errors,[]);console.log('PASS chat 2.0 real DB: persisted cursor, dated messages, discrete copy/model disclosure, soft-wrap composer, responsive layouts.');
 }finally{if(browser)await browser.close();if(server){const exit=once(server,'exit');server.kill();await exit;}await fs.rm(root,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exitCode=1;});
