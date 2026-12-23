// Real Chromium with local-only fixtures. Tests exact version revocation without a model call.
const {chromium}=require('playwright');const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62146',web=path.join(__dirname,'..','web'),cid='a'.repeat(32),trait='b'.repeat(32),lesson='c'.repeat(32);
const history=[{version:2,when:'2026-12-23T04:00:00Z',current:true,sourceAvailable:true,quote:'Тэнмиюка ценит точность.',sourceTitle:'Дневник'},
{version:1,when:'2026-12-20T04:00:00Z',current:false,sourceAvailable:true,quote:'Это подходило характеру.',priorQuote:'Как персонаж, я ценю <img src=bad> ясность.'}];
const row={memoryId:trait,version:2,action:'changed',when:'2026-12-23T04:00:00Z',category:'character',characterFacet:'value',importance:'ordinary',evidence:'confirmed_fiction',current:true,text:'Художественная черта Тэнмиюки',sourceTitle:'Дневник',characterHistory:history};
const decision={memoryId:'e'.repeat(32),version:1,action:'created',when:'2026-12-23T04:05:00Z',category:'event',evidence:'confirmed_fiction',current:true,text:'Художественная сценическая запись',decisionKind:'scene-decision',decision:{choice:'Проверить карту',reason:'Дорога была незнакомой',outcome:'Нашли правильный путь',revision:null}};
const habit={experienceId:'f'.repeat(32),status:'pending',detail:'observed-habit',kind:'preference',sourceId:cid,messageId:21,sourceValid:true,quote:'Вторая поправка',text:'Задавай один вопрос за раз.',habitSources:[{messageId:17,priorMessageId:16,quote:'Первая поправка <img src=bad>',model:'fake/model'},{messageId:21,priorMessageId:20,quote:'Вторая поправка',model:'fake/model'}]};
const evolution={scanned:24,branches:{character:2,wisdom:1,understanding:1,humor:0},patterns:[{kind:'questions',label:'Повтор вопросов <img src=bad>',count:2,suggestion:'Задавай один вопрос за раз.',sources:[{messageId:17},{messageId:21}],state:'candidate',proposalId:habit.experienceId}],trials:[{memoryId:lesson,version:3,model:'fake/model',label:'Один вопрос за ответ',before:{checked:2,met:0,exceeded:2},after:{checked:2,met:1,exceeded:1},review:true,reason:'Проверить привычку',reviewAdvice:{kind:'format',action:'Попробовать один вопрос',evidence:[{answerId:24,feedbackId:25}]}}],limited:true};
const trial={memoryId:lesson,version:3,answerId:24,promptId:23,model:'fake/model',text:'Один вопрос за ответ',formatCheck:'one_question_limit_exceeded',rating:'dislike',outcome:'unknown'};
async function test(browser,width){
 const context=await browser.newContext({viewport:{width,height:820}});const calls=[];let revoked=false,accepted=false;
 try{
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url());assert.equal(u.origin,site);const k=u.pathname;
  if(['/','/chat.js','/memory.js','/style.css'].includes(k)){const file=k==='/'?'index.html':k.slice(1);return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});}
  if(k==='/favicon.ico')return r.fulfill({status:204});const body=r.request().postDataJSON();calls.push(k);let result;
  switch(k){
   case '/health':result={database:{status:'ready'},instance:'growth-fixture'};break;
   case '/api/state':result={safe:false,offline:false,key:'session',windows:true,ledger:true,files:[],chats:[{id:cid,title:'Дневник'}]};break;
   case '/api/models':result={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};break;
   case '/api/history':result={messages:[{role:'user',content:'Привет'},{role:'assistant',content:'Здравствуй.'}]};break;
   case '/api/draft-get':result={draft:{id:cid,rev:0,text:'',requestId:'',sentText:''}};break;
   case '/api/memory-search':result={entries:[],more:false};break;
   case '/api/experience-list':result={entries:body.status==='pending'&&!accepted?[habit]:[],more:false};break;
   case '/api/experience-accept':assert.deepEqual(body,{experienceId:habit.experienceId});accepted=true;result={entry:{...habit,status:'accepted'}};break;
   case '/api/memory-ledger':result={entries:[row,decision],more:false,evolution,lessonTrials:{entries:revoked?[]:[trial],more:false}};break;
   case '/api/memory-revoke':assert.deepEqual(body,{memoryId:lesson,version:3});revoked=true;result={removed:true};break;
   default:throw Error(k);
  }return r.fulfill({json:result});
 });
 await page.goto(site);await page.locator('article.assistant').waitFor();if(width<=780)await page.locator('#panel').click();
 await page.locator('#memoryPanel > summary').click();assert(!calls.includes('/api/memory-ledger'));
 await page.locator('#memoryLedger > summary').click();await page.getByText('Дерево развития',{exact:true}).waitFor();assert.equal(await page.locator('.evolutionBranch').count(),4);await page.getByText('Повторяющиеся наблюдения',{exact:true}).click();await page.getByText(evolution.patterns[0].label,{exact:true}).waitFor();await page.getByText(evolution.patterns[0].suggestion,{exact:true}).waitFor();await page.getByText(decision.decision.outcome,{exact:true}).waitFor();await page.getByText('Сравнение до и после',{exact:true}).click();await page.getByText('До: проверено 2 · выполнено 0 · превышено 2',{exact:true}).waitFor();await page.getByText('Стоит пересмотреть: Проверить привычку',{exact:true}).waitFor();await page.getByText('Попробовать один вопрос',{exact:true}).waitFor();await page.getByText('Локальных наблюдений об обменах: 24',{exact:true}).waitFor();
 await page.locator('#experienceReview > summary').click();await page.getByText('Новая привычка из опыта',{exact:true}).waitFor();await page.getByText(habit.habitSources[0].quote,{exact:true}).waitFor();assert.equal(await page.locator('#experienceReview img').count(),0);await page.locator('#experienceReview').getByRole('button',{name:'В память: '+habit.text}).click();await page.waitForFunction(()=>!document.querySelector('#experienceReview'));assert(accepted);await page.getByText('Попробовать один вопрос',{exact:true}).waitFor();assert(await page.locator('details[data-growth=trials]').evaluate(e=>e.open));await page.getByText('Хроника характера',{exact:true}).waitFor();
 assert(!await page.getByText(history[1].priorQuote,{exact:true}).isVisible());await page.getByText('Хроника характера',{exact:true}).click();
 await page.getByText(history[1].priorQuote,{exact:true}).waitFor();assert.equal(await page.locator('#memoryLedger img').count(),0);
 await page.getByText('Проверка формы: больше одного вопроса',{exact:true}).waitFor();await page.getByText('Отозвать урок',{exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('.lessonTrialCard'));assert(revoked);assert(!calls.includes('/api/send'));
 assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [390,1440])await test(browser,width);console.log('PASS 390/1440: automatic habit proposal source review, local accept, preserved open tree, advice and exact-version revoke, no cloud or auto-selection.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
