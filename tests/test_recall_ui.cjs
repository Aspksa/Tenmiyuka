// Optional Chromium smoke of real UI with local API fixtures. No provider or API key.
// CHROMIUM_EXECUTABLE=/path/to/chromium node tests/test_recall_ui.cjs
const {chromium}=require('playwright');
const fs=require('node:fs/promises'), path=require('node:path'), assert=require('node:assert/strict');
const site='http://127.0.0.1:62141', web=path.join(__dirname,'..','web');
const note={memoryId:'id-note',version:7,kind:'fact',text:'На дату 2026-12-01: Первый факт <img>. Последняя строка\nне сокращена.',freshness:{state:'dated',label:'Сведения на указанную дату; не доказательство текущего состояния.',date:'2026-12-01'}};
const manual={memoryId:'id-manual',version:4,kind:'lesson',text:'Актуально до 2020-01-01: Выбранная вручную память.',freshness:{state:'expired',label:'Указанный срок действия истёк; текущая актуальность не подтверждена.',date:'2020-01-01'}};
const turn={conversationId:'old',userId:8,assistantId:9,digest:'stable-test-digest',text:'Пользователь: точные слова.\nТэнмиюка: '+('Длинная строка. '.repeat(130))+'Конец цитаты.'};
const {text:ignored,...ref}=turn;
async function smoke(browser,width){
  const page=await browser.newPage({viewport:{width,height:800}});
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTimezoneOverride',{timezoneId:width===390?'Asia/Vladivostok':'America/Caracas'});
  const eastMinutes=width===390?600:-240;
  const prompts=[],errors=[],sends=[],lookups=[],statusReads=[];
  let fail=false,drop=false,mode='match',gate=null;
  let stored={id:'now',rev:0,text:'',requestId:'',sentText:''};
  const data={safe:false,offline:false,key:'session',windows:false,chats:[{id:'now',title:'Текущий диалог'}],files:[]};
  const replies=[];
  page.on('pageerror',err=>errors.push(String(err)));
  page.on('dialog',d=>{prompts.push(d.message()); return d.accept();});
  await page.route('**/*',async r=>{
    const u=new URL(r.request().url());assert.equal(u.origin,site);
    const key=u.pathname;
    if(['/','/chat.js','/memory.js','/style.css'].includes(key)){
      const file=key==='/'?'index.html':key.slice(1);
      return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
    }
    const body=r.request().method()==='POST'?r.request().postDataJSON():{};
    let result={};
    switch(key){
      case '/favicon.ico':return r.fulfill({status:204});
      case '/health':result={database:{status:'ready'},instance:'local-fixture'};break;
      case '/api/state':result=data;break;
      case '/api/models':result={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};break;
      case '/api/history':result={messages:replies};break;
      case '/api/draft-get':result={draft:stored};break;
      case '/api/draft-save':stored={...body,rev:stored.rev+1};result={draft:stored};break;
      case '/api/experience-list':result={entries:[],more:false};break;
      case '/api/memory-search':result={entries:[manual],more:false};break;
      case '/api/recall-preview':
        lookups.push(body);if(gate) await gate;
        if(fail)return r.abort('failed');
        result=mode==='match'?{memories:[note],turns:[turn]}:{memories:[],turns:[]};break;
      case '/api/send':
        sends.push(body);
        replies.push({role:'user',content:body.text},{role:'assistant',content:'Ответ принят',model:body.model});
        if(drop)return r.abort('failed');
        result={id:'now',answer:'Ответ принят',chats:data.chats};break;
      case '/api/request-status':
        statusReads.push(body.requestId);result={status:'complete',result:{id:'now',answer:'Ответ принят',chats:data.chats}};break;
      default:throw Error('Unexpected request: '+key);
    }
    await r.fulfill({json:result});
  });
  const clickSend=()=>page.locator('#send').click();
  const dialog=page.locator('#recallDialog'),input=page.locator('#text');
  async function side(open){
    if(width<=780) await page.locator(open?'#panel':'#closeSide').click();
  }
  async function checkToggle(checked,withManual=false){
    await side(true);
    const m=page.locator('#memoryPanel');if(!(await m.evaluate(el=>el.open)))await page.locator('#memoryPanel > summary').click();
    await page.locator('#autoRecall').setChecked(checked);
    if(withManual) await page.getByRole('checkbox',{name:'Приложить к запросу: '+manual.text}).check();
    await side(false);
  }
  try{
    await page.goto(site);await input.fill('Что мы решили раньше?');
    await clickSend();
    await dialog.waitFor();
    assert.deepEqual(await dialog.locator('pre').allTextContents(),[note.text,turn.text]);
    assert((await dialog.locator('h3').allTextContents()).some(t=>t.includes(note.freshness.label)));
    assert.equal(await dialog.locator('img').count(),0);
    assert(await dialog.evaluate(el=>el.scrollWidth===el.clientWidth));
    assert.deepEqual(lookups[0],{text:'Что мы решили раньше?',id:'now',offsetMinutes:eastMinutes,model:'fake/model'});
    await dialog.getByRole('button',{name:'Отмена',exact:true}).click();
    assert.equal(await input.inputValue(),'Что мы решили раньше?');assert.equal(sends.length,0);
    await clickSend();await dialog.getByRole('button',{name:'Отправить',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
    assert.equal(prompts.length,0); assert.equal(sends.length,1);
    assert.deepEqual(sends[0].memory,[{memoryId:note.memoryId,version:7}]);assert(sends[0].memoryConfirmed);
    assert.deepEqual(sends[0].recall,[ref]);assert(sends[0].recallConfirmed);assert(!JSON.stringify(sends[0]).includes(note.text));
    assert(!JSON.stringify(sends[0]).includes(turn.text));
    await checkToggle(true,true);await input.fill('Другой вопрос');await clickSend();
    await dialog.waitFor();
    const shown=(await dialog.locator('pre').allTextContents()).join('\n');
    assert(shown.includes(manual.text));assert(shown.includes(manual.freshness.label));assert(!shown.includes(note.text));assert(shown.includes(turn.text));
    await dialog.getByRole('button',{name:'Отключить подбор'}).click();assert.equal(sends.length,1);
    const cnt=lookups.length;
    drop=true;await clickSend();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
    assert.equal(sends.length,2);assert.equal(lookups.length,cnt);
    assert.deepEqual(statusReads,[sends[1].requestId]);
    assert.equal(prompts.length,1);assert(prompts[0].includes(manual.text));assert(prompts[0].includes(manual.freshness.label));
    assert.deepEqual(sends[1].memory,[{memoryId:manual.memoryId,version:4}]);assert(!('recall' in sends[1]));
    drop=false;mode='none';await checkToggle(true);await input.fill('Привет');await clickSend();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
    assert.equal(sends.length,3);assert.equal(prompts.length,1);assert(!('memory' in sends[2]));assert(!('recall' in sends[2]));
    fail=true;await input.fill('Проверка ошибки');await clickSend();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('подбор недоступен'));
    assert.equal(sends.length,3);assert.equal(await input.inputValue(),'Проверка ошибки');
    fail=false;mode='match';let release;gate=new Promise(resolve=>{release=resolve;});
    const before=lookups.length;await clickSend();await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Подбираю'));
    await input.evaluate(el=>{el.value='Другая редакция';el.dispatchEvent(new Event('input'));});
    release();await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('изменились'));
    assert.equal(lookups.length,before+1);assert.equal(sends.length,3);assert.equal(errors.length,0,errors.join('\n'));
    // Includes both a send without auto recall and lost-reply recovery. The device
    // offset is not a UTC timestamp or an IANA zone/location name in the send body.
    assert.deepEqual(sends.map(s=>s.offsetMinutes),[eastMinutes,eastMinutes,eastMinutes]);
    await clickSend();await dialog.waitFor();
    await cdp.send('Emulation.setTimezoneOverride',{timezoneId:'Asia/Kathmandu'});
    await dialog.getByRole('button',{name:'Отправить',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('изменились'));
    assert.equal(sends.length,3);assert.equal(await input.inputValue(),'Другая редакция');
    await clickSend();await dialog.waitFor();
    assert.equal(lookups.at(-1).offsetMinutes,345);
    await dialog.getByRole('button',{name:'Отправить',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
    assert.equal(sends.length,4);assert.equal(sends[3].offsetMinutes,345);
    assert.deepEqual(statusReads,[sends[1].requestId]);
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
  try {for(const w of [390,1440])await smoke(browser,w);console.log('PASS 390/1440: recall consent, exact previews, manual selection, disable/cancel, stale edit, zero-match, lost reply, local failure, signed UTC offsets and stale timezone, no provider calls.');}
  finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
