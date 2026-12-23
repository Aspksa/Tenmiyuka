// Actual local database and HTTP/UI. Only the local clock is controlled.
// No Cloud.ru calls, no fabricated chat history or overwritten drafts.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys, pathlib, shutil, threading, time
from datetime import datetime
import main, storage, queen_letters, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
last=datetime.fromisoformat('2026-03-16T08:59:00+10:00')
def clock():
    global last
    try:last=datetime.fromisoformat((root/'clock').read_text('ascii'))
    except (OSError,ValueError):pass
    return last
queen_letters.local_now=clock
def forbidden(*args,**kwargs):
    (root/'cloud-called').write_text('unexpected',encoding='utf-8')
    raise AssertionError('No automatic cloud call')
cloudru.request=cloudru.complete=cloudru.complete_stream=forbidden
queen_letters.tick(main.DB)
def advance():
    while True:
        queen_letters.tick(main.DB)
        time.sleep(0.1)
threading.Thread(target=advance,daemon=True).start()
server=main.create_server();print(server.server_port,flush=True);server.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-post-'));
 async function start(){
   server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
   const [address]=await once(server.stdout,'data');return 'http://127.0.0.1:'+String(address).trim();
 }
 async function stop(){if(server){const exited=once(server,'exit');server.kill();await exited;server=null;}}
 try{
   await fs.writeFile(path.join(root,'clock'),'2026-03-16T08:59:00+10:00');
   let url=await start();
   browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
   const page=await browser.newPage({viewport:{width:390,height:820}});
   const errors=[];page.on('pageerror',e=>errors.push(String(e)));
   async function waitForPost(id){
     const deadline=Date.now()+15000;
     while(Date.now()<deadline){
       if(await page.evaluate(async(id)=>{await checkScheduledPost();return letterUnread===1&&postLatest===id;},id))return;
       await new Promise(resolve=>setTimeout(resolve,150));
     }
     throw Error('Scheduled letter not observed: '+id);
   }

   await page.goto(url);await page.waitForFunction(()=>state?.queenScheduledLetters===true&&draft&&!busy);
   await page.waitForFunction(()=>!postPollBusy&&document.querySelector('#queenSchedule').hidden===false);
   assert.equal(await page.locator('#lettersCount').isVisible(),false);
   await page.locator('#text').fill('Мой незавершённый разговор');
   await page.waitForFunction(()=>!dirty());
   await fs.writeFile(path.join(root,'clock'),'2026-03-16T09:00:00+10:00');
   await waitForPost(1);
   await page.getByRole('button',{name:'Открыть новое письмо по расписанию'}).click();
   const local=page.locator('#localLetterDialog');await local.waitFor();
   await page.waitForFunction(()=>document.querySelector('#localLetterDialog')?.innerText.includes('Доброе утро, хозяин!'));
   assert((await local.innerText()).includes('локальный шаблон'));
   assert.equal(await local.getAttribute('data-ink'),'gold');
   await local.getByRole('button',{name:'Добавить письмо в избранное'}).click();
   await local.getByRole('button',{name:'Убрать письмо из избранного'}).waitFor();
   await page.waitForFunction(()=>letterUnread===0);
   await page.keyboard.press('Escape');await local.waitFor({state:'detached'});
   assert.equal(await page.locator('#text').inputValue(),'Мой незавершённый разговор');
   assert.equal(await page.locator('#messages article').count(),0);
   await fs.writeFile(path.join(root,'clock'),'2026-03-16T17:00:00+10:00');
   await waitForPost(2);
   await page.locator('#lettersButton').click();
   await page.waitForFunction(()=>document.querySelector('#lettersDialog').open&&document.querySelectorAll('#lettersList [data-local-letter-id]').length===2);
   await page.locator('#lettersList [data-local-letter-id]').first().click();await local.waitFor();
   await page.waitForFunction(()=>document.querySelector('#localLetterDialog')?.innerText.includes('Добрый вечер, хозяин.'));
   assert.equal(await local.getAttribute('data-ink'),'silver');
   if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'queen-post-390.png')});
   for(const width of [320,390,800,1440]){
     await page.setViewportSize({width,height:820});
     assert(await local.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'mail width '+width);
   }
   await page.keyboard.press('Escape');await local.waitFor({state:'detached'});
   await page.locator('#lettersFilter').selectOption('favorites');
   await page.waitForFunction(()=>document.querySelectorAll('#lettersList [data-local-letter-id]').length===1);
   assert((await page.locator('#lettersList').innerText()).includes('Утреннее письмо'));
   await page.locator('#queenSchedule summary').click();
   assert(await page.locator('#queenMorning').isChecked());assert(await page.locator('#queenEvening').isChecked());
   await page.locator('#queenMorning').uncheck();
   await page.waitForFunction(()=>!postSettingsBusy&&document.querySelector('#queenScheduleStatus').textContent.includes('сохранено'));
   await page.locator('#closeLetters').click();
   await page.waitForFunction(()=>!busy&&!dirty());
   await stop();await fs.writeFile(path.join(root,'clock'),'2026-03-17T09:01:00+10:00');
   url=await start();await page.goto(url);
   await page.waitForFunction(()=>state?.queenScheduledLetters===true&&draft&&!busy&&!postPollBusy);
   await page.locator('#lettersButton').click();
   await page.waitForFunction(()=>document.querySelector('#lettersDialog').open&&document.querySelectorAll('#lettersList [data-local-letter-id]').length===2);
   await page.locator('#queenSchedule summary').click();
   assert.equal(await page.locator('#queenMorning').isChecked(),false);
   assert.equal(await page.locator('#queenEvening').isChecked(),true);
   assert.equal(await page.locator('#lettersCount').isVisible(),false);
   assert.equal(await page.locator('#text').inputValue(),'Мой незавершённый разговор');
   assert.equal(await page.locator('#messages article').count(),0);
   await assert.rejects(fs.access(path.join(root,'cloud-called')));
   assert.deepEqual(errors,[]);
   console.log('PASS 09:00/17:00, real local mailbox, notification, read/favorite, settings restart, no chat messages or Cloud.ru calls, 320/390/800/1440.');
 }finally{if(browser)await browser.close();await stop();await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
