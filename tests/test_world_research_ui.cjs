// Real loopback server and SQLite. Public search and model provider are mocked;
// exact query, evidence scope, consent and persistence are exercised end-to-end.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys, pathlib, shutil, time, json
import main, storage, world_research, cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
def fetch(dest,params):
    if dest=='https://search.example.org/search':
        assert params['q']=='Северное сияние'
        with (root/'search-calls').open('a') as f:f.write('g')
        return {'results':[{'title':'Учебная статья','url':'https://example.org/aurora','content':'Короткий фрагмент поисковой выдачи.'}]}
    assert dest=='https://ru.wikipedia.org/w/api.php'
    assert params['gsrsearch']=='Северное сияние'
    with (root/'search-calls').open('a') as f:f.write('s')
    time.sleep(.65)
    return {'query':{'pages':[{'title':'Полярное сияние','index':1,'extract':'Полярное сияние возникает при взаимодействии заряженных частиц с атмосферой.','revisions':[{'timestamp':'2026-03-16T08:00:00Z'}]},{'title':'Солнечный ветер','index':2,'extract':'Солнечный ветер переносит заряженные частицы в космическом пространстве.'}]}}
world_research._fetch_json=fetch
def page_bytes(url,*,deep=False):
    assert url=='https://example.org/aurora'
    with (root/'search-calls').open('a') as f:f.write('p')
    return '<html><head><meta property="article:published_time" content="2026-03-16"></head><body><main><p>Полярное сияние — свечение верхних слоёв атмосферы при взаимодействии с частицами.</p><script>NEVER SHOW SCRIPT</script></main></body></html>'
world_research._page_bytes=page_bytes
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    raise AssertionError('no non-stream duplicate call')
def answer(key,model,messages,emit):
    with (root/'model-calls').open('a',encoding='utf-8') as f:f.write(json.dumps(messages,ensure_ascii=False)+'\\n')
    question=messages[-1]['content']
    if 'Северное сияние' in question:
        assert len(messages)==2 and 'Закрытая рабочая заметка' not in str(messages)
        assert 'Полярное сияние' in question and 'Солнечный ветер' in question
        value='Северное сияние связано с заряженными частицами [1].'
    else:value='Принято, хозяин.'
    emit(value);return value
cloudru.request=cloud;cloudru.complete_stream=answer
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-world-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820}});const errors=[],requests=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url().split('/api/')[1]);});
 await page.goto(url);await page.locator('#worldButton').waitFor();
 await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/world-status')),page.locator('#worldButton').click()]);await page.locator('#worldProvider').selectOption('wiki-ru');await page.locator('#worldQuery').fill('Северное сияние');await page.locator('#worldSearch').click();
 await page.locator('#worldPreview').waitFor();assert((await page.locator('#worldPreview').textContent()).includes('ru.wikipedia.org'));
 await assert.rejects(fs.access(path.join(root,'search-calls')));
 await page.locator('#worldClose').click();await page.locator('#worldDialog').waitFor({state:'hidden'});
 assert(!requests.includes('world-search'));
 await page.locator('#panel').click();await page.locator('#remember').uncheck();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();
 await page.waitForFunction(()=>connected&&!busy);if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();
 await page.locator('#text').fill('Закрытая рабочая заметка');await page.locator('#send').click();await page.waitForFunction(()=>!busy&&document.querySelectorAll('#messages article.assistant').length===1);
 await page.locator('#text').fill('Найди в интернете Северное сияние');await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/world-status')),page.locator('#send').click()]);await page.locator('#worldDialog').waitFor();await page.locator('#worldProvider').selectOption('wiki-ru');
 assert.equal(await page.locator('#worldQuery').inputValue(),'Северное сияние');
 await page.locator('#worldSearch').click();await page.locator('#worldPreview').waitFor();await page.locator('#worldSearch').click();
 await page.locator('#worldSearching').waitFor();
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'world-search-390.png')});
 await page.locator('#worldSourceList .worldSource').first().waitFor();
 assert.equal(await page.locator('#worldSourceList .worldSource').count(),2);assert((await page.locator('#worldComparison').innerText()).includes('независимого подтверждения нет'));
 assert.equal(await page.locator('#worldSearching').isVisible(),false);
 for(const box of await page.locator('#worldSourceList input').all())await box.check();
 await page.locator('#worldSave').click();await page.waitForFunction(()=>document.querySelector('#worldStatus').textContent.includes('сохранены локально'));
 await page.locator('#worldKnowledge summary').click();await page.locator('#worldGraph circle').first().waitFor();
 assert(await page.locator('#worldGraph circle').count()>=3);
 if(process.env.TEN_TEST_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'world-graph-390.png')});
 await page.locator('#worldAnswer').click();await page.locator('#recallDialog').waitFor();assert((await page.locator('#recallProof').textContent()).includes('Солнечный ветер'));
 await page.locator('#recallDialog button[value=allow]').click();
 await page.waitForFunction(()=>!busy&&document.querySelectorAll('#messages article.assistant').length===2);
 await page.locator('.worldReceipt').waitFor();await page.locator('.worldReceipt').click();await page.locator('.worldReceiptDialog').waitFor();
 await page.locator('.worldReceiptDialog').getByRole('button',{name:'Ошибка',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('.worldReceiptDialog')?.innerText.includes('Отзыв сохранён'));
 await page.keyboard.press('Escape');
 assert.equal(await fs.readFile(path.join(root,'search-calls'),'utf8'),'s');
 const calls=(await fs.readFile(path.join(root,'model-calls'),'utf8')).trim().split('\n').map(JSON.parse);assert.equal(calls.length,2);
 assert.equal(calls[1].length,2);assert(!JSON.stringify(calls[1]).includes('Закрытая рабочая заметка'));
 await page.reload();await page.locator('.worldReceipt').waitFor();
 await page.locator('#worldButton').click();await page.locator('#worldKnowledge summary').click();await page.locator('#worldSaved .worldSavedItem').first().waitFor();assert.equal(await page.locator('#worldSaved .worldSavedItem').count(),2);
 for(const width of [320,390,800,1440]){await page.setViewportSize({width,height:820});assert(await page.locator('#worldDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1),'width '+width);}
 await page.locator('#worldClose').click();
 await page.locator('#worldButton').click();await page.locator('#worldConfig summary').click();await page.locator('#worldEndpoint').fill('https://search.example.org/search');await page.locator('#worldEndpointSave').click();
 await page.waitForFunction(()=>!document.querySelector('#worldProvider option[value=searxng]').disabled&&!worldWorking);
 await page.locator('#worldProvider').selectOption('searxng');
 await page.locator('#worldQuery').fill('Северное сияние');await page.locator('#worldSearch').click();await page.locator('#worldPreview').waitFor();
 assert((await page.locator('#worldPreview').textContent()).includes('search.example.org'));
 await page.locator('#worldSearch').click();await page.locator('.worldRead').waitFor();
 assert.equal(await fs.readFile(path.join(root,'search-calls'),'utf8'),'sg');
 await page.locator('.worldRead').click();await page.waitForFunction(()=>document.querySelector('#worldSourceList')?.innerText.includes('свечение верхних слоёв'));
 assert.equal(await page.locator('.worldRead').count(),0);assert(!(await page.locator('#worldSourceList').innerText()).includes('NEVER SHOW SCRIPT'));
 assert.equal(await fs.readFile(path.join(root,'search-calls'),'utf8'),'sgp');
 await page.locator('#worldClose').click();await page.locator('#text').fill('Важный момент: я дописал первую главу.');await page.locator('#send').click();await page.waitForFunction(()=>!busy&&document.querySelectorAll('#messages article.assistant').length===3);
 await page.evaluate(async()=>{const {entries}=await request('experience-list',{conversationId:current});const e=entries.find(x=>x.detail==='moment');if(!e)throw Error('Missing moment');await request('experience-accept',{experienceId:e.experienceId});await checkScheduledPost();});
 await page.locator('#lettersButton').click();await page.locator('#lettersList .mailRow').first().waitFor();assert((await page.locator('#lettersList').innerText()).includes('Особое письмо'));
 await page.locator('#lettersList [data-local-letter-id]').first().click();await page.locator('#localLetterDialog').waitFor();
 await page.waitForFunction(()=>document.querySelector('#localLetterDialog')?.innerText.includes('Особое письмо')&&document.querySelector('#localLetterDialog')?.innerText.includes('локальный шаблон'));
 await page.keyboard.press('Escape');await page.keyboard.press('Escape');
 const taste='По замыслу Тэнмиюка предпочитает чай, потому что ей нравится аромат.';
 await page.locator('#text').fill(taste);await page.locator('#send').click();await page.waitForFunction(()=>!busy&&document.querySelectorAll('#messages article.assistant').length===4);
 await page.evaluate(async(taste)=>{const {entries}=await request('experience-list',{conversationId:current});const e=entries.find(x=>x.quote===taste);if(!e)throw Error('Missing reflection source');await request('experience-accept',{experienceId:e.experienceId});},taste);
 if(await page.locator('#panel').getAttribute('aria-expanded')!=='true')await page.locator('#panel').click();await page.locator('#openGrowth').click();
 await page.locator('[data-development=reflections]').waitFor({state:'attached'});
 assert((await page.locator('[data-development=reflections]').textContent()).includes('Я предпочитаю чай'));
 assert.deepEqual(errors,[]);
 console.log('PASS research preview, isolated mock network and model, page reading, graph, feedback, restart, special letter and diary; 320/390/800/1440.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
