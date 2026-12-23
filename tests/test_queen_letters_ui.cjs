// Actual local server and SQLite; only provider is stubbed. No external API.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const PERSONAL='Хозяин,\n\nСегодня прекрасный вечер у озера.\n\nТэнмиюка.';
const OFFICIAL='Уважаемые члены совета,\n\nПредлагаю обсудить положение дворцовой библиотеки.\n\nТэнмиюка.';
const fixture=`
import sys, shutil, pathlib
import main, storage, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    raise AssertionError('No non-stream duplicate call')
def answer(key,model,messages,emit):
    with (root/'calls').open('a') as f:f.write('x')
    text=messages[-1]['content'].lower()
    value='Уважаемые члены совета,\\n\\nПредлагаю обсудить положение дворцовой библиотеки.\\n\\nТэнмиюка.' if 'официальное письмо' in text else ('Хозяин,\\n\\nСегодня прекрасный вечер у озера.\\n\\nТэнмиюка.' if 'личное письмо' in text else 'Обыкновенный ответ.')
    emit(value)
    return value
cloudru.request=cloud;cloudru.complete_stream=answer
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-letters-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820}});const errors=[],requests=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url().split('/api/')[1]);});
 await page.goto(url);await page.locator('#lettersButton').waitFor();
 assert.equal(await page.locator('#lettersCount').isVisible(),false);
 await page.locator('#panel').click();await page.locator('#remember').uncheck();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent.includes('Подключено'));if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();
 async function send(text){await page.locator('#text').fill(text);await page.locator('#send').click();await page.waitForFunction(()=>!busy);}
 await send('Напиши мне личное письмо Тэнмиюки');
 const personal=page.locator('article.assistant[data-message-id="2"]');
 await personal.locator('.letterCover').waitFor();
 assert.equal(await personal.locator('.letterOpen').getAttribute('aria-expanded'),'false');assert.equal(await personal.locator('p').isVisible(),false);
 assert.equal(await page.locator('#lettersCount').textContent(),'1');
 assert((await page.locator('#notice').textContent()).includes('Получено письмо'));
 assert.equal(await page.locator('.letterCover').count(),1);assert.equal(await personal.locator('.sceneBookmark').count(),0);
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'letter-sealed-390.png')});
 await personal.getByRole('button',{name:'Открыть письмо от Тэнмиюки'}).click();await personal.locator('p').waitFor();
 assert.equal(await personal.locator('p').textContent(),PERSONAL);assert.equal(await page.locator('#lettersCount').isVisible(),false);assert.equal(await page.locator('#notice').isVisible(),false);
 assert.equal(await personal.locator('p').evaluate(e=>{const r=document.createRange();r.selectNodeContents(e);const sel=getSelection();sel.removeAllRanges();sel.addRange(r);const value=sel.toString();sel.removeAllRanges();return value;}),PERSONAL);
 await personal.getByRole('button',{name:'Добавить письмо в избранное'}).click();await personal.getByRole('button',{name:'Убрать письмо из избранного'}).waitFor();
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'letter-open-390.png')});
 // Letter opening/archiving never replays the provider, even after reload.
 await page.reload();await personal.getByRole('button',{name:'Убрать письмо из избранного'}).waitFor();await page.waitForFunction(()=>!busy&&connected);
 assert.equal(await personal.locator('p').textContent(),PERSONAL);assert.equal(await fs.readFile(path.join(root,'calls'),'utf8'),'x');
 await send('Напиши официальное письмо от королевы');
 const official=page.locator('article.assistant[data-message-id="4"]');await official.locator('.letterCover').waitFor();
 assert.equal(await official.locator('.letterCover').getAttribute('data-kind'),'official');assert.equal(await personal.locator('.letterCover').getAttribute('data-kind'),'personal');
 assert.notEqual(await official.locator('.letterSeal').evaluate(e=>getComputedStyle(e).backgroundImage),await personal.locator('.letterSeal').evaluate(e=>getComputedStyle(e).backgroundImage));
 assert.equal(await page.locator('#lettersCount').textContent(),'1');assert(await official.locator('p').isHidden());
 await page.locator('#lettersButton').click();await page.locator('#lettersList .mailRow').first().waitFor();
 assert.equal(await page.locator('#lettersList .mailRow').count(),2);assert.equal(await page.locator('#lettersList .mailUnread').count(),1);
 await page.locator('#lettersFilter').selectOption('favorites');await page.waitForFunction(()=>document.querySelectorAll('#lettersList .mailRow').length===1);
 assert((await page.locator('#lettersList .mailRow').innerText()).includes('Личное письмо'));
 await page.locator('#lettersFilter').selectOption('all');await page.waitForFunction(()=>document.querySelectorAll('#lettersList .mailRow').length===2);
 await page.locator('#lettersList .mailUnread').click();await page.waitForFunction(()=>document.activeElement?.dataset?.messageId==='4');
 // Opening the source focuses the article first; wait for its separate durable read acknowledgement.
 await official.locator('p').waitFor({state:'visible'});
 assert.equal(await official.locator('p').textContent(),OFFICIAL);assert(await official.locator('p').isVisible());assert.equal(await page.locator('#lettersCount').isVisible(),false);
 assert.equal(await fs.readFile(path.join(root,'calls'),'utf8'),'xx');
 await send('Объясни задачу');assert.equal(await page.locator('.letterCover').count(),2);assert.equal(await fs.readFile(path.join(root,'calls'),'utf8'),'xxx');
 for(const width of [320,390,800,1440]){
   await page.setViewportSize({width,height:820});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'no horizontal overflow at '+width);
   assert(await page.locator('#lettersButton').isVisible());assert.equal(await official.locator('p').textContent(),OFFICIAL);
 }
 assert.equal(requests.filter(r=>r==='send').length,3);assert.deepEqual(errors,[]);
 console.log('PASS 320/390/800/1440: sealed letter, unread indicator, exact open/selection, favorite/archive, reload, ordinary text, no duplicate provider call.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
