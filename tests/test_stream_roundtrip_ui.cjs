// Real Chromium + actual local HTTP/SQLite server; only Cloud.ru is stubbed.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'), fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),{once}=require('node:events');
const dir=path.resolve(__dirname,'..');
const fixture=`
import sys,shutil,pathlib,time
import main,storage,cloudru
root=pathlib.Path(sys.argv[1]);shutil.copytree(main.ROOT/'web',root/'web',dirs_exist_ok=True)
main.ROOT=root;main.DB=storage.Database(root);main.DB.initialize()
def cloud(key,payload=None):
    if payload is None: return {'data':[{'id':'fake/model','metadata':{'is_billable':False}}]}
    raise AssertionError('A streaming request must not be reissued as a legacy call')
def stream(key,model,messages,emit):
    with (root/'calls').open('a') as f: f.write('x')
    first='*Я развернула письмо.*'
    emit(first)
    while not (root/'finish').exists(): time.sleep(.025)
    last=first+'\\n\\n— Слушаю, хозяин.'
    emit(last[len(first):])
    return last
cloudru.request=cloud;cloudru.complete_stream=stream
s=main.create_server();print(s.server_port,flush=True);s.serve_forever()
`;
(async()=>{
 const tmp=await fs.mkdtemp(path.join(os.tmpdir(),'ten-stream-'));let browser,server;
 try{
  server=spawn(process.env.PYTHON||'python3',['-c',fixture,tmp],{cwd:dir,stdio:['ignore','pipe','inherit']});const [addr]=await once(server.stdout,'data');const url='http://127.0.0.1:'+String(addr).trim();
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
  const page=await browser.newPage({viewport:{width:1100,height:800}});const errors=[];const routes=[];page.on('pageerror',err=>errors.push(String(err)));page.on('dialog',d=>d.accept());page.on('request',req=>routes.push(new URL(req.url()).pathname));
  await page.goto(url);await page.locator('#key').fill('test-key-not-real');await page.locator('#connect').click();
  await page.locator('#text').fill('Давай сыграем сцену: мы в библиотеке.');await page.locator('#send').click();
  // The pending answer should visibly contain first text before the real server's
  // send is allowed to complete; history still must not show it as final.
  await page.waitForFunction(()=>document.querySelector('article.pending')?.textContent.includes('Я развернула письмо.'));
  assert.equal(await page.locator('article.assistant').count(),0);
  assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');
  assert(routes.includes('/api/request-progress'));
  await fs.writeFile(path.join(tmp,'finish'),'1');
  await page.waitForFunction(()=>document.querySelector('article.assistant')?.textContent.includes('Слушаю, хозяин.'));
  assert.equal(await page.locator('article.pending').count(),0);
  assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');await page.reload();
  await page.locator('article.assistant').waitFor();assert.equal(await page.locator('article.assistant p').textContent(),'*Я развернула письмо.*\n\n— Слушаю, хозяин.');
  assert.equal(await fs.readFile(path.join(tmp,'calls'),'utf8'),'x');assert.deepEqual(errors,[]);
  console.log('PASS actual local HTTP/SQLite: visible partial before completion, exact final stored, reload, one provider call.');
 }finally{if(browser)await browser.close();if(server){server.kill();await once(server,'exit').catch(()=>{});}await fs.rm(tmp,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
