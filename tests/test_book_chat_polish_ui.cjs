// Windows clipboard encodes line breaks as CRLF; compare all other characters exactly.
const nativeClipboardText = text => process.platform === 'win32' ? text.replace(/\r\n/g, '\n') : text;
// Real browser, loopback-only intercepted pages/JSON. No token, provider or generated answers.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62149',web=path.join(__dirname,'..','web');
const source='В дальнем конце зала остановились часы. '.repeat(5)+'\n\n'+
  '— Вы слышали бой?\nПро себя: «Я не уверена: *пятый* или шестой удар».\n— '+
  'Никто не обернулся, — ответила королева.\n\n'+'*Убрала ключ в карман.*\n\n'+
  'Мирай подождала, пока за последним гостем затворится дверь, и только тогда решилась заговорить.';
const narrated='Королева вернулась в пустой зал, остановилась около окна и вслушалась в шорох листьев. '.repeat(2)+'\n\n'+
   'Вчера здесь спорили до хрипоты. Сегодня на спинке кресла осталась только позабытая шаль. '.repeat(2);
const literal='Точная запись:\n— Введите команду.\n— Повторите проверку.\n'+
  'Пример вывода: *данные* и _подчёркивание_. '.repeat(6)+'\n<script type="mock">test</script>';
const rows=[['user','Продолжи нашу сцену.'],['assistant',source],['user','Напиши следующую главу'],['assistant',narrated],
  ['user','Процитируй дословно.'],['assistant',literal],
  ['user','Сцена: в саду'],['assistant','Она прикрыла калитку.'],
  ['user','Дальше'],['assistant','— Останься.\nПро себя: «Не торопись».\n*Она убрала ключ.*'],
  ['user','Теперь мы в библиотеке.'],['assistant','Мирай вернула книгу на полку.'],
  ['user','Проверь код'],['assistant','*точная строка*'],
  ['user','Дальше'],['assistant','Открой папку с проектом.'],
  ['user','Сцена: она вспомнила, что никогда не была в саду'],['assistant','— Помню.'],
  ['user','Продолжай'],['assistant','Оставила записку.'],
  ['user','Напиши новую сцену.\nМесто сцены: Мост над озером'],['assistant','Она шла медленно.']].map(([role,content])=>({role,content,model:'fixture/old'}));
async function go(browser,width){
 const context=await browser.newContext({viewport:{width,height:800},permissions:['clipboard-read','clipboard-write']});
 try{
  const page=await context.newPage(),errors=[],picks=[],lookups=[],sent=[];
  let draft={id:'now',rev:0,text:'',requestId:'',sentText:''};
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('**/*',async r=>{
    const u=new URL(r.request().url());assert.equal(u.origin,site);
    if(['/','/chat.js','/style.css','/memory.js'].includes(u.pathname)){
      const file=u.pathname==='/'?'index.html':u.pathname.slice(1);
      return r.fulfill({body:await fs.readFile(path.join(web,file)),contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript'});
    }
    const body=r.request().method()==='POST'?r.request().postDataJSON():{};
    if(u.pathname==='/api/select'){picks.push(body.model);return r.fulfill({json:{selected:body.model}});}
    if(u.pathname==='/api/draft-save'){draft={...body,rev:draft.rev+1};return r.fulfill({json:{draft}});}
    if(u.pathname==='/api/recall-preview'){lookups.push(body);return r.fulfill({json:{memories:[{kind:'lesson',memoryId:'b'.repeat(32),version:1,
      matchType:width<780?'transfer_lead':'reported_result',text:'Сначала один проверяемый шаг.'}],turns:[]}});}
    if(u.pathname==='/api/send'){sent.push(body);return r.fulfill({status:400,json:{error:'No provider in fixture'}});}
    const fixtures={'/health':{database:{status:'ready'},instance:'fixture'},'/api/state':{safe:false,offline:false,key:'session',files:[],chats:[{id:'now',title:'Сцена'}]},
      '/api/models':{selected:'',key:'session',models:[{id:'fixture/new'},{id:'fixture/spare'}]},'/api/history':{messages:rows},'/api/draft-get':{draft},
      '/api/experience-list':{entries:[]},'/api/memory-search':{entries:[],more:false}};
    if(u.pathname==='/favicon.ico')return r.fulfill({status:204});
    assert(Object.hasOwn(fixtures,u.pathname),u.pathname);return r.fulfill({json:fixtures[u.pathname]});
  });
  await page.goto(site);await page.waitForFunction(()=>!document.querySelector('#models').disabled);
  const books=page.locator('article.assistant p');assert.equal(await books.count(),11);
  const articles=page.locator('article.assistant');
  assert.equal(await articles.nth(3).locator('.sceneDivider').getAttribute('data-label'),'Сад');
  assert.equal(await articles.nth(4).locator('.sceneDivider').count(),0);
  assert.equal(await books.nth(4).locator('.bookThought').textContent(),'«Не торопись»');
  assert.equal(await books.nth(4).locator('.bookSpeech').count(),1);
  assert.equal(await books.nth(4).locator('.stageAction').count(),1);
  assert.equal(await articles.nth(5).locator('.sceneDivider').getAttribute('data-label'),'Библиотека');
  assert.equal(await books.nth(6).locator('*').count(),0);
  assert(!(await books.nth(7).getAttribute('class')));
  assert.equal(await articles.nth(8).locator('.sceneDivider').getAttribute('data-label'),'Сцена');
  assert.equal(await articles.nth(10).locator('.sceneDivider').getAttribute('data-label'),'Мост над озером');
  assert.equal(await articles.nth(10).locator('.sceneDivider').textContent(),'');
  assert.equal(await page.evaluate(()=>Boolean(readingScene('Дальше').active)),false);
  assert.equal(await books.nth(0).textContent(),source);assert.equal(await books.nth(1).textContent(),narrated);
  assert(await books.nth(0).evaluate(n=>n.classList.contains('bookProse')));
  assert(await books.nth(1).locator('.bookParagraphStart').count());
  assert.deepEqual(await books.nth(0).locator('.stageAction').allTextContents(),['Убрала ключ в карман.']);
  assert.deepEqual(await books.nth(0).locator('.bookThought').allTextContents(),['«Я не уверена: *пятый* или шестой удар»']);
  assert.equal(await books.nth(0).locator('.bookSpeech').count(),2);
  assert.equal(await books.nth(2).textContent(),literal);assert.equal(await books.nth(2).locator('*').count(),0);
  assert(await books.nth(1).evaluate(n=>n.offsetWidth<=n.parentElement.clientWidth+1 && n.querySelector('.bookParagraphStart') &&
    parseFloat(getComputedStyle(n.querySelector('.bookParagraphStart')).marginInlineStart)>0));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await books.nth(0).evaluate(n=>{const r=document.createRange();r.selectNodeContents(n);getSelection().removeAllRanges();getSelection().addRange(r);});
  await page.keyboard.press('Control+c');assert.equal(nativeClipboardText(await page.evaluate(()=>navigator.clipboard.readText())),source);
  await page.locator('#text').fill('Продолжим?');assert(await page.locator('#send').isDisabled());
  if(width<780)await page.locator('#panel').click();
  assert.equal(await page.locator('#models').inputValue(),'');
  assert.equal(await page.locator('#models option:checked').textContent(),'Выберите модель');
  assert.equal(picks.length,0);await page.locator('#models').selectOption('fixture/spare');
  await page.waitForFunction(()=>!document.querySelector('#send').disabled);
  if(width<780)await page.locator('#closeSide').click();
  assert.deepEqual(picks,['fixture/spare']);await page.locator('#send').click();
  await page.locator('#recallDialog[open]').waitFor();
  assert.equal(lookups[0].model,'fixture/spare');
  assert((await page.locator('#recallProof').textContent()).includes(width<780?'применимость здесь ещё не проверена':'с этой моделью вы отметили, что совет помог'));
  await page.keyboard.press('Escape');assert.equal(sent.length,0);assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try{for(const width of [390,1440])await go(browser,width);console.log('PASS 390/1440: inline book measure and thought attribution, exact copy and literal text, explicit catalog selection, scoped recall confirmation.');}
 finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
