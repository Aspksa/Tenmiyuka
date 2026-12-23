// Real local HTTP & SQLite: authored scene boundaries only, exact text retained.
const {chromium}=require('playwright');const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const normalize=text=>process.platform==='win32'?text.replace(/\r\n/g,'\n'):text;
const turns=[
 ['Сцена: в саду.\nВремя сцены: вечер','Королева остановилась у фонаря.\n\n— Ты слышишь музыку?\nПро себя: «Как тихо».\n*Она поправила плащ.*'],
 ['Важный момент: она нашла перчатку','Она наклонилась.\n\nВажный момент: перчатка была на скамье.\n\n— Я узнала эту вещь.'],
 ['Воспоминание: о старом саде','Когда-то сад был совсем другим.\n\nНесколько мгновений спустя.\n\n— Мне показали эту аллею.'],
 ['Дальше','Королева остановилась между деревьями.\n\n— Здесь был фонтан.'],
 ['Возвращаемся в настоящее','Она снова смотрела на фонарь. — Вот и вечер.'],
 ['Заверши сцену','Она улыбнулась.\n\n— Пойдём домой.'],
 ['Объясни что значит фраза «Важный момент»','Важный момент: это обычная фраза, не сцена.'],
 ['Проверь код','**Готово**\n- Воспоминание: так называется тест.'],
 ['Сцена: в библиотеке','Она открыла книгу.\n\n— Вечер только начался.'],
 ['Дальше','Она перевернула страницу.\n\n— Слушай.'],
 ['Заверши сцену','Я не могу завершить эту сцену.']
];
const fixture=`
import sys, shutil, pathlib, os, json
import main, storage, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
def forbidden(*a,**kw): raise AssertionError('No provider call in scene test')
cloudru.request=forbidden;cloudru.complete=forbidden;cloudru.complete_stream=forbidden
os.environ['TENMIYUKA_OFFLINE']='1'
cid=''
for user,answer in json.loads(sys.argv[2]):cid=main.DB.append_turn(cid,user,answer,'fake/model')
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
async function check(browser,url,width){const context=await browser.newContext({viewport:{width,height:820},reducedMotion:'reduce',permissions:['clipboard-read','clipboard-write']});try{
 const page=await context.newPage();const calls=[],errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>{if(r.url().includes('/api/'))calls.push(r.url().split('/api/')[1]);});
 await page.goto(url);await page.locator('#messages article.assistant').last().waitFor();await page.waitForFunction(()=>!document.querySelector('#text').disabled);
 const a=id=>page.locator(`article.assistant[data-message-id="${id}"]`);
 assert.equal(await a(2).locator('.sceneDivider').getAttribute('data-label'),'Сад · Вечер');assert(await a(2).evaluate(e=>e.classList.contains('sceneMessage')));
 assert.equal(await a(2).locator('.bookSpeech').count(),1);assert.equal(await a(2).locator('.bookThought').textContent(),'«Как тихо»');assert.equal(await a(2).locator('.stageAction').textContent(),'Она поправила плащ.');
 assert.equal(await a(4).locator('p.sceneFocus .sceneFocus').textContent(),'Важный момент: перчатка была на скамье.');
 assert.equal(await a(6).locator('.sceneFrame').textContent(),'Воспоминание · внутри истории');assert(await a(6).evaluate(e=>e.classList.contains('sceneFlashback')));assert(await a(8).evaluate(e=>e.classList.contains('sceneFlashback')));assert.equal(await a(6).locator('.bookCut').textContent(),'Несколько мгновений спустя.');
 assert.equal(await a(10).locator('.sceneFrame').textContent(),'Возвращение в настоящее');assert.equal(await a(10).locator('.sceneDivider').getAttribute('data-label'),'Сад · Вечер');assert(!(await a(10).evaluate(e=>e.classList.contains('sceneFlashback'))));
 assert(!(await a(14).evaluate(e=>e.classList.contains('sceneMessage'))));
 assert(await page.evaluate(()=>readingScene('Продолжи в том же настроении.',{active:true,flashback:true}).flashback===true));
 assert(await page.evaluate(()=>!readingScene('Воспоминание: это правда?',{active:true}).flashback));assert.equal(await a(14).locator('.sceneFocus').count(),0);assert(!(await a(16).evaluate(e=>e.classList.contains('sceneMessage'))));
 assert.equal(await page.locator('.sceneFoldToggle').count(),1,'one author-closed scene; unfinished scene remains unfolded');
 for(let i=0;i<turns.length;i++)assert.equal(await a((i+1)*2).locator('p').textContent(),turns[i][1]);
 await a(4).locator('p').evaluate(p=>{const r=document.createRange();r.selectNodeContents(p);getSelection().removeAllRanges();getSelection().addRange(r);});await page.keyboard.press('Control+c');assert.equal(normalize(await page.evaluate(()=>navigator.clipboard.readText())),turns[1][1]);
 await a(2).getByRole('button',{name:'Свернуть сцену'}).click();assert.equal(await a(2).locator('p').isVisible(),false);assert(await a(2).locator('.sceneFoldPreview').isVisible());assert.match(await a(2).locator('.sceneFoldPreview').textContent(),/6 ответов/);
 for(const id of [4,6,8,10,12])assert.equal(await a(id).isVisible(),false);assert(await a(14).isVisible());assert(await a(20).isVisible());
 if(process.env.TEN_TEST_SCREENSHOT_DIR){await a(2).evaluate(e=>e.scrollIntoView({block:'start'}));await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'fold-'+width+'.png')});}
 // Exact source links reveal a folded member without deleting any messages.
 const cid=await page.evaluate(()=>current);await page.evaluate(([cid,id])=>window.TenChat.openSource(cid,id),[cid,8]);await page.waitForFunction(()=>document.activeElement?.dataset?.messageId==='8');assert(await a(8).isVisible());assert(await a(2).locator('p').isVisible());
 await a(2).getByRole('button',{name:'Свернуть сцену'}).click();await a(2).getByRole('button',{name:'Развернуть сцену'}).click();assert(await a(12).isVisible());assert.equal(await a(12).locator('p').textContent(),turns[5][1]);
 if(process.env.TEN_TEST_SCREENSHOT_DIR){await a(4).evaluate(e=>e.scrollIntoView({block:'start'}));await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'scene-'+width+'.png')});}
 assert.equal(await page.locator('#messages article').count(),22);assert(await a(22).isVisible());assert.equal(await page.locator('.sceneFoldToggle').count(),1);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.equal(await page.locator('.sceneArrival').count(),0);assert(!calls.includes('send'));assert.deepEqual(errors,[]);
 }finally{await context.close();}}
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-living-scene-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root,JSON.stringify(turns)],{cwd:dir,stdio:['ignore','pipe','inherit']});const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 for(const width of [320,390,1440])await check(browser,url,width);
 console.log('PASS scene design 320/390/1440: author focus/flashbacks/return, distinct scene and work, exact copy, fold/reveal and source navigation, no provider call.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exitCode=1;});
