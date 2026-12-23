// Plan search against real local HTTP+SQLite, synthetic providers. Neither
// external queries nor LLM requests are made during this test.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys,pathlib,shutil,json
import main,storage,world_research as w,cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
def fetch(dest,params):
    assert dest=='https://search.example.org/search',dest
    with (root/'queries').open('a',encoding='utf-8') as f:f.write(json.dumps(params,ensure_ascii=False)+'\\n')
    assert params['language']=='zh-CN' and params['time_range']=='month',params
    q=params['q']
    if q=='人工智能 官方文档':raise cloudru.ChatError('fixture unavailable',502)
    if q=='人工智能 研究':
        return {'results':[{'title':'Первое исследование','url':'https://example.org/article','content':'Высота 10 м. Публичный отрывок из исследования.','publishedDate':'2026-03-16'}]}
    if q=='人工智能 最新':
        return {'results':[{'title':'Первое исследование','url':'https://example.org/article','content':'Повтор того же адреса.','publishedDate':'2026-03-16'},{'title':'Вторая публикация','url':'https://example.net/result','content':'Высота 12 м. Другой источник.'}]}
    raise AssertionError(q)
def page_bytes(url,*a,**kw):
    assert url=='https://example.org/article'
    return '<html><body><main><p>'+('Доступная часть статьи для проверки результата и различий между измерениями. '*48)+'</p></main></body></html>'
w._fetch_json=fetch;w._page_bytes=page_bytes
def forbidden(*args,**kwargs):
    (root/'cloud-called').write_text('unexpected',encoding='utf-8')
    raise AssertionError('No automatic Cloud.ru')
cloudru.request=cloudru.complete=cloudru.complete_stream=forbidden
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let server,browser;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-world-plan-'));try{
 server=spawn(process.env.PYTHON||'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [address]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(address).trim();
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const page=await browser.newPage({viewport:{width:390,height:820}});const errors=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
 await page.goto(url);await page.locator('#worldButton').waitFor();
 await page.locator('#worldButton').click();await page.locator('#worldConfig summary').click();await page.locator('#worldEndpoint').fill('https://search.example.org/search');await page.locator('#worldEndpointSave').click();
 await page.waitForFunction(()=>!document.querySelector('#worldProvider option[value=searxng]').disabled&&!worldWorking);
 await page.locator('#worldProvider').selectOption('searxng');
 await page.locator('#worldQuery').fill('人工智能');await page.locator('#worldAdvanced summary').click();
 await page.locator('#worldPlan').check();await page.locator('#worldLanguage').selectOption('zh-CN');await page.locator('#worldFocus').selectOption('science');await page.locator('#worldFresh').selectOption('month');
 await page.locator('#worldVariants').fill('人工智能 研究\n人工智能 官方文档\n人工智能 最新');await page.locator('#worldSearch').click();await page.locator('#worldPreview').waitFor();
 const preview=await page.locator('#worldPreview').innerText();assert(preview.includes('人工智能 研究')&&preview.includes('人工智能 官方文档')&&preview.includes('人工智能 最新')&&preview.includes('search.example.org')&&preview.includes('zh-CN'));
 await assert.rejects(fs.access(path.join(root,'queries')));
 await page.locator('#worldSearch').click();
 await page.locator('#worldSourceList .worldSource').first().waitFor();
 assert.equal(await page.locator('#worldSourceList .worldSource').count(),2);
 const attempts=await page.locator('#worldAttempts').innerText();assert(attempts.includes('人工智能 官方文档')&&attempts.includes('Не удалось'));
 assert((await page.locator('#worldSourceList').innerText()).includes('人工智能 研究'));
 const queries=(await fs.readFile(path.join(root,'queries'),'utf8')).trim().split('\n').map(JSON.parse);assert.equal(queries.length,3);assert(queries.every(q=>q.language==='zh-CN'&&q.time_range==='month'));
 const read=page.locator('.worldSource').filter({hasText:'Первое исследование'}).locator('.worldRead');await read.click();
 await page.waitForFunction(()=>document.querySelector('#worldSourceList').innerText.includes('Доступная часть статьи'));
 const excerpt=await page.locator('.worldSource').filter({hasText:'Первое исследование'}).locator('p').first().innerText();assert(excerpt.length>1000);
 await page.locator('.worldSource').filter({hasText:'Первое исследование'}).locator('input').check();
 await page.locator('#worldSave').click();await page.waitForFunction(()=>document.querySelector('#worldStatus').textContent.includes('сохранены локально'));
 await page.locator('#worldKnowledge summary').click();await page.locator('#worldSaved .worldSavedItem').first().waitFor();
 assert((await page.locator('#worldSaved').innerText()).includes('Первое исследование'));
 for(const width of [320,390,800,1440]){await page.setViewportSize({width,height:820});const shape=await page.locator('#worldDialog').evaluate(e=>({w:e.clientWidth,sw:e.scrollWidth,right:e.getBoundingClientRect().right,overflow:[...e.querySelectorAll('*')].filter(n=>n.getBoundingClientRect().right>e.getBoundingClientRect().right||n.scrollWidth>n.clientWidth+3&&n.clientWidth>0).slice(0,15).map(n=>({id:n.id,tag:n.tagName,w:n.clientWidth,sw:n.scrollWidth,text:n.textContent.slice(0,60)}))}));if(shape.sw>shape.w+1)console.log(shape);assert(shape.sw<=shape.w+1,'width '+width);}
 assert.equal(await page.locator('#messages article').count(),0);await assert.rejects(fs.access(path.join(root,'cloud-called')));assert.deepEqual(errors,[]);
 console.log('PASS three exact consented queries, Chinese language/time filter, partial failure, dedup, deep read, local save, no Cloud.ru, responsive layout.');
 }finally{if(browser)await browser.close();if(server){const exited=once(server,'exit');server.kill();await exited;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
