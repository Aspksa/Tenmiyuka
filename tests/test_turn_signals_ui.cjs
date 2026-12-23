// Windows clipboard encodes line breaks as CRLF; compare all other characters exactly.
const nativeClipboardText = text => process.platform === 'win32' ? text.replace(/\r\n/g, '\n') : text;
// Local Chromium fixture only: DOM receipt belongs to a verified completed reply, not a preview.
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const {chromium}=require('playwright'), web=path.join(__dirname,'..','web'),site='http://127.0.0.1:62147';
const story='Тэнмиюка подумала: «Печать не тронута».\n— Подождём, — ответила она.\n*Я закрыла книгу.*\n\n⁂\n\nСпустя час.\nДверь распахнулась.';
async function check(browser,width){
 const context=await browser.newContext({viewport:{width,height:800},reducedMotion:width===390?'reduce':'no-preference',permissions:['clipboard-read','clipboard-write']});
 try{
  const page=await context.newPage(), history=[], calls=[], errors=[];
  let draft={id:'now',rev:0,text:'',requestId:'',sentText:''}, sendCount=0,mode='fresh',lastResult;
  page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
  await page.route('**/*',async r=>{
    const u=new URL(r.request().url()),k=u.pathname;assert.equal(u.origin,site);
    if(['/','/style.css','/chat.js','/memory.js'].includes(k)){
      const f=k==='/'?'index.html':k.slice(1);
      return r.fulfill({body:await fs.readFile(path.join(web,f)),contentType:f.endsWith('html')?'text/html':f.endsWith('css')?'text/css':'text/javascript'});
    }
    const b=r.request().method()==='POST'?r.request().postDataJSON():{};calls.push(k);let result;
    switch(k){
      case '/favicon.ico':return r.fulfill({status:204});
      case '/health':result={database:{status:'ready'},instance:'test'};break;
      case '/api/state':result={safe:false,offline:false,key:'session',files:[],chats:[{id:'now',title:'Тест'}]};break;
      case '/api/models':result={models:[{id:'test'}],selected:'test',key:'session'};break;
      case '/api/history':result={messages:history.map(({messageId,...row})=>b.includeIds?{messageId,...row}:row)};break;
      case '/api/draft-get':result={draft};break;
      case '/api/draft-save':draft={...b,rev:draft.rev+1};result={draft};break;
      case '/api/experience-list':case '/api/memory-search':result={entries:[]};break;
      case '/api/recall-preview':result={memories:[{memoryId:'b'.repeat(32),version:1,kind:'fact',text:'Источник только в предпросмотре.'}],turns:[]};break;
      case '/api/send':{
        sendCount++;assert.equal(b.visualize,true);assert.equal(b.memoryConfirmed,true);
        const first=history.length+1;
        history.push({role:'user',content:b.text,model:'test',messageId:first},{role:'assistant',content:story,model:'test',messageId:first+1},
           {role:'user',content:'Соседняя вкладка',model:'test',messageId:first+2},{role:'assistant',content:'Другой ответ',model:'test',messageId:first+3});
        lastResult={id:'now',answer:story,turn:{assistant:{role:'assistant',messageId:first+1,content:story}},turnSignals:{assistantId:mode==='wrong'?first+3:first+1,memoryCount:1,recallCount:0,checkpoint:false,habitCandidate:true,reasoning:{kind:'compare'}}};
        if(mode==='drop')return r.abort('failed');
        result=lastResult;break;
      }
      case '/api/request-status':result={status:'complete',result:lastResult};break; // even a legacy server replay must not pulse
      default:throw Error('Unexpected '+k);
    }
    await r.fulfill({json:result});
  });
  const input=page.locator('#text'),dialog=page.locator('#recallDialog'),receipts=page.locator('.turnReceipts');
  async function send(){
    await input.fill('Напиши нашу сцену.');await page.locator('#send').click();await dialog.waitFor();
    assert.equal(await receipts.count(),0);await dialog.getByRole('button',{name:'Отправить',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
  }
  await page.goto(site);await input.fill('Проверить память');await page.locator('#send').click();await dialog.waitFor();
  assert.equal(await receipts.count(),0);await dialog.getByRole('button',{name:'Отмена',exact:true}).click();assert.equal(sendCount,0);
  await send();const article=page.locator('article[data-message-id="2"]'),p=article.locator('p');
  assert.equal(await article.locator('.contextReceipt').textContent(),'В запросе: 1 запись памяти');
  assert.equal(await article.locator('.habitReceipt').textContent(),'Предложена новая привычка');
  assert.equal(await page.locator('article[data-message-id="4"] .turnReceipts').count(),0);
  assert.equal(await article.locator('.reasoningReceipt').isVisible(),false);await article.locator('.messageActions summary').click();assert.equal(await article.locator('.reasoningReceipt').textContent(),'Локальная подготовка: сопоставление заданных критериев');assert(await article.locator('.reasoningReceipt').isVisible());await page.keyboard.press('Escape');
  const animation=await article.locator('.habitReceipt').evaluate(el=>getComputedStyle(el,'::before').animationName);
  assert.equal(animation,width===390?'none':'confirmedHabitPulse');
  assert.deepEqual(await p.locator('.bookCut').allTextContents(),['⁂','Спустя час.']);assert.equal(await p.locator('.bookThought').textContent(),'«Печать не тронута»');
  assert.equal(await p.locator('.bookSpeech').textContent(),'— Подождём,');
  assert.equal(await p.textContent(),story);await p.evaluate(el=>{const r=document.createRange();r.selectNodeContents(el);const s=getSelection();s.removeAllRanges();s.addRange(r);});
  await page.keyboard.press('Control+c');assert.equal(nativeClipboardText(await page.evaluate(()=>navigator.clipboard.readText())),story);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.equal(await page.evaluate(()=>signalLabels({visualize:true,memory:[{}]}, {assistantId:2,memoryCount:1,recallCount:0,checkpoint:false,habitCandidate:false})),null);
  await page.reload();await input.waitFor();assert.equal(await receipts.count(),0);assert.equal(await page.locator('.reasoningReceipt').count(),0);
  mode='wrong';await send();assert.equal(await receipts.count(),0);assert.equal(await page.locator('.reasoningReceipt').count(),0);
  mode='drop';await send();assert.equal(await receipts.count(),0);assert.equal(await page.locator('.reasoningReceipt').count(),0);
  assert.equal(sendCount,3);assert.equal(calls.filter(k=>k==='/api/request-status').length,1);assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try{for(const width of [390,1440])await check(browser,width);console.log('PASS 390/1440: exact completed-turn receipts, no preview/replay/mismatched signals, reduced motion and unchanged literary text.');}
 finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
