// Optional real Chromium test of the actual mobile UI with local HTTP API fixtures.
// CHROMIUM_EXECUTABLE=/path/to/chromium node tests/test_experience_ui.cjs
const {chromium}=require('playwright');
const fs=require('node:fs/promises'), path=require('node:path');
const assert=require('node:assert/strict');
const site='http://tenmiyuka.test', web=path.join(__dirname,'..','web');
const sourceId='conversation1', msg='Я предпочитаю короткие ответы.', evidence='По делу, без предисловий.';
const entry={experienceId:'exp1',kind:'preference',text:msg,quote:evidence,sourceId,messageId:8,status:'pending'};
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
  try {
    let safe=false, accepted=false, dismissed=false; const writes=[];
    const page=await browser.newPage({viewport:{width:390,height:750}});
    const errors=[];page.on('pageerror',e=>errors.push(String(e)));
    await page.route('**/*',async r=>{
      const u=new URL(r.request().url());assert.equal(u.origin,site);
      const key=u.pathname;
      if(['/','/chat.js','/memory.js','/style.css'].includes(key)){
        const file=key==='/'?'index.html':key.slice(1);
        return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
      }
      if(key==='/favicon.ico')return r.fulfill({status:204});
      let result={};
      const notes=accepted?[{memoryId:'saved1',kind:'fact',text:msg,version:1}]:[];
      switch(key){
        case '/health': result={database:{status:'ready'},instance:'local-fixture'};break;
        case '/api/state': result={safe,offline:!safe,key:'none',files:[],chats:[{id:sourceId,title:'Формат ответов'}]};break;
        case '/api/history':result={messages:[]};break;
        case '/api/draft-get':result={draft:{id:sourceId,rev:0,text:'',requestId:'',sentText:''}};break;
        case '/api/experience-list':result={entries:accepted||dismissed?[]:[entry],more:false};break;
        case '/api/memory-search':result={entries:notes,more:false};break;
        case '/api/experience-accept':
        case '/api/experience-dismiss':
        case '/api/experience-restore':
          assert(!safe);assert.deepEqual(r.request().postDataJSON(),{experienceId:'exp1'});writes.push(key);
          if(key.endsWith('accept'))accepted=true;
          else dismissed=key.endsWith('dismiss'); result={entry};break;
        default:throw Error('Unexpected request: '+key);
      }
      await r.fulfill({json:result});
    });
    async function open(){
      await page.goto(site);await page.waitForFunction(()=>window.TenMemory && document.querySelector('#server').textContent.includes('работает'));
      await page.locator('#panel').click();await page.locator('#memoryPanel > summary').click();await page.locator('#experienceReview > summary').click();
    }
    await open();
    const card=page.locator('.experienceCard');
    assert((await card.innerText()).includes(evidence));assert((await card.innerText()).includes('Формат ответов'));
    assert.equal(await card.getByRole('checkbox').count(),0);
    assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
    await card.getByRole('button',{name:'Не сохранять'}).click();
    await page.getByRole('button',{name:'Отменить скрытие'}).click();
    await page.getByRole('button',{name:'В память: '+msg}).click();
    const saved=page.getByRole('checkbox',{name:'Приложить к запросу: '+msg});
    await saved.waitFor();assert(!await saved.isChecked());assert(await saved.isDisabled());
    assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
    assert.deepEqual(writes,['/api/experience-dismiss','/api/experience-restore','/api/experience-accept']);
    // Safe-mode instance can read pending suggestions without the ability to write.
    safe=true;accepted=false;await open();
    assert.equal(await card.getByRole('button').count(),0);
    assert((await card.innerText()).includes(evidence));
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=390));
    assert.equal(errors.length,0,errors.join('\n'));
    console.log('PASS mobile experience review: offline local accept, dismiss/undo, source quote, no auto-selection or cloud, read-only safe mode.');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
