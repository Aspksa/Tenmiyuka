// Optional real Chromium test. Only disposable local HTTP fixtures, no provider.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://tenmiyuka.test',web=path.join(__dirname,'..','web');
async function smoke(browser,width){
  let safe=false,confirmReplace=false,stale=true,version=4,valid=true,accepted=false,closed=false;
  const sourceId='conversation1',calls=[],reads=[],errors=[],confirmations=[];
  const old='Я предпочитаю короткие ответы.', next='Теперь мне удобнее подробные объяснения.';
  const ev=(id,kind,detail,text)=>({experienceId:id,kind,detail,text,quote:text,sourceId,messageId:8,status:'pending'});
  const preference=()=>({...ev('preference','preference',null,next),replacement:{memoryId:'old-note',version,text:old+' (версия '+version+')',valid}});
  const result=(detail,text)=>({...ev(detail,'feedback',detail,text),priorQuote:'Проверь настройки.'});
  const topic=()=>({...ev('topic','promise',null,'Я уточню, чем закончился ремонт.'),status:'accepted',closed});
  const rows=()=>[...(!accepted?[preference()]:[]),result('success','Сработало.'),result('failure','Не сработало.'),
    ev('joke','event','joke','Наша шутка про корону.'),ev('event','event','moment','Мы закончили первую главу.')];
  const page=await browser.newPage({viewport:{width,height:800}});
  page.on('pageerror',err=>errors.push(String(err)));
  page.on('dialog',d=>{confirmations.push(d.message());return confirmReplace?d.accept():d.dismiss();});
  await page.route('**/*',async r=>{
    const u=new URL(r.request().url());assert.equal(u.origin,site);const key=u.pathname;
    if(['/','/chat.js','/memory.js','/style.css'].includes(key)){
      const file=key==='/'?'index.html':key.slice(1);
      return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
    }
    const body=r.request().method()==='POST'?r.request().postDataJSON():{};
    let result={};
    switch(key){
      case '/favicon.ico':return r.fulfill({status:204});
      case '/health':result={database:{status:'ready'},instance:'local-fixture'};break;
      case '/api/state':result={safe,offline:!safe,key:'none',files:[],chats:[{id:sourceId,title:'Рабочие привычки'}]};break;
      case '/api/history':result={messages:[]};break;
      case '/api/draft-get':result={draft:{id:sourceId,rev:0,text:'',requestId:'',sentText:''}};break;
      case '/api/memory-search':result={entries:accepted?[{kind:'fact',text:next,memoryId:'old-note',version:6}]:[],more:false};break;
      case '/api/experience-list':reads.push(body.status);result={entries:body.status==='pending'?rows():
        body.status=== (closed?'closed':'open')?[topic()]:[],more:false};break;
      case '/api/experience-accept':
        assert(!safe);calls.push({key,body});assert.deepEqual(body,{experienceId:'preference',replace:{memoryId:'old-note',version}});
        if(stale){stale=false;version++;valid=false;return r.fulfill({status:409,json:{error:'Версия изменилась'}});}
        assert(valid);accepted=true;result={entry:preference()};break;
      case '/api/experience-close':
      case '/api/experience-reopen':
        assert(!safe);calls.push({key,body});assert.deepEqual(body,{experienceId:'topic'});closed=key.endsWith('-close');result={entry:topic()};break;
      default:throw Error('Unexpected request: '+key);
    }
    return r.fulfill({json:result});
  });
  async function open(){
    await page.goto(site);await page.waitForFunction(()=>window.TenMemory && document.querySelector('#server').textContent.includes('работает'));
    if(width<=780)await page.locator('#panel').click();
    await page.locator('#memoryPanel > summary').click();await page.locator('#experienceReview > summary').click();
  }
  try{
    await open();const candidates=page.locator('#experienceReview');
    const card=candidates.locator('article').filter({hasText:'Изменилось предпочтение'});
    for(const text of ['Что помогло','Что не помогло','Своя шутка','Важный момент','Рабочие привычки'])
      assert((await candidates.innerText()).includes(text));
    assert.deepEqual(await card.locator('blockquote').allTextContents(),[old+' (версия 4)',next,next]);
    await card.getByRole('button',{name:'Подтвердить замену: '+next}).click();
    assert.equal(calls.length,0);
    confirmReplace=true;await card.getByRole('button',{name:'Подтвердить замену: '+next}).click();
    await card.getByText('Прежняя запись уже изменилась или удалена.',{exact:false}).waitFor();
    assert.equal(await card.getByRole('button',{name:'Подтвердить замену: '+next}).count(),0);
    valid=true;await page.evaluate(()=>window.TenMemory.refresh());
    await card.getByRole('button',{name:'Подтвердить замену: '+next}).click();
    await page.getByRole('checkbox',{name:'Приложить к запросу: '+next}).waitFor();
    assert.deepEqual(calls.map(c=>c.body.replace.version),[4,5]);assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
    assert(!reads.includes('open') && !reads.includes('closed'));
    await page.locator('#growthShelf > summary').click();const shelf=page.locator('#growthShelf');
    await shelf.getByRole('button',{name:'Закрыть тему: '+topic().quote}).click();
    await shelf.getByText('Тема закрыта в журнале.',{exact:false}).waitFor();
    await shelf.getByRole('button',{name:'Вернуть в открытые: '+topic().quote}).click();
    await shelf.getByText('Тема снова открыта.',{exact:true}).waitFor();
    assert(!closed);assert.deepEqual(calls.slice(-2).map(c=>c.key),['/api/experience-close','/api/experience-reopen']);
    assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
    assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});assert.equal(errors.length,0,errors.join('\n'));
    safe=true;accepted=false;await open();await page.locator('#growthShelf > summary').click();
    await shelf.getByText(topic().quote,{exact:true}).waitFor();
    assert.equal(await shelf.getByRole('button').count(),0);assert.equal(await card.getByRole('button').count(),0);
    assert.deepEqual(confirmations.map(s=>s.match(/версии (\d+)/)[1]),['4','4','5']);
  }finally{await page.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
  try {for(const w of [390,1440])await smoke(browser,w);console.log('PASS 390/1440 growth: exact source, classified outcomes, local topic close/reopen, stale preference conflict, confirmed replacement and no auto-selection.');}
  finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
