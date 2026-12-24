// Production HTML, JS, local server. Only public adapter results are fixtures.
// Assert the page performs no requests to external URLs, even for media cards.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..'),q='Какая новости Владивосток?';
const fixture=`
import sys,pathlib,shutil
import main,storage,cloudru
cloudru.request=lambda key,payload=None: {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]} if payload is None else None
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let b,s;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-world-auto-ui-'));try{
 s=spawn(process.env.PYTHON||'python3',['-B','-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [buf]=await once(s.stdout,'data'),base='http://127.0.0.1:'+String(buf).trim();b=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const p=await b.newPage({viewport:{width:390,height:820}});p.setDefaultTimeout(7500);
 const calls=[],ext=[],errors=[];p.on('request',r=>{if(!r.url().startsWith(base))ext.push(r.url())});p.on('pageerror',e=>errors.push(String(e)));
 const row={id:'a',title:'Прямая публикация',url:'https://example.org/news',publisher:'Издание',version:1,excerpt:'Открытие утром.',feedCandidates:['https://example.org/feed.xml']},query='События',city='Владивосток',site='example.org';
 const nav={primaryCandidates:[{sourceId:'a',reason:'Возможный автор заявления'}],storyGroups:[{sourceIds:['a','b'],reason:'Фрагменты похожи'}],timeline:[{sourceId:'a',date:'2026-03-16',label:'Публикация'}],freshness:{dated:1,undated:0,stale:0},followUps:[{query:'Первая версия'},{query:'Уточнить дату'}]};
 const plan={steps:[{provider:'searxng',query:'site:example.org События Владивосток',destination:'https://search.example.org/search'}],scope:{city,site}};
 const diagUrl='https://public.example.org/ping';
 await p.route('**/api/world-*',async route=>{
  const api=route.request().url().split('/api/')[1],body=route.request().postDataJSON();calls.push(api);const reply=json=>route.fulfill({json});
  if(api==='world-status')return reply({autoAvailable:true,deepResearchAvailable:true});
  if(api==='world-library-recall'){assert.deepEqual(body,{query:'событие'});return reply({results:[{...row,reason:'Совпадение по теме'}],lessons:[{reason:'Эта подсказка локальная.'}],notice:'Без Cloud.ru.'});}
  if(api==='world-diagnostic-preview')return reply({diagnosticId:'ticket',steps:[{label:'Публичный источник',url:diagUrl,detail:'GET'}]});
  if(api==='world-diagnostic-run'){assert.deepEqual(body,{diagnosticId:'ticket',confirmed:true});return reply({checks:[{label:'Публичный источник',status:'ok',detail:'Ответ получен'}]});}
  if(api==='world-library-use'){assert.equal(body.text,'событие');assert.equal(body.confirmed,true);assert.equal(body.model,'fake/model');assert.deepEqual(body.refs,[{id:'a',version:1}]);return reply({researchId:'l',provider:'library',results:[row]});}
  if(api==='world-auto-preview'){if('feedUrl' in body)assert.equal(body.feedUrl,row.feedCandidates[0]);else {assert.equal(body.city,city);assert.equal(body.site,site);}return reply({previewDigest:'exact',plan});}
  if(api==='world-auto-search'){assert.deepEqual(body,{previewDigest:'exact',plan,confirmed:true});return reply({researchId:'s',provider:'multi',query,results:[row,{...row,id:'b',url:'https://example.net/reprint',title:'Перепечатка'}],researchNavigation:nav,insights:{claimEvidence:[{sourceId:'a',url:'https://bogus.example.org',label:'Фрагмент',quote:row.excerpt,detail:'Недостаточно данных'}]}});}
  return route.continue();
 });
 await p.goto(base);await p.locator('#panel').click();await p.locator('#remember').uncheck();await p.locator('#key').fill('unit-fixture');await p.locator('#connect').click();await p.waitForFunction(()=>connected&&!busy);if(await p.locator('#closeSide').isVisible())await p.locator('#closeSide').click();await p.locator('#worldButton').click();await p.locator('#worldTrail').waitFor();
 await p.getByText('Библиотека и диагностика',{exact:true}).click();
 await p.locator('#worldRecallInput').fill('событие');await p.locator('#worldRecallButton').click();await p.getByText('Эта подсказка локальная.').waitFor();assert(!calls.includes('world-auto-search'));
 await p.locator('#worldDiagnosticButton').click();await p.getByText(diagUrl,{exact:false}).waitFor();assert(!calls.includes('world-diagnostic-run'));
 await p.locator('#worldDiagnosticButton').click();await p.getByText('Ответ получен',{exact:false}).waitFor();
 await p.getByRole('checkbox',{name:'Выбрать материал: Прямая публикация'}).check();await p.getByRole('button',{name:'Использовать выбранные отрывки'}).click();await p.waitForFunction(()=>worldData?.provider==='library');assert(!calls.includes('world-approve'));
 await p.locator('#worldQuery').fill(query);await p.locator('#worldAdvanced summary').click();await p.locator('#worldCity').fill(city);await p.locator('#worldSite').fill(site);await p.locator('#worldSearch').click();await p.locator('#worldCancelPlan').waitFor();
 assert.equal(await p.locator('#worldTrail [aria-current=step]').textContent(),'Проверка плана');
 assert((await p.locator('#worldPreview').innerText()).includes(city));await p.locator('#worldSearch').click();await p.locator('#worldSourceList input').first().waitFor();
 assert.equal(await p.locator('#worldTrail [aria-current=step]').textContent(),'Материалы');
 await p.getByText('Сверка источников',{exact:true}).click();assert.equal(await p.locator('.worldEvidenceGroup a').first().getAttribute('href'),row.url);
 await p.getByText('Ход исследования',{exact:true}).click();await p.getByText('Возможный автор заявления',{exact:true}).waitFor();
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:820});assert(await p.locator('#worldDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1),width);}
 assert.equal(await p.locator('.worldDuplicates .worldSource').count(),1);
 await p.locator('#worldSourceList>.worldSource .worldFeeds summary').click();await p.locator('#worldSourceList>.worldSource .worldFeeds button').click();
 assert.equal(await p.locator('#worldFeedUrl').inputValue(),row.feedCandidates[0]);assert.equal(calls.filter(x=>x==='world-auto-preview').length,1);await p.locator('#worldSearch').click();await p.locator('#worldCancelPlan').waitFor();
 assert.equal(calls.filter(x=>x==='world-auto-search').length,1);await p.locator('#worldSearch').click();await p.locator('#worldSourceList>.worldSource').waitFor();await p.getByText('Ход исследования',{exact:true}).click();await p.getByText('Уточнить дату',{exact:true}).click();assert.equal(await p.locator('#worldQuery').inputValue(),'Уточнить дату');assert.equal(calls.filter(x=>x==='world-auto-search').length,2);assert.equal(calls.filter(x=>x==='world-auto-preview').length,2);
 assert.deepEqual(ext,[]);assert.deepEqual(errors,[]);console.log('PASS deep public search: exact scope, verified citations, local recall, diagnostic consent, stage and user-selected follow-up');
 }finally{if(b)await b.close();if(s){const ex=once(s,'exit');s.kill();await ex;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
