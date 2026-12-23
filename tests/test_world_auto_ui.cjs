// Production HTML, JS, local server. Only public adapter results are fixtures.
// Assert the page performs no requests to external URLs, even for media cards.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..'),q='Какая новости Владивосток?';
const fixture=`
import sys,pathlib,shutil
import main,storage
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True);main.ROOT=root
main.DB=storage.Database(root);main.DB.initialize()
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{let b,s;const root=await fs.mkdtemp(path.join(os.tmpdir(),'ten-world-auto-ui-'));try{
 s=spawn(process.env.PYTHON||'python3',['-B','-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
 const [buf]=await once(s.stdout,'data'),base='http://127.0.0.1:'+String(buf).trim();b=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 const p=await b.newPage({viewport:{width:390,height:820}});p.setDefaultTimeout(7500);
 const req=[],outside=[],errors=[],confirmations=[];p.on('request',r=>{if(!r.url().startsWith(base))outside.push(r.url());});p.on('pageerror',e=>errors.push(String(e)));
 let allow=false;p.on('dialog',d=>{confirmations.push(d.message());return allow?d.accept():d.dismiss();});
 const steps=[{provider:'gdelt',query:'Vladivostok',destination:'https://public.example.org/news',language:'en',timeRange:'day',category:'news',parameters:{maxrecords:5}},
  {provider:'searxng',query:'Владивосток',destination:'https://search.example.org/search',language:'ru',category:'',conditional:true}];
 const plan={query:q,category:'news',language:'ru',steps,warnings:['Частичное покрытие']};
 const preview={query:q,provider:'multi',destination:'multiple',previewDigest:'local-only-ticket',plan};
 const results=['1','2','3'].map((id,i)=>({id,url:'https://example.org/article-'+id,title:'Заметка '+id,excerpt:'Источники описывают один район.',publisher:'Издание',kind:'search-snippet',readable:i<2,sourceDate:i===0?'2026-03-16':null,accessedAt:'2026-03-17'}));
 const data={researchId:'tmp',provider:'multi',query:q,results,attempts:[{provider:'gdelt',query:'Vladivostok',count:3,status:'ok'},{provider:'searxng',query:'Владивосток',count:0,status:'failed'}],warnings:['Проверены не все источники.'],insights:{sources:[{sourceId:'1',label:'Издание',flags:['rumor']}],agreements:[{quote:'Совпадающий фрагмент.',sourceIds:['1','2']}],warnings:['Это не доказательство.']},localAdvice:{guidance:'Сверьте дату.'}};
 await p.route('**/api/world-*',async route=>{
  const api=route.request().url().split('/api/')[1],body=route.request().postDataJSON();req.push({api,body});
  const reply=async val=>route.fulfill({json:val});
  if(api==='world-status')return reply({provider:'wiki-ru',endpoint:'',autoAvailable:true});
  if(api==='world-auto-preview'){assert.equal(body.query,q);return reply(preview);}
  if(api==='world-auto-search'){assert.deepEqual(body,{plan,previewDigest:'local-only-ticket',confirmed:true});await new Promise(r=>setTimeout(r,150));return reply(data);}
  if(api==='world-batch-read'){assert.deepEqual(body,{researchId:'tmp',sources:results.slice(0,2).map(r=>({sourceId:r.id,url:r.url})),confirmed:true,deep:true});return reply({...data,readAttempts:[{sourceId:'1',url:results[0].url,status:'ok'},{sourceId:'2',url:results[1].url,status:'failed'}]});}
  return route.continue();
 });
 await p.goto(base);await p.locator('#worldButton').waitFor();
 assert.equal(await p.evaluate(()=>worldIntent('Сцена: «Какие новости Владивостока?»')),'');
 assert.equal(await p.evaluate(()=>worldIntent('какая новсти Владивосток')),'какая новсти Владивосток');
 await p.locator('#text').fill(q);await p.locator('#send').click();await p.waitForFunction(()=>document.querySelector('#worldProvider').value==='auto');
 await p.locator('#worldSearch').click();await p.locator('#worldCancelPlan').waitFor();
 const pre=await p.locator('#worldPreview').innerText();for(const t of ['Vladivostok',steps[0].destination,steps[1].destination,'Запасной шаг','maxrecords','Период'.toLowerCase()])assert(pre.includes(t),t);
 await p.locator('#worldCancelPlan').click();assert(!req.some(r=>r.api==='world-auto-search'));assert.equal(await p.locator('#text').inputValue(),q);
 await p.locator('#worldSearch').click();await p.locator('#worldCancelPlan').waitFor();await p.locator('#worldSearch').click();await p.locator('#worldSearching').waitFor();
 const boxes=p.locator('#worldSourceList input');await boxes.first().waitFor();await boxes.nth(0).check();await boxes.nth(1).check();await boxes.nth(2).check();assert(await p.locator('#worldBatchRead').isDisabled());await boxes.nth(2).uncheck();
 await p.getByText('Сверка источников',{exact:true}).click();assert.equal(await p.locator('.worldFinding a').count(),2);assert((await p.locator('#worldQuality').innerText()).includes('Сверьте дату.'));
 assert((await p.locator('#worldSourceList').innerText()).includes('неподтверждённые сведения'));assert((await p.locator('#worldAttempts').innerText()).includes('Не удалось'));
 await p.locator('#worldBatchRead').click();assert(!req.some(r=>r.api==='world-batch-read'));assert(confirmations.at(-1).includes(results[0].url)&&!confirmations.at(-1).includes(results[2].url));
 allow=true;await p.locator('#worldBatchRead').click();await p.waitForFunction(()=>document.querySelector('#worldAttempts').textContent.includes('Не удалось прочитать страницу'));
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:820});assert(await p.locator('#worldDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1),width);}
 assert.equal(await boxes.nth(0).isChecked(),true);assert.deepEqual(errors,[]);assert.deepEqual(outside,[]);
 console.log('PASS auto plan exact consent/cancel, news + typo, source uncertainty, local advice, selective batch read and partial result; 320/390/1440.');
 }finally{if(b)await b.close();if(s){const ex=once(s,'exit');s.kill();await ex;}await fs.rm(root,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
