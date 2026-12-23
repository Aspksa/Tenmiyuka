// Actual local server + SQLite and disposable synthetic correspondence.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const PERSONAL='Хозяин,\n\nСегодня прекрасный вечер у озера.\n\nТэнмиюка.';
const REPLY='Хозяин,\n\nСпасибо за твои слова о вечернем озере.\n\nТэнмиюка.';
const PREFIX='Ответь на письмо Тэнмиюки №2:\n';
const fixture=`
import sys, shutil, pathlib
import main, storage, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
personal='Хозяин,\\n\\nСегодня прекрасный вечер у озера.\\n\\nТэнмиюка.'
reply='Хозяин,\\n\\nСпасибо за твои слова о вечернем озере.\\n\\nТэнмиюка.'
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    raise AssertionError('No duplicate non-stream call')
def answer(key,model,messages,emit):
    with (root/'calls').open('a') as f:f.write('x')
    text=messages[-1]['content']
    if 'Ответь на письмо Тэнмиюки №2:' in text:
        assert len(messages)==2 and personal in text and 'Спасибо за письмо.' in text
        value=reply
    else:value=personal
    emit(value)
    return value
cloudru.request=cloud;cloudru.complete_stream=answer
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-correspondence-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820},reducedMotion:'reduce'});const errors=[],requests=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url().split('/api/')[1]);});
 await page.goto(url);await page.locator('#lettersButton').waitFor();
 await page.locator('#panel').click();await page.locator('#remember').uncheck();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent.includes('Подключено'));if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();
 const input=page.locator('#text');
 await input.fill('Напиши мне личное письмо Тэнмиюки');await page.locator('#send').click();await page.waitForFunction(()=>!busy);
 const first=page.locator('article.assistant[data-message-id="2"]');await first.locator('.letterCover').waitFor();
 assert.equal(await first.locator('.letterCover').getAttribute('data-kind'),'personal');
 assert.equal(await first.locator('.letterSeal use').getAttribute('href'),'#fox');
 assert.equal(await first.locator('.letterHeading').textContent(),'Сегодня прекрасный вечер у озера');
 assert(await first.locator('.letterSub').textContent()!=='Новое · Открыть');
 assert.equal(await first.locator('p').isVisible(),false);assert.equal(await page.locator('#lettersCount').textContent(),'1');
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'royal-seal-390.png')});
 await page.getByRole('button',{name:'Открыть новое письмо'}).click();await first.locator('p').waitFor({state:'visible'});await page.waitForFunction(()=>!busy);
 assert.equal(await first.locator('p').textContent(),PERSONAL);assert.equal(await first.locator('.royalSignature').textContent(),'Тэнмиюка.');
 assert.equal(await first.locator('p').evaluate(e=>{const r=document.createRange();r.selectNodeContents(e);const s=getSelection();s.removeAllRanges();s.addRange(r);const value=s.toString();s.removeAllRanges();return value;}),PERSONAL);
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'royal-letter-390.png')});
 await first.getByRole('button',{name:'Читать письмо на весь экран'}).click();await page.waitForFunction(()=>document.body.classList.contains('readerMode')&&!busy);
 assert(await first.locator('p').isVisible());assert.equal(await page.locator('#sendForm').isVisible(),false);
 await page.getByRole('button',{name:'Выйти из режима чтения'}).click();await page.waitForFunction(()=>!document.body.classList.contains('readerMode')&&!busy);
 // The user's existing draft is preserved exactly, and the reply reference
 // is in the saved draft even after a restart/reload, not in hidden JS state.
 await input.fill('Спасибо за письмо.');
 await first.getByRole('button',{name:'Ответить письмом'}).click();
 await page.waitForFunction(t=>document.querySelector('#text').value===t&&!busy,PREFIX+'Спасибо за письмо.');
 assert(!(await input.inputValue()).includes(PERSONAL));await page.reload();await page.waitForFunction(t=>document.querySelector('#text').value===t&&!busy&&connected,PREFIX+'Спасибо за письмо.');
 // Old-letter consent must apply even when automatic memory retrieval is off.
 await page.locator('#panel').click();await page.locator('#memoryPanel > summary').click();await page.locator('#autoRecall').uncheck();await page.locator('#closeSide').click();
 await page.locator('#send').click();await page.locator('#recallDialog[open]').waitFor();assert.equal(await page.locator('#recallProof pre').first().textContent(),PERSONAL);
 assert.equal(await page.locator('#recallDialog button[value=without]').isVisible(),false);
 await page.locator('#recallDialog button[value=cancel]').click();await page.waitForFunction(()=>!busy);
 assert.equal(await input.inputValue(),PREFIX+'Спасибо за письмо.');assert.equal(await fs.readFile(path.join(root,'calls'),'utf8'),'x');
 await page.locator('#send').click();await page.locator('#recallDialog[open]').waitFor();await page.locator('#recallDialog button[value=allow]').click();
 await page.waitForFunction(()=>!busy);
 const second=page.locator('article.assistant[data-message-id="4"]');await second.locator('.letterCover').waitFor();
 assert(await second.locator('p').isHidden());assert.equal(await fs.readFile(path.join(root,'calls'),'utf8'),'xx');
 await page.locator('#lettersButton').click();await page.locator('#lettersList .mailRow').first().waitFor();
 await page.locator('#lettersFilter').selectOption('unread');await page.waitForFunction(()=>document.querySelectorAll('#lettersList .mailRow').length===1);
 assert((await page.locator('#lettersList .mailRow').innerText()).includes('Спасибо за твои слова'));
 await page.locator('#lettersList .mailRow').click();await second.locator('p').waitFor({state:'visible'});await page.waitForFunction(()=>!busy);
 assert.equal(await second.locator('p').textContent(),REPLY);
 const parent=second.getByRole('button',{name:'В ответ на письмо №2'});await parent.waitFor();await parent.click();await page.waitForFunction(()=>document.activeElement?.dataset?.messageId==='2'&&!busy);
 assert(await first.locator('p').isVisible());assert.equal(await page.locator('#lettersCount').isVisible(),false);
 for(const width of [320,390,800,1440]){await page.setViewportSize({width,height:820});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+width);}
 assert.equal(requests.filter(r=>r==='send').length,2);assert.deepEqual(errors,[]);
 console.log('PASS 320/390/800/1440 royal seal, actual signature, dates/subject, fullscreen, persisted reply, exact consent with autoRecall disabled, unread archive and parent navigation.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
