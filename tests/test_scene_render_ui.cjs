// Windows clipboard encodes line breaks as CRLF; compare all other characters exactly.
const nativeClipboardText = text => process.platform === 'win32' ? text.replace(/\r\n/g, '\n') : text;
// Optional real Chromium test. No network backend or real conversation content.
// CHROMIUM_EXECUTABLE=/path/to/chromium node tests/test_scene_render_ui.cjs
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62141',web=path.join(__dirname,'..','web');
const action1='Медленно протягивает ладонь.',action2='Смотрит в окно',action3='Делает паузу\nи кивает.';
const plain=[
 '— Это обычный диалог, — говорит она.',
 'Больше здесь ничего не меняется. Работаем с main_test.js.',
 '2 * 3 = 6; 2*3*4; *.txt, *temp*.txt, /usr/*/file, \\*буквально\\*.',
 '**жирный** и ***тройной***, file_name_part, * слово *, *незакрыто',
 '`*код* с _разметкой_` и ``код с ` и *звёздами*``.',
 '```py','*файл* vs _переменная_','```',
 '~~~~js','*ещё код*','~~~~',
 '    *строка кода*',
 '<b>Теги тоже текст</b><img alt="строка" src="none">',
 '*Незакрытый абзац','', 'Следующий абзац*'
].join('\n');
const text='*'+action1+'*\n— Спасибо. _'+action2+'_, потом молчит.\n\n*'+action3+'*\n'+plain;
const full=[{role:'user',content:'*пишу буквально*'},{role:'assistant',content:text,model:'fixture'}];
const ids={id:'now',title:'Сцена'};
async function test(browser,width){
 const context=await browser.newContext({viewport:{width,height:800},permissions:['clipboard-read','clipboard-write']});
 try{
  const page=await context.newPage();const errors=[];const routes=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('**/*',async r=>{
    const u=new URL(r.request().url());assert.equal(u.origin,site);routes.push(u.pathname);
    if(['/','/chat.js','/memory.js','/style.css'].includes(u.pathname)){
      const file=u.pathname==='/'?'index.html':u.pathname.slice(1);
      return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});
    }
    const fixture={'/health':{database:{status:'ready'},instance:'local-fixture'},'/api/state':{safe:true,offline:true,key:'none',files:[],chats:[ids]},
      '/api/history':{messages:full},'/api/draft-get':{draft:{id:'now',rev:0,text:'',requestId:'',sentText:''}}};
    if(u.pathname==='/favicon.ico')return r.fulfill({status:204});
    assert(Object.hasOwn(fixture,u.pathname),u.pathname);
    return r.fulfill({json:fixture[u.pathname]});
  });
  await page.goto(site);const prose=page.locator('article.assistant p');await prose.waitFor();
  assert.equal(await prose.textContent(),text);
  assert.deepEqual(await prose.locator('em').allTextContents(),[action1,action2,action3]);
  assert.equal(await page.locator('article.user em').count(),0);
  assert.equal(await page.locator('article.user p').textContent(),full[0].content);
  assert.equal(await prose.locator('img,b,script').count(),0);
  assert.equal(await prose.locator('[aria-hidden=true]').count(),6);
  assert(await prose.locator('em').first().evaluate(n=>getComputedStyle(n).fontStyle==='italic'));
  assert(await prose.locator('.stageMark').first().evaluate(n=>parseFloat(getComputedStyle(n).fontSize)===0));
  assert(await prose.evaluate(n=>getComputedStyle(n).whiteSpace==='pre-wrap' && getComputedStyle(n).fontStyle==='normal'));
  assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
  assert(await page.locator('#scroll').evaluate(n=>n.scrollTop+n.clientHeight>=n.scrollHeight-2));
  await prose.evaluate(n=>{const r=document.createRange();r.selectNodeContents(n);const s=window.getSelection();s.removeAllRanges();s.addRange(r);});
  await page.keyboard.press('Control+c');
  assert.equal(nativeClipboardText(await page.evaluate(()=>navigator.clipboard.readText())),text);
  await page.reload();await prose.waitFor();assert.deepEqual(await prose.locator('em').allTextContents(),[action1,action2,action3]);
  assert(!routes.includes('/api/send'));assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try{for(const width of [390,1440])await test(browser,width);console.log('PASS 390/1440: safe scene actions, plain speech/code, native exact copy, line breaks, selection/history and scrolling.');}
 finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
