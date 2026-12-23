// Real loopback server and SQLite; mock provider checks exact local preparation.
const {chromium}=require('playwright');const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const compare='Сравни А и Б. А: 800,50 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена.';
const update='Поправка: А — 1200 ₽';
const plan='Цель: написать главу. Уже сделано: есть завязка. Не хватает: название. Разбей на шаги.';
const fixture=`
import sys, shutil, pathlib, json
import main, storage, cloudru
from experience import Experience
from memory import Memory
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize();mem=Memory(main.DB);experience=Experience(main.DB)
for title,stamp in [('Парусник у маяка','2026-12-13T13:59:30.000+00:00'),('Парусник вернулся','2026-12-13T14:01:00.000+00:00')]:
    cid=main.DB.append_turn('',title,'Запись в журнале.','fake/model')
    with main.DB._write() as con:con.execute('UPDATE messages SET created_utc=? WHERE conversation_id=?',(stamp,cid))
for i in range(2):mem.save({'kind':'fact','text':'Книги о саде.'})
cid=''
for q in ('В нашей сцене королева решила действовать без плана, потому что она не хотела торопиться.','В этой сцене после её решения действовать без плана они пропустили деталь; поэтому она решила пересмотреть свой подход.'):
    cid=main.DB.append_turn(cid,q,'Хорошо.','fake/model')
    e,=experience.handle('experience-list',{'conversationId':cid})['entries'];experience.handle('experience-accept',{'experienceId':e['experienceId']})
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    raise AssertionError('No unmocked requests')
def answer(key,model,messages,emit=None):
    hint=messages[0]['content'];prompt=messages[-1]['content']
    assert 'Локальная сверка явно указанных данных' in hint
    if prompt.startswith('Сравни А и Б'):assert 'По цене выигрывает А' in hint and 'По сроку выигрывает Б' in hint
    elif prompt.startswith('Поправка:'):assert 'По цене выигрывает Б' in hint and 'Автор явно заменил ровно одно условие' in hint
    elif prompt.startswith('Цель:'):assert 'Не выдавай явно выполненную часть' in hint
    else:raise AssertionError(prompt)
    with (root/'calls').open('a',encoding='utf-8') as f:f.write('x')
    result='Проверочный ответ без дополнительных утверждений.'
    if emit:emit(result)
    return result
cloudru.request=cloud;cloudru.complete=answer;cloudru.complete_stream=answer
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-intellect-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});const [addr]=await once(server.stdout,'data');const site='http://127.0.0.1:'+String(addr).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const context=await browser.newContext({viewport:{width:390,height:820},timezoneId:'Asia/Vladivostok',reducedMotion:'reduce'});const page=await context.newPage();const errors=[];const routes=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/'))routes.push(r.url().split('/api/')[1]);});
 await page.goto(site);await page.locator('#messages article.assistant').last().waitFor();await page.waitForFunction(()=>!document.querySelector('#text').disabled);
 await page.locator('#historyButton').click();await page.locator('#historySearch').fill('с 2026-12-14 по 2026-12-14 парусник');await page.locator('.historyMatch').waitFor();assert.equal(await page.locator('.historyMatch').count(),1);assert.match(await page.locator('.historyMatch').textContent(),/Парусник вернулся/);
 await page.locator('#historySearch').fill('с 2026-12-15 по 2026-12-15 парусник');await page.waitForFunction(()=>document.querySelector('#historySearchStatus').textContent.includes('Это не доказывает'));assert.equal(await page.locator('.historyMatch').count(),0);await page.locator('#closeHistory').click();
 await page.locator('#panel').click();await page.locator('#memoryPanel > summary').click();await page.locator('#memoryGraph > summary').click();await page.locator('.memoryGraphNode').first().waitFor();assert.equal(await page.locator('#memoryGraph line[data-relation="decision-outcome"]').count(),1);assert.equal(await page.locator('#memoryGraph line[data-relation="exact-copy"]').count(),1);
 await page.getByText('Уточнения и совпадения',{exact:true}).click();assert(await page.getByText('Точное совпадение · 2 записи',{exact:true}).isVisible());assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});assert(!routes.includes('send'));
 await page.locator('#memoryPanel > summary').click();await page.locator('#remember').uncheck();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();await page.waitForFunction(()=>document.querySelector('#connection').textContent.includes('Подключено'));if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();
 await page.locator('#new').click();await page.waitForFunction(()=>current===''&&!busy);
 await page.locator('#panel').click();if(!await page.locator('#autoRecall').isVisible())await page.locator('#memoryPanel > summary').click();await page.locator('#autoRecall').uncheck();await page.locator('#closeSide').click();
 async function send(text,expected){const count=await page.locator('article.assistant').count();await page.locator('#text').fill(text);await page.locator('#send').click();await page.waitForFunction(n=>!busy&&document.querySelectorAll('article.assistant').length===n+1,count);const message=page.locator('article.assistant').last();assert.equal(await message.locator('p').textContent(),'Проверочный ответ без дополнительных утверждений.');assert.equal(await message.locator('.reasoningReceipt').isVisible(),false);await message.locator('.messageActions summary').click();assert.equal(await message.locator('.reasoningReceipt').textContent(),'Локальная подготовка: '+expected);assert(await message.locator('.reasoningReceipt').isVisible());await page.keyboard.press('Escape');}
 await send(compare,'сопоставление заданных критериев');await send(update,'уточнение исходных данных');await send(plan,'структурирование задачи');
 assert.equal((await fs.readFile(path.join(root,'calls'),'utf-8')).length,3);assert.equal(routes.filter(k=>k==='send').length,3);
 await page.reload();await page.locator('article.assistant').last().waitFor();assert.equal(await page.locator('.reasoningReceipt').count(),0);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);
 console.log('PASS actual local intelligence: timezone range, graph evidence and duplicates, three explicit checks, exact fresh-only receipt and one mocked provider call per send.');
 }finally{if(browser)await browser.close();if(server){const exit=once(server,'exit');server.kill();await exit;}await fs.rm(root,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exitCode=1;});
