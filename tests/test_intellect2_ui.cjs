// Real loopback UI with disposable SQLite and a mock provider. No external API.
const {chromium}=require('playwright');const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const query='Вспомни в этом диалоге про ремонт машины';
const correction='Теперь я предпочитаю подробные ответы.';
const fixture=`
import sys, shutil, pathlib
import main, storage, cloudru
from experience import Experience
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize();experience=Experience(main.DB)
cid=main.DB.append_turn('', 'Мы обсуждали ремонт машины в гараже.', 'Результат: заменить стекло, не мотор.', 'fake/model')
main.DB.append_turn(cid,'Ремонт машины у другой модели.', 'ЧУЖАЯ СТАРАЯ РЕПЛИКА.', 'fake/other')
for i in range(12):main.DB.append_turn(cid,'Новая тема номер '+str(i),'Обсуждение текущего плана.', 'fake/model')
pref=main.DB.append_turn('','Я предпочитаю короткие ответы.','Хорошо.','fake/model')
e,=experience.handle('experience-list',{'conversationId':pref})['entries'];experience.handle('experience-accept',{'experienceId':e['experienceId']})
def cloud(key,payload=None):
    if payload is None:return {'data':[{'id':'fake/model','metadata':{'is_billable':False}},{'id':'fake/other','metadata':{'is_billable':False}}]}
    raise AssertionError('No unmocked requests')
def answer(key,model,messages,emit=None):
    prompt=messages[-1]['content'];whole=str(messages)
    if 'Вспомни в этом диалоге про ремонт машины' in prompt:
        assert 'Результат: заменить стекло, не мотор.' in prompt and 'ЧУЖАЯ СТАРАЯ РЕПЛИКА' not in whole
    elif 'Теперь я предпочитаю подробные ответы.' in prompt:
        assert 'Я предпочитаю короткие ответы.' not in whole and 'Пользователь о предпочтении: Я предпочитаю короткие ответы.' not in whole
    elif prompt in ('Как проверить макет романа?','Не помогло.','Помогло!'):pass
    else:raise AssertionError(prompt)
    with (root/'calls').open('a',encoding='utf-8') as f:f.write('x')
    result='Открой журнал.' if prompt=='Как проверить макет романа?' else 'Принято.' if prompt in ('Не помогло.','Помогло!') else 'Проверочный ответ.'
    if emit:emit(result)
    return result
cloudru.request=cloud;cloudru.complete=answer;cloudru.complete_stream=answer
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-intellect2-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});const [addr]=await once(server.stdout,'data');const site='http://127.0.0.1:'+String(addr).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820},timezoneId:'Asia/Vladivostok',reducedMotion:'reduce'});const errors=[],sends=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());page.on('request',r=>{if(r.url().includes('/api/send'))sends.push(r.postDataJSON());});
 await page.goto(site);await page.locator('#messages article.assistant').last().waitFor();await page.waitForFunction(()=>!document.querySelector('#text').disabled);
 await page.locator('#historyButton').click();await page.locator('#threads button').filter({hasText:'Мы обсуждали ремонт машины'}).click();await page.waitForFunction(()=>!busy&&document.querySelector('#title').textContent.includes('Мы обсуждали ремонт машины'));
 await page.locator('#panel').click();await page.locator('#remember').uncheck();await page.locator('#key').fill('fixture-key-not-real');await page.locator('#connect').click();await page.waitForFunction(()=>document.querySelector('#connection').textContent.includes('Подключено'));if(await page.locator('#closeSide').isVisible())await page.locator('#closeSide').click();
 const input=page.locator('#text'),dialog=page.locator('#recallDialog');await input.fill(query);await page.locator('#send').click();await dialog.waitFor();assert(await dialog.getByText('Ранний фрагмент этого диалога · точный текст',{exact:true}).isVisible());assert.match(await dialog.locator('pre').textContent(),/Результат: заменить стекло, не мотор/);assert(!(await dialog.locator('pre').textContent()).includes('ЧУЖАЯ'));
 await dialog.getByRole('button',{name:'Отмена',exact:true}).click();await page.waitForFunction(()=>!busy);assert.equal(sends.length,0);assert.equal(await input.inputValue(),query);
 await page.locator('#send').click();await dialog.waitFor();await dialog.getByRole('button',{name:'Отправить',exact:true}).click();await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('Ответ сохранён'));assert.equal(sends.length,1);assert.equal(sends[0].recall[0].conversationId,sends[0].id);assert.deepEqual(Object.keys(sends[0].recall[0]).sort(),['assistantId','conversationId','digest','userId']);assert(sends[0].recallConfirmed);assert(!JSON.stringify(sends[0]).includes('заменить стекло'));
 // A current explicit correction is compared against an active source, not a
 // write to memory. This old note is shown locally only, then excluded.
 await input.fill(correction);await page.locator('#send').click();await dialog.waitFor();assert(await dialog.getByText('Локальное противоречие · запись не отправится и пока не изменена',{exact:true}).isVisible());assert.match(await dialog.locator('pre').last().textContent(),/короткие ответы/);await dialog.getByRole('button',{name:'Отмена',exact:true}).click();await page.waitForFunction(()=>!busy);assert.equal(sends.length,1);
 // Deliberately selected conflicting memory cannot leak or silently disappear.
 await page.locator('#panel').click();if(!await page.locator('#autoRecall').isVisible())await page.locator('#memoryPanel > summary').click();const check=page.locator('.memoryRecord').filter({hasText:'короткие ответы'}).locator('input');await check.waitFor();await check.check();await page.locator('#closeSide').click();await page.locator('#send').click();await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('противоречит твоей текущей поправке'));assert.equal(sends.length,1);assert.equal(await input.inputValue(),correction);
 await page.locator('#panel').click();await check.uncheck();await page.locator('#closeSide').click();await page.locator('#send').click();await dialog.waitFor();await dialog.getByRole('button',{name:'Отправить',exact:true}).click();await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('Ответ сохранён'));assert.equal(sends.length,2);assert(!('memory' in sends[1]));assert.equal((await fs.readFile(path.join(root,'calls'),'utf-8')).length,2);
 const currentNotes=await page.evaluate(()=>request('memory-search',{}));assert(currentNotes.entries.some(x=>x.text.includes('короткие ответы')),'current version is not overwritten automatically');
 // The general growth overview compares only receipts of already made, clean
 // first-turn sends with identical wording/system instructions. No contest call.
 await page.locator('#panel').click();await page.locator('#autoRecall').uncheck();await page.locator('#closeSide').click();
 const sendPlain=async(t)=>{await input.fill(t);await page.locator('#send').click();await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('Ответ сохранён'));};
 await page.locator('#new').click();await page.waitForFunction(()=>current===''&&!busy);await sendPlain('Как проверить макет романа?');await sendPlain('Не помогло.');
 await page.locator('#new').click();await page.waitForFunction(()=>current===''&&!busy);await page.locator('#panel').click();await page.locator('#models').selectOption('fake/other');await page.waitForFunction(()=>!busy&&selected==='fake/other');await page.locator('#closeSide').click();
 await sendPlain('Как проверить макет романа?');await sendPlain('Помогло!');
 await page.locator('#panel').click();await page.locator('#openGrowth').click();await page.getByText('Подробнее о развитии',{exact:true}).click();await page.getByText('Сравнение моделей · одинаковые задачи',{exact:true}).click();
 const compare=page.locator('[data-growth=model-comparison]');await compare.getByText('Наблюдались разные результаты',{exact:true}).waitFor();assert(await compare.getByText('Со слов автора: помогло 1 · не помогло 0 · неизвестно 0',{exact:true}).isVisible());assert(await compare.getByText('Со слов автора: помогло 0 · не помогло 1 · неизвестно 0',{exact:true}).isVisible());assert.equal(await compare.locator('.modelComparisonRow').count(),2);assert.equal(sends.length,6);assert.equal((await fs.readFile(path.join(root,'calls'),'utf-8')).length,6);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.deepEqual(errors,[]);
 console.log('PASS actual local intelligence II: same-chat old exact source, preview cancel, no foreign model or full raw payload, active memory conflict blocked, preserved version, actual comparable first-send observations.');
 }finally{if(browser)await browser.close();if(server){const exit=once(server,'exit');server.kill();await exit;}await fs.rm(root,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exitCode=1;});
