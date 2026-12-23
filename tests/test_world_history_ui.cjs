// Browser-level check of local-only actions, exact recurring-search consent
// and actual diffs. The fixture rejects every route not named in this contract.
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
 try{
  for(const width of [320,390,1440]){
   const page=await browser.newPage({viewport:{width,height:820}}),errors=[];page.on('pageerror',e=>errors.push(String(e)));
   await page.setContent('<html lang="ru"><body><textarea id="private">НЕ ОТПРАВЛЯТЬ ЧАСТНЫЙ ЧЕРНОВИК</textarea><dialog id="worldDialog" open><details id="worldKnowledge"><summary>Знания</summary></details></dialog></body></html>');
   await page.addStyleTag({path:path.resolve(__dirname,'../web/style.css')});
   await page.addScriptTag({path:path.resolve(__dirname,'../web/world_history.js')});
   await page.evaluate(()=>{
    let watch=null,deleted=false;
    const s={worldHistory:false,safe:false,offline:false};window.s=s;
    const note={historyId:17,query:'Северное сияние',provider:'searxng',destination:'https://search.example.org/public/search',language:'ru',
      checkedAt:'2026-03-16T08:00:00Z',origin:'manual',monitorable:true,changes:{baseline:false,added:0,changed:1,removed:0}};
    const source=(excerpt)=>({title:'Полярное сияние',url:'https://example.org/article',excerpt,publisher:'Издание',kind:'page-extract',sourceDate:'2026-03-15'});
    const before=source('Старая формулировка.'),after=source('Новый отрывок: <img src=x onerror=alert(1)>');
    window.calls=[];window.confirms=[];window.approve=true;window.confirm=m=>{window.confirms.push(m);return window.approve;};
    const request=async(r,b={})=>{
     window.calls.push({r,b});switch(r){
      case 'world-history':return b.historyId?{entry:{...note,sources:[after],diff:[{type:'changed',url:after.url,before,after}]}}:
        {entries:deleted?[]:b.beforeId?[{...note,historyId:15,monitorable:false}]:[note],more:!deleted&&!b.beforeId,nextBeforeId:b.beforeId?null:17};
      case 'world-topics':return {topics:watch?[watch]:[],maxTopics:5,checksToday:0,maxChecksPerDay:3};
      case 'world-topic-save':watch={...note,...b,topicId:2,lastHistoryId:17,status:b.schedule==='off'?(watch?'paused':'favorite'):'active',lastStatus:'new'};return {topic:watch};
      case 'world-topic-remove':watch=null;return {};
      case 'world-history-delete':deleted=true;return {};
      default:throw Error('Unexpected request '+r);
     }
    };
    window.TenWorldHistory.init({request,getState:()=>s});
   });
   assert.equal(await page.locator('#worldHistory').count(),0);
   await page.evaluate(()=>{window.s.worldHistory=true;window.TenWorldHistory.init();window.TenWorldHistory.onOpen();});
   assert.deepEqual(await page.evaluate(()=>window.calls),[]);
   const outer=page.locator('#worldHistory'), watch=page.locator('#worldWatch');
   await outer.locator(':scope > summary').click();await page.locator('.worldHistoryRow summary').first().waitFor();
   await page.getByText('Показать ещё',{exact:true}).click();
   await page.waitForFunction(()=>document.querySelectorAll('.worldHistoryRow').length===2);
   const row=page.locator('.worldHistoryRow').first();
   await row.locator(':scope > summary').click();await row.getByText('Что изменилось · 1',{exact:true}).click();
   await row.getByText('Старая формулировка.',{exact:true}).waitFor();await row.getByText('Новый отрывок: <img src=x onerror=alert(1)>',{exact:true}).first().waitFor();
   assert.equal(await page.locator('#worldHistory img').count(),0);
   await row.getByText('В избранное или наблюдать',{exact:true}).click();
   assert.equal(await row.locator('select').inputValue(),'off');
   await row.locator('select').selectOption('weekly');
   await page.evaluate(()=>window.approve=false);await row.getByRole('button',{name:'Разрешить проверки'}).click();
   assert.equal(await page.evaluate(()=>window.calls.some(x=>x.r==='world-topic-save')),false);
   const evidence=await page.evaluate(()=>window.confirms.at(-1));for(const word of ['Северное сияние','SearXNG','https://search.example.org/public/search','Раз в неделю'])assert(evidence.includes(word));
   await page.evaluate(()=>window.approve=true);await row.getByRole('button',{name:'Разрешить проверки'}).click();
   await page.waitForFunction(()=>document.getElementById('worldHistoryStatus').innerText.includes('Расписание сохранено'));
   let wire=(await page.evaluate(()=>window.calls.filter(x=>x.r==='world-topic-save')))[0].b;
   assert.deepEqual(wire,{historyId:17,query:'Северное сияние',provider:'searxng',destination:'https://search.example.org/public/search',language:'ru',schedule:'weekly',confirmed:true});
   await watch.locator(':scope>summary').click();await watch.getByText('Настроить тему',{exact:true}).click();
   await watch.locator('select').selectOption('off');await watch.getByRole('button',{name:'Приостановить проверки'}).click();
   await page.waitForFunction(()=>window.calls.some(x=>x.r==='world-topic-save'&&x.b.schedule==='off'&&x.b.topicId===2));
   await watch.getByText('Последний снимок',{exact:true}).click();await watch.getByText('Что изменилось · 1',{exact:true}).waitFor();
   assert(await outer.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'History overflow at '+width);
   assert(await page.locator('#worldDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1),'Dialog overflow at '+width);
   await page.evaluate(()=>{s.offline=true;return window.TenWorldHistory.refresh();});
   await watch.getByText('Настроить тему',{exact:true}).click();assert.equal(await watch.locator('option[value=daily]').evaluate(e=>e.disabled),true);
   await watch.getByRole('button',{name:'Убрать из избранного'}).click();await watch.getByText(/Без твоего разрешения/).waitFor();
   await row.locator(':scope>summary').click();await row.getByRole('button',{name:'Удалить снимок'}).click();
   await page.locator('#worldHistoryList').getByText(/Здесь появятся/).waitFor();
   assert(!JSON.stringify(await page.evaluate(()=>window.calls)).includes('НЕ ОТПРАВЛЯТЬ'));assert.deepEqual(errors,[]);
   await page.close();
  }console.log('PASS public history, escaping, auditable watch consent/cancel, quota, pause, offline delete, 320/390/1440.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
