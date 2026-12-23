// Real local HTTP + SQLite and disposable fictional scenes. No model or network API.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys, shutil, pathlib, os
import main, storage, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
def forbidden(*a,**kw): raise AssertionError('No provider call in reader test')
cloudru.request=forbidden;cloudru.complete=forbidden;cloudru.complete_stream=forbidden
os.environ['TENMIYUKA_OFFLINE']='1'
text='Королева остановилась у фонаря. Ветер качнул ветви.\\n\\n— Слышишь музыку?\\nПро себя: «Как тихо в саду».\\n\\n'+'Она посмотрела на тропинку, на траву под ногами, на старые стены.\\n\\n'*36
cid=main.DB.append_turn('', 'Сцена: в саду.\\nВремя сцены: вечер',text,'fake/model')
main.DB.append_turn(cid,'В нашей сцене напиши письмо.', 'Хозяин,\\n\\nСегодня фонари особенно красивы.\\n\\nТэнмиюка.','fake/model')
main.DB.append_turn(cid,'Стоп. Проверь код','**Готово**\\n- Проверка завершена.','fake/model')
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
async function check(browser,url,width){
 const context=await browser.newContext({viewport:{width,height:820},reducedMotion:'reduce'});const requests=[],errors=[];
 try{
  const page=await context.newPage();page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url().split('/api/')[1]);});
  await page.goto(url);await page.locator('#messages article.assistant').last().waitFor();
  const scene=page.locator('article.assistant[data-message-id="2"]'),letter=page.locator('article.assistant[data-message-id="4"]'),work=page.locator('article.assistant[data-message-id="6"]');
  assert.equal(await scene.locator('.sceneDivider').getAttribute('data-label'),'Сад · Вечер');
  assert.equal(await scene.locator('.bookThought').textContent(),'«Как тихо в саду»');
  assert.equal(await letter.locator('.bookLetter').count(),1);
  assert.equal(await letter.locator('p').textContent(),'Хозяин,\n\nСегодня фонари особенно красивы.\n\nТэнмиюка.');
  assert.equal(await work.locator('.bookProse,.bookDocument,.sceneBookmark').count(),0);
  assert.equal(await scene.locator('.sceneBookmark').count(),1);
  assert.equal(await page.locator('.sceneArrival').count(),0);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  // The reader is opt-in. Preserve one actual visible article across reflow
  // and a local preference across page reload (not localStorage or Cloud.ru).
  await page.evaluate(()=>{const s=document.querySelector('#scroll'),el=document.querySelector('article[data-message-id="2"]');s.scrollTop+=el.getBoundingClientRect().top-s.getBoundingClientRect().top+160;});
  const first=await page.evaluate(()=>[...document.querySelector('#messages').children].find(el=>el.getBoundingClientRect().bottom>document.querySelector('#scroll').getBoundingClientRect().top)?.dataset.messageId);
  await page.getByRole('button',{name:'Режим чтения',exact:true}).click();
  await page.waitForFunction(()=>document.body.classList.contains('readerMode'));
  assert.equal(await page.locator('#sendForm').isVisible(),false);assert.equal(await page.locator('#side').isVisible(),false);
  if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'queen-reader-'+width+'.png')});
  assert.equal(await page.evaluate(()=>[...document.querySelector('#messages').children].find(el=>el.getBoundingClientRect().bottom>document.querySelector('#scroll').getBoundingClientRect().top)?.dataset.messageId),first);
  await scene.getByRole('button',{name:'Добавить сцену в закладки'}).click();await scene.getByRole('button',{name:'Убрать сцену из закладок'}).waitFor();
  await page.reload();await page.waitForFunction(()=>document.body.classList.contains('readerMode'));
  await scene.getByRole('button',{name:'Убрать сцену из закладок'}).waitFor();
  await page.getByRole('button',{name:'Выйти из режима чтения'}).click();await page.waitForFunction(()=>!document.body.classList.contains('readerMode'));
  assert(await page.locator('#sendForm').isVisible());
  await page.locator('#historyButton').click();await page.locator('#sceneMarks > summary').click();await page.locator('.sceneMarkRow').waitFor();
  assert.equal(await page.locator('.sceneMarkRow').count(),1);
  await page.locator('.sceneMarkRow').click();
  await page.waitForFunction(()=>document.activeElement?.dataset?.messageId==='2');
  await scene.getByRole('button',{name:'Убрать сцену из закладок'}).click();await scene.getByRole('button',{name:'Добавить сцену в закладки'}).waitFor();
  await page.locator('#historyButton').click();await page.locator('#sceneMarks > summary').click();await page.getByText('Пока нет избранных сцен.',{exact:true}).waitFor();await page.locator('#closeHistory').click();
  assert(!requests.includes('send'));assert(!requests.includes('connect'));assert.deepEqual(errors,[]);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }finally{await context.close();}
}
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-reader-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 for(const width of [320,390,1440])await check(browser,url,width);
 console.log('PASS 320/390/1440: author location/time, exact prose/letter, local pin/unpin and exact bookmark jump, persisted reader and anchor, no model call.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
