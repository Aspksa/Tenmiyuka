// Optional real-browser UI test. Requires Playwright + a local Chromium executable.
// CHROMIUM_EXECUTABLE=... node tests/test_draft_ui.cjs ; Cloud.ru is stubbed.
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {once} = require('node:events');
const dir = path.resolve(__dirname,'..');
const fixture = `
import sys, shutil, pathlib
import main, storage, cloudru
root = pathlib.Path(sys.argv[1])
shutil.copytree(main.ROOT / 'web',root / 'web',dirs_exist_ok=True)
main.ROOT=root
main.DB=storage.Database(root)
main.DB.initialize()
def cloud(key,payload=None):
    if payload is None: return {"data":[{"id":"fake/model","metadata":{"is_billable":False}}]}
    with (root/"calls").open("a") as out: out.write("x")
    return {"choices":[{"finish_reason":"stop","message":{"content":"Ответ из локальной заглушки"}}]}
cloudru.request=cloud
def stream(key,model,messages,emit):
    answer=cloud(key,{"model":model,"messages":messages,"stream":True})["choices"][0]["message"]["content"]
    emit(answer)
    return answer
cloudru.complete_stream=stream
s=main.create_server()
print(s.server_port,flush=True)
s.serve_forever()
`;
async function launch(root) {
  const child=spawn(process.env.PYTHON || 'python3',['-c',fixture,root],{cwd:dir,stdio:['ignore','pipe','inherit']});
  const [addr]=await once(child.stdout,'data');
  return {child,url:'http://127.0.0.1:'+String(addr).trim()};
}
(async () => {
  const tmp=await fs.mkdtemp(path.join(os.tmpdir(),'tenmiyuka-draft-'));
  let browser,server;
  try {
    server=await launch(tmp);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,
      args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
    const context=await browser.newContext({viewport:{width:1100,height:800}});
    const page=await context.newPage();
    const prompts=[];
    page.on('dialog',d=>{prompts.push(d.message()); return d.accept();});
    page.on('pageerror',err=>console.error('page error:',err.message));
    await page.goto(server.url);
    const input=page.locator('#text');
    await input.fill('Я предпочитаю короткие ответы.');
    await page.waitForFunction(()=>document.querySelector('#draftStatus').textContent.includes('сохранён'));
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#text').value==='Я предпочитаю короткие ответы.');
    // This fixture deliberately tests a session key (on Windows the default is DPAPI persistence).
    await page.locator('#remember').uncheck();
    await page.locator('#key').fill('test-key-not-real');
    await page.locator('#connect').click();
    await page.waitForFunction(()=>!document.querySelector('#send').disabled);
    const memText='Сохранить историю локально';
    await page.locator('#memoryPanel > summary').click();
    await page.getByText('Добавить запись',{exact:true}).click();
    await page.getByLabel('Текст записи').fill(memText);
    await page.getByRole('button',{name:'Сохранить на ПК'}).click();
    const pick=page.getByRole('checkbox',{name:'Приложить к запросу: '+memText});
    await pick.check();
    assert.equal(await page.evaluate(()=>window.TenMemory.payload().memory.length),1);
    // Server saves; browser cannot see its reply or first status lookup.
    await page.route('**/api/send',async route=>{
      const response=await route.fetch();
      assert.equal(response.status(),200,await response.text());
      await route.abort('failed');
    });
    await page.route('**/api/request-status',route=>route.abort('failed'));
    await page.locator('#send').click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Исход отправки'));
    assert(prompts.some(p=>p.includes('Факт: '+memText)));
    assert.equal(await input.inputValue(),'Я предпочитаю короткие ответы.');
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
    // Restart local server on another port: no page-local recovery state is required.
    const prev=server.child; const exit=once(prev,'exit'); prev.kill(); await exit;
    server=await launch(tmp);
    await page.unroute('**/api/send');
    await page.unroute('**/api/request-status');
    await page.goto(server.url);
    await page.waitForFunction(()=>document.querySelector('#messages').textContent.includes('Ответ из локальной заглушки'));
    assert.equal(await input.inputValue(),'');
    assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
    // The local turn was committed once, including its automatically detected preference.
    await page.locator('#memoryPanel > summary').click();
    await page.locator('#experienceReview > summary').click();
    await page.getByRole('button',{name:/В память: Пользователь о предпочтении/}).click();
    await page.getByRole('checkbox',{name:/Приложить к запросу: Пользователь о предпочтении/}).waitFor();
    assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
    await input.fill('Черновик первого чата');
    await page.locator('#new').click();
    await page.waitForFunction(()=>document.querySelector('#title').textContent==='Новый диалог');
    assert.equal(await input.inputValue(),'');
    await input.fill('Черновик нового');
    await page.locator('#historyButton').click();
    await page.locator('#threads button').first().click();
    await page.waitForFunction(()=>document.querySelector('#text').value==='Черновик первого чата');
    await page.locator('#new').click();
    await page.waitForFunction(()=>document.querySelector('#text').value==='Черновик нового');
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#text').value==='Черновик нового');
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
    // A new conversation can recall the last saved one, but only after its full
    // local preview is accepted. Cancel leaves both the draft and call count.
    await page.locator('#key').fill('test-key-not-real');
    await page.locator('#connect').click();
    await page.waitForFunction(()=>!document.querySelector('#send').disabled);
    await input.fill('На чём мы остановились?');
    await page.locator('#send').click();
    const recall=page.locator('#recallDialog');
    await recall.waitFor();
    assert((await recall.locator('#recallProof').textContent()).includes('Я предпочитаю короткие ответы.'));
    await recall.getByRole('button',{name:'Отмена',exact:true}).click();
    assert.equal(await input.inputValue(),'На чём мы остановились?');
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
    await page.locator('#send').click();
    await recall.getByRole('button',{name:'Отправить',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Ответ сохранён'));
    assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'xx');
    console.log('PASS: drafts, restart, lost reply, local past-chat preview and cancellation.');
  } finally {
    if(browser) await browser.close();
    if(server?.child.exitCode===null && !server.child.killed) {
      const exit=once(server.child,'exit');server.child.kill();await exit;
    }
    await fs.rm(tmp,{recursive:true,force:true});
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
