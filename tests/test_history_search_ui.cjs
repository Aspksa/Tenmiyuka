// Actual Chromium, local API fixtures only. No Cloud.ru calls.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const web=path.join(__dirname,'..','web'),site='http://127.0.0.1:62142';
const first='a'.repeat(32), second='b'.repeat(32);
const chats=[{id:first,title:'Текущий диалог'},{id:second,title:'Про автодром'}];
const quote='Фрагмент прошлого диалога · 2026-12-01\nПользователь: Вождение на автодроме.\nТэнмиюка: Удачи! <img src=x>';
const found={conversationId:second,userId:2,assistantId:3,text:quote,localDate:'2026-12-01',matchType:'concept'};
const draft=id=>({id,rev:0,text:'',requestId:'',sentText:''});
async function test(browser,width){
  const context=await browser.newContext({viewport:{width,height:820},timezoneId:'Asia/Vladivostok'});
  try{
    const page=await context.newPage(), requests=[], errors=[];page.on('pageerror',err=>errors.push(String(err)));
    await page.route('**/*',async r=>{
      const u=new URL(r.request().url());assert.equal(u.origin,site);
      if(['/','/chat.js','/memory.js','/style.css'].includes(u.pathname)){
        const file=u.pathname==='/'?'index.html':u.pathname.slice(1);
        return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
      }
      if(u.pathname==='/favicon.ico')return r.fulfill({status:204});
      const b=r.request().postDataJSON();requests.push([u.pathname,b]);
      switch(u.pathname){
        case '/health':return r.fulfill({json:{database:{status:'ready'},instance:'search-fixture'}});
        case '/api/state':return r.fulfill({json:{safe:true,offline:true,key:'none',files:[],chats}});
        case '/api/draft-get':return r.fulfill({json:{draft:draft(b.id)}});
        case '/api/history':return r.fulfill({json:{messages:b.id===second?[{role:'user',content:'Вождение на автодроме.',messageId:2},{role:'assistant',content:'Удачи!',messageId:3}]:[{role:'user',content:'Привет'},{role:'assistant',content:'Привет!'}]}});
        case '/api/history-search':
          assert.equal(b.offsetMinutes,600);
          if(b.query==='медленный'){await new Promise(r=>setTimeout(r,550));return r.fulfill({json:{turns:[{...found,text:'СТАРЫЙ РЕЗУЛЬТАТ'}],more:false}}).catch(()=>{});}
          return r.fulfill({json:{turns:b.query==='вождение'?[found]:[],more:false,status:b.query==='вождение'?'found':'not-found'}});
        default:throw Error(u.pathname);
      }
    });
    await page.goto(site);await page.locator('article.assistant').waitFor();
    await page.locator('#historyButton').click();await page.locator('#historySearch').fill('медленный');await page.waitForTimeout(300);
    await page.locator('#historySearch').fill('вождение');await page.locator('.historyMatch').waitFor();
    assert.equal(await page.locator('.historyMatch').textContent(),quote);await page.waitForTimeout(650);
    assert.equal(await page.locator('.historyMatch').textContent(),quote);
    assert.equal(await page.locator('.historyMatch img').count(),0);
    assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
    await page.locator('.historyMatch').click();await page.locator('article[data-message-id="2"]').waitFor();
    assert.equal(await page.locator('#title').textContent(),'Про автодром');
    assert.equal(await page.evaluate(()=>document.activeElement?.dataset.messageId),'2');
    assert(requests.some(([url,b])=>url==='/api/history'&&b.id===second&&b.includeIds===true));
    await page.locator('#historyButton').click();await page.locator('#historySearch').fill('нет такого');
    await page.waitForFunction(()=>document.querySelector('#historySearchStatus').textContent.includes('Это не доказывает'));
    await page.locator('#historySearch').fill('');assert.equal(await page.locator('#threads .row').count(),2);
    await page.locator('#closeHistory').click();
    assert.equal(requests.filter(([url])=>url==='/api/send').length,0);assert.deepEqual(errors,[]);
  }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [390,1440])await test(browser,width);console.log('PASS 390/1440: local search, stale results, safe literal rendering, focus exact source, no send.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
