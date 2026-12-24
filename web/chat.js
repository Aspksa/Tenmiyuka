'use strict';
const $ = id => document.getElementById(id);
let token, state, models = [], selected = '', current = '', busy = false, connected = false;
let permission = '', loading = false, localBusy = false, sendInFlight = false;
let historyPage={nextBeforeId:null,nextAfterId:null};
let readingMode=false,readerPanelWasOpen=false,bookmarkWriting=false,letterWriting=false,letterUnread=0;
// Drafts live beside the histories in the local database, not in this origin's
// localStorage: the BAT may choose a new port on every launch.
let draft = null, saveTask = null, saveTimer = 0, saveError = '', recoveryState = '';
const memory = () => window.TenMemory;
const emptyDraft = id => ({id, rev:0, text:'', requestId:'', sentText:''});
const snapshot = () => ({id:current, rev:draft.rev, text:$('text').value,
  requestId:draft.requestId, sentText:draft.sentText});
const sameDraft = (a,b) => a && b && a.id === b.id && a.text === b.text &&
  a.requestId === b.requestId && a.sentText === b.sentText;
let saved = null;
const dirty = () => draft && !state?.safe && !sameDraft(snapshot(),saved);
function draftStatus(label) {
  $('draftStatus').textContent = label;
}
async function flushDraft() {
  clearTimeout(saveTimer);
  if (!draft || state.safe) return;
  if (saveTask) { await saveTask; if (dirty()) return flushDraft(); return; }
  if (!dirty()) return;
  const item = snapshot();
  saveError = '';
  draftStatus('Сохраняю…');
  saveTask = request('draft-save',item).then(({draft:stored}) => {
    saved = stored;
    draft.rev = stored.rev;
    draftStatus(item.text ? 'Черновик сохранён на этом компьютере' : '');
  }).catch(error => {
    saveError = error.message || 'Ошибка сохранения';
    draftStatus('Не сохранено: ' + saveError);
    throw error;
  }).finally(() => { saveTask = null; });
  await saveTask;
  if (dirty()) return flushDraft();
}
function scheduleDraft() {
  if (!draft || state.safe) return;
  saveError = '';
  clearTimeout(saveTimer);
  draftStatus('Есть несохранённый текст');
  saveTimer = setTimeout(() => flushDraft().catch(() => {}),220);
}
window.addEventListener('beforeunload',event => {
  if (dirty()) { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('pagehide',() => {
  if (dirty() && !saveTask) request('draft-save',snapshot(),true).catch(() => {});
});
document.addEventListener('visibilitychange',() => {
  if (document.visibilityState === 'hidden' && dirty()) flushDraft().catch(() => {});
});

const mobile = () => matchMedia('(max-width:780px)').matches;
const blocked = () => !state || state.safe || state.offline;
const files = () => Array.from($('choices').querySelectorAll('input:checked'), el => el.value);

function note(text = '', id = 'notice') {
  $(id).textContent = text;
  $(id).hidden = !text;
  if(id==='notice')$(id).classList.toggle('letterNotice',text==='Получено письмо от Тэнмиюки.');
}
let panelOpen=!mobile();
function panel(open) {
  panelOpen=Boolean(open);
  $('side').classList.toggle('open', panelOpen);
  document.querySelector('main').classList.toggle('panelClosed',!mobile() && !panelOpen);
  $('panel').setAttribute('aria-expanded', String(panelOpen));
  document.querySelector('.chat').inert = mobile() && panelOpen;
  if (!panelOpen && (mobile() || $('side').contains(document.activeElement))) $('panel').focus();
  resizeComposer();
}
// Anchor a visible message when changing the reading measure, not a raw
// scroll position that may point to a different paragraph after reflow.
function setReaderMode(enabled){
  enabled=Boolean(enabled);if(readingMode===enabled)return;
  const scroll=$('scroll'),rect=scroll.getBoundingClientRect(),atEnd=nearBottom();
  const anchor=[...$('messages').children].find(el=>!el.hidden&&el.getBoundingClientRect().bottom>rect.top);
  const displaced=anchor?anchor.getBoundingClientRect().top-rect.top:null;
  if(enabled){readerPanelWasOpen=panelOpen;panel(false);}
  readingMode=enabled;document.body.classList.toggle('readerMode',enabled);
  $('readerToggle').setAttribute('aria-pressed',String(enabled));
  $('readerToggle').setAttribute('aria-label',enabled?'Выйти из режима чтения':'Режим чтения');
  $('readerToggle').title=enabled?'Вернуться к переписке':'Режим чтения';
  $('readerToggle').querySelector('span').textContent=enabled?'К чату':'Чтение';
  if(!enabled){panel(!mobile()&&readerPanelWasOpen);resizeComposer();}
  // Layout has changed synchronously; preserve the first visible article.
  if(atEnd)toLatest();else if(anchor&&displaced!==null&&anchor.isConnected){
    scroll.scrollTop+=anchor.getBoundingClientRect().top-scroll.getBoundingClientRect().top-displaced;latestState();
  }
}
$('readerToggle').onclick=async()=>{
  await run(async()=>{
    const desired=!readingMode;
    if(!state.safe){await flushDraft();const r=await request('scene-reader',{enabled:desired});
      if(r?.enabled!==desired)throw Error('Не удалось сохранить режим чтения.');state.sceneReader=r.enabled;}
    setReaderMode(desired);
  },'readerStatus');
  $('readerToggle').focus({preventScroll:true});
};
function setup() {
  panel(true);
  $('side').scrollTop = 0;
  if (!$('keys').hidden) $('key').focus();
  else if (connected && !selected) $('models').focus();
  else $('refresh').focus();
}
function controls() {
  const hasKey = state && state.key !== 'none';
  const ready = connected && selected && !blocked();
  $('connect').disabled = busy || localBusy || blocked() || !$('key').value.trim();
  $('key').disabled = busy || blocked();
  $('remember').disabled = busy || blocked() || !state.windows;
  $('models').disabled = busy || localBusy || blocked() || !connected;
  $('refresh').disabled = busy || localBusy || blocked() || !hasKey;
  $('streamOption').hidden = state?.streaming!==true;
  $('streamAnswer').disabled = busy || blocked() || state?.streaming!==true;
  const replying=replyDraft($('text').value);
  const webQuery=state?.worldResearch===true&&!blocked()&&worldIntent($('text').value);
  $('worldButton').hidden=state?.worldResearch!==true;
  $('worldButton').disabled=busy||localBusy||worldWorking||Boolean(draft?.requestId);
  $('send').disabled = busy || localBusy || worldWorking || !draft || Boolean(draft.requestId) || (!ready&&!webQuery) || !$('text').value.trim() || Boolean(replying&&!replying.text.trim());
  $('text').disabled = !draft || !state || state.safe || busy;
  $('project').disabled = $('autoRecall').disabled = busy || blocked();
  $('attach').disabled = busy || blocked();
  $('new').disabled = busy || localBusy || worldWorking || !state;
  $('historyButton').disabled = worldWorking || localBusy || !state || (busy&&!sendInFlight);
  $('lettersButton').hidden=state?.queenLetters!==true;
  $('lettersFilter').querySelector('option[value=unread]').hidden=state?.queenCorrespondence!==true;
  $('lettersButton').disabled=worldWorking||localBusy||letterWriting||!state||(busy&&!sendInFlight);
  for(const button of $('messages').querySelectorAll('.letterOpen,.letterFavorite'))button.disabled=letterWriting||localBusy||(busy&&!sendInFlight)||(state?.safe&&button.classList.contains('letterFavorite'));
  for(const button of $('messages').querySelectorAll('.letterReply,.letterReadFull,.letterParent')){
    button.disabled=busy||localBusy||letterWriting||(button.classList.contains('letterReply')&&(state?.safe||Boolean(draft?.requestId)));
    if(button.classList.contains('letterReadFull'))button.hidden=readingMode;
    if(button.classList.contains('letterReply'))button.hidden=state?.queenCorrespondence!==true;
  }
  $('readerToggle').hidden=state?.sceneBookmarks!==true;
  $('readerToggle').disabled=busy||localBusy||!state;
  $('sceneMarks').hidden=state?.sceneBookmarks!==true;
  for(const pin of $('messages').querySelectorAll('.sceneBookmark'))pin.disabled=bookmarkWriting||Boolean(state?.safe)||localBusy||(busy&&!sendInFlight);

  $('replace').disabled = busy || blocked();
  $('forget').disabled = localBusy || !state || state.safe || (busy&&!sendInFlight);
  $('activeModel').textContent = ready ? 'Модель' : '';
  $('activeModel').title=ready?selected:'';$('activeModel').setAttribute('aria-label',ready?'Модель: '+selected+'. Открыть список моделей':'Выбрать модель');$('activeModel').hidden=!ready;$('activeModel').disabled=busy;
  $('olderPage').disabled=$('newerPage').disabled=busy;
  $('attached').textContent = files().length ? 'Файлов ' + files().length : 'Файлы';
  $('setup').hidden = Boolean(ready || blocked());
  $('setupLabel').textContent = connected && !selected ? 'Выбрать модель' : hasKey ? 'Настроить Cloud.ru' : 'Подключить Cloud.ru';
  $('hint').textContent = !state ? 'Запуск приложения…' : state.safe ? 'Резервный режим. История доступна для чтения.' :
    state.offline ? 'Офлайн-режим. Для чата перезапустите без -Offline.' :
    ready ? 'Задайте вопрос или выберите файлы проекта.' : connected ? 'Выберите модель в настройках, чтобы продолжить.' : 'Подключите Cloud.ru, чтобы начать диалог.';
  $('recoveryBar').hidden = !draft?.requestId;
  $('checkResult').disabled = $('releaseRequest').disabled = busy || !draft?.requestId;
  $('releaseRequest').hidden = state?.safe || !['unknown','not_found','deleted','rejected'].includes(recoveryState);
  const info = models.find(m => m.id === selected);
  $('billing').textContent = ready ? (info?.billable === false ? 'По данным каталога модель бесплатная.' :
    'Cloud.ru может списать средства за генерацию ответа.') : connected ? 'Модель не выбрана. Запрос не будет отправлен.' : 'Модели загрузятся после подключения.';
  $('connection').classList.toggle('ok', Boolean(ready));
  $('connection').textContent = state?.safe ? 'Только чтение' : state?.offline ? 'Офлайн' :
    loading ? 'Загрузка моделей…' : ready ? 'Подключено · моделей ' + models.length :
    connected ? 'Каталог загружен · выберите модель' : hasKey ? 'Ключ есть, каталог недоступен' : 'Нет подключения';
}
function keyView() {
  const saved = state.key !== 'none';
  $('keys').hidden = saved;
  $('saved').hidden = !saved;
  $('storeMode').textContent = state.key === 'windows' ? 'Ключ сохранён в Windows' : 'Ключ действует до остановки сервера';
  $('remember').checked = state.windows;
  $('connect').textContent = saved ? 'Заменить и подключить' : 'Подключить';
}
async function request(action, data = {}, keepalive = false, signal = undefined) {
  const response = await fetch('/api/' + action, {
    method:'POST', headers:{'Content-Type':'application/json','X-Tenmiyuka':token},
    body:JSON.stringify(data), cache:'no-store', keepalive, signal
  });
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(result.error || 'Операция недоступна.'),{status:response.status});
  return result;
}
async function run(fn, target = 'notice') {
  if (busy) return;
  busy = true;
  note('', target);
  controls();
  try { await fn(); }
  catch (error) {
    const message = error instanceof TypeError ? 'Нет связи с приложением. Проверьте запуск Tenmiyuka.' : error.message;
    note(message, target);
    if (target === 'cloudError') panel(true);
  } finally { busy = false; loading = false; controls(); }
}
// These local operations don't start or replay a provider call. During an
// in-flight turn the main send lock remains held; only the backend's safe
// forget/delete-other paths are available, not switching/composing a chat.
async function runLocal(fn,target='notice'){
  if(!busy)return run(fn,target);
  if(!sendInFlight||localBusy)return;
  localBusy=true;controls();
  try{await fn();}catch(e){note(e.message||'Локальная операция недоступна.',target);}
  finally{localBusy=false;controls();}
}
function catalog(data) {
  models = data.models;
  selected = models.some(m=>m.id===data.selected) ? data.selected : '';
  state.key = data.key;
  connected = models.length>0;
  $('models').replaceChildren(...models.map(m => new Option(m.id, m.id)));
  if (!selected) {
    const prompt=new Option(connected?'Выберите модель':'Нет доступных моделей','');
    prompt.disabled=true; $('models').prepend(prompt);
  }
  $('models').value = selected;
  keyView();
}
async function refresh() {
  loading = true;
  connected = false;
  controls();
  catalog(await request('models'));
}
$('key').oninput = controls;
$('keys').onsubmit = event => {
  event.preventDefault();
  run(async () => {
    loading = true;
    controls();
    const key = $('key').value.trim();
    $('key').value = '';
    const data = await request('connect', {key, remember:$('remember').checked});
    permission = '';
    catalog(data);
    note();
    if(mobile() && selected) panel(false);
  }, 'cloudError');
};
$('replace').onclick = () => {
  $('keys').hidden = !$('keys').hidden;
  $('key').value = '';
  if (!$('keys').hidden) $('key').focus();
  controls();
};
$('forget').onclick = () => {
  if (!confirm('Удалить ключ Cloud.ru из приложения? История диалогов сохранится.'+(busy?' Уже отправленный запрос может завершиться; это не отмена генерации.':''))) return;
  runLocal(async () => {
    await request('forget');
    permission = '';
    $('key').value = '';
    catalog({models:[], selected:'', key:'none'});
  },'cloudError');
};
$('refresh').onclick = () => run(refresh,'cloudError');
$('models').onchange = () => run(async () => {
  try {
    const pick=$('models').value;
    if (!pick || !models.some(m=>m.id===pick)) return;
    const chosen=(await request('select', {model:pick})).selected;
    selected=chosen===pick ? chosen : '';
    permission = '';
  } finally { $('models').value = selected; }
},'cloudError');

// A deliberately small renderer, not HTML or a general Markdown interpreter.
// Indices refer to the unmodified answer; code, unmatched marks and bare speech
// stay literal. Never carry an action across an empty paragraph or code region.
function actionRanges(text) {
  const ranges=[];
  let opened=null, fence='', codeTicks=0, quote='';
  const before=c=>c==='' || /[\s\[({«“„"'—–:;!?,]/u.test(c);
  const after=c=>c==='' || /[\s\])}»”’"'.!?…,;:—–]/u.test(c);
  for(const match of text.matchAll(/[^\r\n]*(?:\r\n|[\r\n]|$)/g)) {
    const line=match[0].replace(/[\r\n]+$/,''), start=match.index;
    const mark=/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if(fence) {
      if(mark && mark[1][0]===fence[0] && mark[1].length>=fence.length && !mark[2].trim())fence='';
      continue;
    }
    if(!codeTicks && mark) { opened=null; fence=mark[1];continue; }
    if(!line.trim()) {opened=null;codeTicks=0;quote='';continue;}
    if(/^(?: {4}|\t| {0,3}>)/.test(line)) {opened=null;continue;}
    for(let i=0;i<line.length;) {
      const c=line[i];
      if(c==='\\' && !codeTicks){i+=2;continue;}
      if(!codeTicks) {
        if(quote) {if(c===quote) quote='';i++;continue;}
        if(c==='«' || c==='“' || (c==='"' && before(line[i-1] || ''))) {
          quote=c==='«'?'»':c==='“'?'”':'"';i++;continue;
        }
      }
      if(c==='`') {
        let j=i+1;while(line[j]===c)j++;
        const n=j-i; opened=null;
        if(!codeTicks)codeTicks=n;else if(codeTicks===n)codeTicks=0;
        i=j;continue;
      }
      if(codeTicks || (c!=='*' && c!=='_')) {i++;continue;}
      let j=i+1;while(line[j]===c)j++;
      if(j-i!==1) {opened=null;i=j;continue;}
      const prev=line[i-1] || '', next=line[j] || '';
      const word=/[\p{L}\p{N}]/u;
      if(opened && opened.mark===c && prev && !/\s/.test(prev) && after(next) &&
          !(next==='.' && word.test(line[j+1] || ''))) {
        ranges.push([opened.pos,start+i]);
        if(ranges.length>=512)return ranges;
        opened=null;
      } else if(before(prev) && /[\p{L}«“„"'—–]/u.test(next)){
        opened={mark:c,pos:start+i};
      } else {opened=null;}
      i=j;
    }
  }
  return ranges;
}
// Use a book measure only for clearly signposted, long prose. Plain work
// answers, lists, paths, code and quoted examples retain the normal chat face.
function bookLines(text,actions,explicitScene=false) {
  // Technical excerpts and quoted examples must look as typed, even when
  // their lines happen to start with a dash. Do not infer hidden thoughts.
  if((!explicitScene && text.length<240) || text.length>200000 || /[`]|^ {0,3}(?:~~~|#{1,6}\s|[-+*>]\s|\d+[.)]\s|\|)|^ {4}\S|^\t|https?:\/\/|<\/?[A-Za-z][^>\n]*>/m.test(text))return null;
  const lines=[];let voices=0,narration=false,previousEnd=0;
  for(const m of text.matchAll(/[^\r\n]+/g)){
    const line=m[0].trim();
    if(!line)continue;
    if(lines.length>=1024)return null; // bounded nodes, plain source fallback
    const newParagraph=/[\r\n]\s*[\r\n]/.test(text.slice(previousEnd,m.index).replace(/\r\n/g,'\n'));
    const thought=/^(?:(?:мысль|про себя|внутренний голос|(?:она|он|Тэнмиюка) (?:подумал[аи]?|сказал[аи]? про себя))[:：]\s*)?(«[^»]+»)/iu.exec(line);
    let kind='';
    if(explicitScene && /^(?:важный момент|ключевой момент|кульминация)\s*[:：]\s*\S/iu.test(line))kind='sceneFocus';
    else if(explicitScene && /^(?:⁂|···|✦|Спустя (?:минуту|час|день)\.|Некоторое время спустя\.|Несколько мгновений спустя\.|Прошло несколько минут\.|На следующее утро\.|Утром следующего дня\.|Поздним вечером\.|Тем временем\.|В это же время\.)$/iu.test(line))kind='bookCut';
    else if(thought && (thought[0]!==thought[1] ||
        /^[,.!?…:\s—–-]*(?:подумал(?:а)?|подумали|мелькнуло)(?=[,.!?\s]|$)/iu.test(line.slice(thought[0].length))))kind='bookThought';
    else if(/^[—–]\s+\S|^«[^»]+»[,.!?:\s—–-]*(?:сказал[аи]?|ответил[аи]?|спросил[аи]?)(?=[,.!?\s]|$)/iu.test(line))kind='bookSpeech';
    if(kind)voices++;
    else if(!/^([*_]|«|“|")/u.test(line) && /\p{L}/u.test(line))narration=true;
    const from=m.index,to=from+m[0].length;
    if(kind==='bookThought'){
      // Italicise the expressly labelled thought itself, not the attribution.
      const offset=from+m[0].indexOf(thought[1]);
      lines.push({from:offset,to:offset+thought[1].length,kind});
    }else if(kind==='bookSpeech' && explicitScene){
      // A clearly attributed, trailing reporting clause remains narration.
      // Keep ambiguous or interrupted dialogue intact instead of guessing.
      const said=/^([—–]\s+.+?[,!?…])\s+[—–]\s+(?:сказал[аи]?|ответил[аи]?|прошептал[аи]?|спросил[аи]?)\s+[^—–\n]+[.!?]?$/iu.exec(line);
      const offset=from+m[0].indexOf(line);
      lines.push({from:offset,to:said?offset+said[1].length:to,kind});
    }else if(kind || newParagraph && !/^([*_]|«|“|")/u.test(line)){
      lines.push({from,to,kind:kind || 'bookParagraphStart'});
    }
    previousEnd=to;
  }
  return ((voices>=2 && (narration || actions)) || (voices && actions && /\n\s*\n/.test(text)) ||
    (explicitScene && (voices || actions || narration)))?lines:null;
}
// Reader-only continuity is derived while rendering local visible turns, never
// from another thread or from the model's guesses. A noncontinuation resets it.
const sceneDisplay=new WeakMap(), renderedRows=new WeakMap();
function readingScene(prompt,previous) {
  const cue=prompt.trim().toLocaleLowerCase('ru').replace(/ё/g,'е');
  const literal=/^(?:процитируй|скопируй дословно|повтори дословно|покажи дословно|проверь код|объясни код|напиши код|переведи код)(?=[:.,!\s]|$)/u.test(cue);
  if(literal)return {literal:true};
  const tech=/(?:^|[^\p{L}])(?:unity|blender|obs|godot|блендер|код|рендер|скрипт|интерфейс|редактор)(?=$|[^\p{L}])/u.test(cue);
  const artifact=/^(?:в нашей (?:сцене|истории)[,: ]+)(?:напиши|покажи|прочитай|открой) (?:личное )?(письмо|запись в дневнике)(?=[:.,!\s]|$)/u.exec(cue);
  const editorial=!tech&&!/[«»"“”]/u.test(cue)&&!cue.includes('?');
  const flashBegin=editorial&&/^(?:(?:в нашей (?:сцене|истории)[,: ]+)?(?:(?:воспоминание|флешбэк)\s*[:：]\s*[^?]{1,420}|покажи воспоминание королевы))[.!]?$/u.test(cue)&&(Boolean(previous?.active)||/^в нашей (?:сцене|истории)[,: ]+/u.test(cue));
  const flashEnd=Boolean(previous?.active&&previous.flashback)&&editorial&&/^(?:возвращаемся в настоящее|вернись к текущей сцене|вернемся к настоящему)[.!]?$/u.test(cue);
  const focus=Boolean(previous?.active)&&editorial&&/^(?:важный момент\s*[:：]\s*[^?]{1,420}|выдели важный момент в сцене)[.!]?$/u.test(cue);
  const close=Boolean(previous?.active)&&editorial&&/^(?:заверши сцену(?: одним кадром)?|мягко заверши сцену|закончи сцену(?: на тихой ноте)?|напиши последнюю реплику и заверши сцену)[.!]?$/u.test(cue);
  const hold=Boolean(previous?.active)&&editorial&&/^(?:продолжи (?:в том же настроении|без смены места)|(?:оставь|сохрани) (?:то же настроение|место и настроение сцены)|не меняй (?:пока )?(?:место|настроение) сцены)[.!]?$/u.test(cue);
  const start=!tech&&Boolean(artifact||flashBegin||/^(?:сцена\s*[:：]|в нашей сцене(?=[:.,!\s]|$)|(?:давай )?(?:сыграем|разыграем|представим) (?:нашу |новую )?сцену(?=[:.,!\s]|$)|(?:напиши|продолжи|продолжай|пиши|опиши|покажи) (?:новую |эту |нашу |следующую |длинную )?(?:сцену|главу)(?=[:.,!\s]|$))/u.test(cue));
  // Only author-supplied setting labels, never a guess from model text or
  // incidental mention. The clock describes the fictional story, not the device.
  const first=prompt.trim().split(/\r?\n/,5);
  const placeLabel=/^(?:место(?: сцены)?|локация)\s*[:：]\s*([\p{L}][\p{L}\p{M} ’'-]{0,47})\s*[.!]?$/iu;
  const timeLabel=/^(?:время сцены|время в сцене)\s*[:：]\s*(утро|день|вечер|ночь|рассвет|закат|(?:[01]\d|2[0-3]):[0-5]\d)\s*[.!]?$/iu;
  const findLabel=pattern=>{const lines=start?first:first.slice(0,1);return lines.map(line=>pattern.exec(line)).find(Boolean)?.[1]?.trim()||'';};
  const place=findLabel(placeLabel),rawTime=findLabel(timeLabel);
  const time=rawTime?rawTime.charAt(0).toLocaleUpperCase('ru')+rawTime.slice(1).toLocaleLowerCase('ru'):'';
  const locations={'в саду':'Сад','в библиотеке':'Библиотека','в тронном зале':'Тронный зал',
    'в кузне':'Кузня','в покоях':'Покои','на площади':'Площадь','в деревне':'Деревня'};
  const exact=/^(?:(?:сцена|(?:давай )?сыграем сцену)\s*[:：]\s*|теперь мы |мы оказались |мы перешли |мы вернулись )(в саду|в библиотеке|в тронном зале|в кузне|в покоях|на площади|в деревне|в сад|в библиотеку|в тронный зал|в кузню|в деревню)[.!]?$/u.exec(first[0].toLocaleLowerCase('ru').replace(/ё/g,'е'));
  const destinations={'в сад':'Сад','в библиотеку':'Библиотека','в тронный зал':'Тронный зал','в кузню':'Кузня','в деревню':'Деревня'};
  const setting=place || (exact ? locations[exact[1]]||destinations[exact[1]] : '');
  const direction=/^(?:покажи сцену через (?:тишину|звук|свет|движение)|покажи сцену со стороны|покажи мысли королевы|отдели мысль королевы от реплики|сначала реплика, затем проза|сначала проза, затем короткий диалог|мягко заверши сцену|сверь монтаж сцены|от общего плана к крупному|покажи живую паузу в диалоге|чередуй мысли королевы и диалог|заверши сцену одним кадром)(?:[.!?])?$/u.test(cue);
  const next=Boolean(previous?.active&&!previous.close) && !tech&&(flashBegin||flashEnd||focus||close||hold||direction||/^в нашей сцене(?=[:.,!\s]|$)/u.test(cue)||/^(?:и (?:что )?дальше|дальше|а дальше|что дальше|продолж(?:и|ай|аем|им)|ещ[её](?: немного)?)(?:[\s.!?…]+)?$/u.test(cue) || Boolean(setting||time));
  if(!start && !next)return {};
  const returnFrame=flashBegin&&!previous?.flashback?{location:previous?.location||'',timeOfDay:previous?.timeOfDay||''}:previous?.returnFrame||null;
  const flashback=flashEnd?false:flashBegin||Boolean(previous?.flashback&&next);
  const location=setting || (flashEnd ? returnFrame?.location||'' : flashBegin&&!previous?.flashback ? '' : next || artifact ? previous?.location || '' : '');
  const timeOfDay=time || (flashEnd ? returnFrame?.timeOfDay||'' : flashBegin&&!previous?.flashback ? '' : next || artifact ? previous?.timeOfDay || '' : '');
  const newScene=/^(?:напиши|опиши|покажи) (?:новую|следующую) (?:сцену|главу)/u.test(cue);
  const boundary=!previous?.active || Boolean(setting && setting!==previous.location) || Boolean(time&&time!==previous.timeOfDay)||newScene||flashBegin||flashEnd;
  return {active:true,location,timeOfDay,boundary,explicitStart:start&&(!flashBegin||!previous?.active),close,focus,flashback,returnFrame:flashback?returnFrame:null,flashEnd,document:artifact?(artifact[1]==='письмо'?'letter':'diary'):null};
}
// A restrained text-only Markdown presentation. Keep original characters in
// textContent/native selection; never parse HTML, links, or arbitrary scripts.
function renderWorkMarkdown(node,text){
  if(text.length>200000||!/(?:^#{1,6}\s|\*\*[^*\n]+\*\*|^\s*[-+]\s)/m.test(text))return false;
  const lines=text.match(/[^\r\n]*(?:\r\n|\r|\n|$)/g)||[];let fenced=false,count=0;
  const fragment=document.createDocumentFragment();
  const raw=(t)=>document.createTextNode(t);
  function marked(t){const m=document.createElement('span');m.className='mdMarker';m.setAttribute('aria-hidden','true');m.textContent=t;return m;}
  for(const entire of lines){
    if(!entire)continue;if(++count>2048)return false;
    const line=entire.replace(/[\r\n]+$/,'');const ending=entire.slice(line.length);
    if(/^\s*(?:```|~~~)/.test(line)){fenced=!fenced;fragment.append(raw(entire));continue;}
    if(fenced||/^\s{4}|^\s*>|`|<[^>]*>/.test(line)){fragment.append(raw(entire));continue;}
    const head=/^(#{1,6}\s+)(.+)$/.exec(line);const target=document.createElement('span');
    target.className=head?'mdHeading':'mdLine';if(head){target.setAttribute('role','heading');target.setAttribute('aria-level',String(Math.min(6,head[1].trim().length)));target.append(marked(head[1]));}
    const body=head?head[2]:line;let last=0;
    for(const hit of body.matchAll(/\*\*([^*\r\n]{1,300})\*\*/g)){
      if(hit.index>0&&body[hit.index-1]==='\\')continue;
      target.append(raw(body.slice(last,hit.index)),marked('**'));const b=document.createElement('strong');b.textContent=hit[1];target.append(b,marked('**'));last=hit.index+hit[0].length;
    }
    target.append(raw(body.slice(last)));fragment.append(target,raw(ending));
  }
  node.classList.add('workMarkdown');node.append(fragment);return true;
}
function renderAnswer(node,text,scene={}) {
  if(scene.literal){node.textContent=text;return;}
  const explicitScene=Boolean(scene.active);
  const ranges=actionRanges(text);
  const lines=bookLines(text,ranges.length,explicitScene);
  if(!ranges.length && !lines){if(!explicitScene&&renderWorkMarkdown(node,text))return;node.textContent=text;return;}
  if(lines){
    node.classList.add('bookProse');
    if(scene.document==='letter'||scene.document==='diary')node.classList.add('bookDocument',scene.document==='letter'?'bookLetter':'bookDiary');
  }
  const fragment=document.createDocumentFragment();
  const marker=char=>{
    const m=document.createElement('span'); m.className='stageMark';
    m.setAttribute('aria-hidden','true');m.textContent=char;return m;
  };
  let lineIndex=0;
  const prose=(start,end)=>{
    if(!lines){fragment.append(text.slice(start,end));return;}
    while(start<end){
      while(lines[lineIndex] && lines[lineIndex].to<=start)lineIndex++;
      const line=lines[lineIndex];
      if(!line || line.from>=end){fragment.append(text.slice(start,end));return;}
      if(start<line.from){fragment.append(text.slice(start,line.from));start=line.from;}
      const stop=Math.min(end,line.to),span=document.createElement('span');
      span.className=line.kind;span.textContent=text.slice(start,stop);fragment.append(span);start=stop;
    }
  };
  let start=0;
  for(const [a,b] of ranges) {
    const action=document.createElement('em');action.className='stageAction';
    action.textContent=text.slice(a+1,b);
    // Keep source markers in the selection and native text/plain copy, without
    // announcing decorative punctuation or requiring a second copy button.
    prose(start,a);fragment.append(marker(text[a]),action,marker(text[b]));
    start=b+1;
  }
  prose(start,text.length);
  node.append(fragment);
}

const nearBottom=()=>{const el=$('scroll');return el.scrollHeight-el.scrollTop-el.clientHeight<80;};
function latestState(){ $('jumpLatest').hidden=!$('messages').children.length || (nearBottom()&&!historyPage.nextAfterId); }
function toLatest(){ const el=$('scroll');el.scrollTop=el.scrollHeight;latestState(); }
// A local, durable cursor, not a copy of the user's messages. An article ID
// plus its displacement preserves the approximate place even with reflow.
let positionReady=false,positionTimer=0,positionWrites=Promise.resolve();
const writtenPositions=new Map();
const positionEnabled=()=>state?.chatPositions===true;
function positionSnapshot(){
  if(!positionReady||!positionEnabled()||state.safe||!current)return null;
  if(nearBottom()&&!historyPage.nextAfterId)return {id:current,latest:true};
  const rect=$('scroll').getBoundingClientRect();
  const anchor=[...$('messages').children].find(el=>!el.hidden&&el.dataset.messageId && el.getBoundingClientRect().bottom>rect.top);
  if(!anchor)return null;
  const messageId=Number(anchor.dataset.messageId),offset=Math.round(anchor.getBoundingClientRect().top-rect.top);
  return Number.isSafeInteger(messageId)&&messageId>0&&Number.isSafeInteger(offset)&&Math.abs(offset)<=1000000?{id:current,latest:false,messageId,offset}:null;
}
function flushPosition(keepalive=false){
  clearTimeout(positionTimer);const pos=positionSnapshot();if(!pos)return positionWrites;
  const key=JSON.stringify(pos);
  const save=async()=>{
    if(writtenPositions.get(pos.id)===key)return;
    try{await request('chat-position-save',pos,keepalive);writtenPositions.set(pos.id,key);}catch(_){/* local reading hint, never a cloud call */}
  };
  // Keep normal and page-hide writes serialized so a slow request does not
  // overwrite the newer cursor. The keepalive request stays local.
  positionWrites=positionWrites.then(save,save);return positionWrites;
}
function schedulePosition(){if(!positionReady||!positionEnabled()||state.safe||!current)return;clearTimeout(positionTimer);positionTimer=setTimeout(()=>void flushPosition(),180);}
async function savedPosition(id){
  if(!id||!positionEnabled())return null;
  try{const data=await request('chat-position-get',{id});const p=data?.position;
    if(p?.latest===false&&Number.isSafeInteger(p.messageId)&&p.messageId>0&&Number.isSafeInteger(p.offset)&&Math.abs(p.offset)<=1000000)return p;
  }catch(_){/* a removed/stale anchor just opens the newest messages */}return null;
}
function restorePosition(pos){
  if(!pos)return;
  const target=[...$('messages').children].find(el=>el.dataset.messageId===String(pos.messageId));
  if(!target){toLatest();return;}
  if(target.hidden)revealSceneSource(target);
  const scroll=$('scroll');scroll.scrollTop+=target.getBoundingClientRect().top-scroll.getBoundingClientRect().top-pos.offset;latestState();
}
$('scroll').addEventListener('scroll',()=>{latestState();schedulePosition();},{passive:true});
window.addEventListener('pagehide',()=>{void flushPosition(true);});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')void flushPosition(true);});
$('jumpLatest').onclick=()=>{if(historyPage.nextAfterId&&current){void run(async()=>{await openThread(current,null,false,false,false);$('scroll').focus({preventScroll:true});schedulePosition();});}else{toLatest();$('scroll').focus({preventScroll:true});schedulePosition();}};
function pinState(pin,marked){
  pin.setAttribute('aria-pressed',String(marked));
  pin.setAttribute('aria-label',marked?'Убрать сцену из закладок':'Добавить сцену в закладки');
  pin.title=pin.getAttribute('aria-label');
}
function mailIcon(name){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),use=document.createElementNS(ns,'use');
  svg.setAttribute('aria-hidden','true');use.setAttribute('href','#'+name);svg.append(use);return svg;
}
let letterBadgeReady=false;
function mailMotion(node,name){
  if(!node||matchMedia('(prefers-reduced-motion:reduce)').matches)return;
  node.classList.add(name);setTimeout(()=>node.classList.remove(name),620);
}
function signalLetterArrival(item){mailMotion(item?.querySelector('.letterCover'),'letterArrives');}
function updateLetterBadge(count){
  if(letterBadgeReady&&Number.isSafeInteger(count)&&count>letterUnread)mailMotion($('lettersButton'),'mailArrives');
  if(Number.isSafeInteger(count)&&count>=0)letterBadgeReady=true;
  if(Number.isSafeInteger(count)&&count>=0)letterUnread=count;
  const badge=$('lettersCount');badge.hidden=!(letterUnread>0);
  badge.textContent=letterUnread>99?'99+':String(letterUnread);
  const title='Письма королевы'+(letterUnread?' · непрочитанных: '+letterUnread:'');
  $('lettersButton').setAttribute('aria-label',title);$('lettersButton').title=title;
}
function validLetter(meta){return Boolean(meta&&['personal','official'].includes(meta.kind)&&typeof meta.read==='boolean'&&typeof meta.favorite==='boolean');}
const REPLY_PREFIX=/^Ответь на письмо Тэнмиюки №([1-9][0-9]{0,18}):(?:\r?\n|$)/u;
function replyDraft(text){
  const match=REPLY_PREFIX.exec(text);if(!match)return null;
  const mid=Number(match[1]);return Number.isSafeInteger(mid)&&mid>0?{messageId:mid,text:text.slice(match[0].length)}:null;
}
function letterMeta(data,previous={}){
  return {kind:data.kind,read:data.read,favorite:data.favorite,
    subject:typeof data.subject==='string'?data.subject:previous.subject||'',
    createdAt:typeof data.createdAt==='string'?data.createdAt:previous.createdAt||'',
    replyTo:Number.isSafeInteger(data.replyTo)&&data.replyTo>0?data.replyTo:null};
}
function letterDate(meta){
  const date=typeof meta?.createdAt==='string'?new Date(meta.createdAt):null;
  return date&&Number.isFinite(date.valueOf())?date.toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'}):'';
}
function letterSubject(meta){return typeof meta?.subject==='string'&&meta.subject.trim()?meta.subject.trim().slice(0,120):letterTitle(meta);}
async function beginLetterReply(item,id,mid){
  if(current!==id||!item.isConnected||state.safe||busy||localBusy||draft?.requestId)return;
  await run(async()=>{
    if(readingMode){const r=await request('scene-reader',{enabled:false});if(r?.enabled!==false)throw Error('Не удалось выйти из чтения.');state.sceneReader=false;setReaderMode(false);}
    const old=$('text').value,prefix='Ответь на письмо Тэнмиюки №'+mid+':\n',prev=replyDraft(old);
    if(prev?.messageId!==mid)$('text').value=prefix+(prev?prev.text:old);
    $('text').dispatchEvent(new Event('input',{bubbles:true}));
    await flushDraft();
  },'readerStatus');
  $('text').focus({preventScroll:true});$('text').setSelectionRange($('text').value.length,$('text').value.length);
}
async function readLetterFullscreen(item,id,mid){
  if(current!==id||!item.isConnected||busy||localBusy)return;
  await run(async()=>{
    if(!readingMode){if(!state.safe){await flushDraft();const r=await request('scene-reader',{enabled:true});
      if(r?.enabled!==true)throw Error('Не удалось открыть читалку.');state.sceneReader=true;}
      setReaderMode(true);}
    if(await openLetter(item,id,mid,true)){item.tabIndex=-1;item.focus({preventScroll:true});item.scrollIntoView({block:'start'});}
  },'readerStatus');
}
function decorateSignature(body,stored){
  if(body.classList.contains('letterSignatureDecorated'))return;
  const text=stored.text,match=/(^|[\r\n])([ \t]*(?:[—–-][ \t]*)?(?:(?:твоя|ваша|королева|с уважением[,]?)[ \t]+)?тэнмиюка[.!]?[ \t]*)(?=[\r\n \t]*$)/iu.exec(text);
  if(!match)return;
  const from=match.index+match[1].length,end=from+match[2].length,signature=document.createElement('span');
  signature.className='royalSignature';signature.textContent=text.slice(from,end);
  body.replaceChildren(document.createTextNode(text.slice(0,from)),signature,document.createTextNode(text.slice(end)));
  body.classList.add('letterSignatureDecorated');
}

const isLocalMail=m=>Boolean(m?.origin==='local-template'&&Number.isSafeInteger(m.localLetterId)&&m.localLetterId>0&&
  ['morning','evening','special'].includes(m.slot)&&['personal','reflection','special'].includes(m.kind)&&typeof m.read==='boolean'&&typeof m.favorite==='boolean');
function mailPalette(m){return m.kind==='special'?'gold':m.kind==='reflection'?'silver':m.kind==='official'||m.slot==='morning'?'gold':'burgundy';}
function letterTitle(meta){if(isLocalMail(meta))return meta.kind==='special'?'Особое письмо':meta.kind==='reflection'?'Вечернее размышление':meta.slot==='morning'?'Утреннее письмо':'Вечернее письмо';
  return meta.kind==='official'?'Официальное письмо':'Личное письмо';}
function drawLetter(item,stored){
  const cover=item.querySelector('.letterCover'),body=item.querySelector('p');
  if(!cover||!body||!validLetter(stored.queenLetter))return;
  const meta=stored.queenLetter,expanded=stored.letterExpanded===true;
  body.hidden=!expanded;cover.classList.toggle('letterUnread',!meta.read);cover.dataset.kind=meta.kind;body.dataset.kind=meta.kind;
  cover.dataset.ink=body.dataset.ink=mailPalette(meta);cover.classList.toggle('isUnsealed',expanded);
  cover.querySelector('.letterKind').textContent=letterTitle(meta)+' · Тэнмиюка';
  cover.querySelector('.letterHeading').textContent=letterSubject(meta);
  cover.querySelector('.letterSub').textContent=[letterDate(meta),expanded?'Открыто':meta.read?'Прочитано · Открыть':'Новое · Открыть'].filter(Boolean).join(' · ');
  const actions=item.querySelector('.letterActions');if(actions){actions.hidden=!expanded;
    const source=actions.querySelector('.letterParent');source.hidden=!meta.replyTo;
    if(meta.replyTo)source.textContent='В ответ на письмо №'+meta.replyTo;
  }
  const open=cover.querySelector('.letterOpen');open.setAttribute('aria-expanded',String(expanded));
  if(body.id)open.setAttribute('aria-controls',body.id);
  open.setAttribute('aria-label',expanded?'Свернуть письмо':'Открыть письмо от Тэнмиюки');
  const star=cover.querySelector('.letterFavorite');star.hidden=!expanded;
  star.setAttribute('aria-pressed',String(meta.favorite));star.setAttribute('aria-label',meta.favorite?'Убрать письмо из избранного':'Добавить письмо в избранное');
  star.title=star.getAttribute('aria-label');
}
async function setLetterState(item,id,mid,changes,allowBusy=false){
  const stored=renderedRows.get(item);
  if(!stored||!validLetter(stored.queenLetter)||!item.isConnected||current!==id||letterWriting||(!allowBusy&&localBusy)||(!allowBusy&&busy&&!sendInFlight))return false;
  if(state.safe)return changes.read===true; // safe-mode preview does not mark read or favorite
  letterWriting=true;controls();note('','readerStatus');
  try{
    const data=await request('queen-letter',{id,messageId:mid,...changes,...(state?.queenScheduledLetters===true?{includeScheduled:true}:{})});
    if(data?.conversationId!==id||data.messageId!==mid||!validLetter(data))throw Error('Письмо больше недоступно.');
    updateLetterBadge(data.unreadCount);
    if(item.isConnected&&current===id){stored.queenLetter=letterMeta(data,stored.queenLetter);drawLetter(item,stored);return true;}
    return false;
  }catch(error){note(error.message||'Не удалось открыть письмо.','readerStatus');return false;}
  finally{letterWriting=false;controls();}
}
async function openLetter(item,id,mid,allowBusy=false){
  const s=renderedRows.get(item);if(!s||!validLetter(s.queenLetter)||!item.isConnected||current!==id)return false;
  if(!s.queenLetter.read&&!await setLetterState(item,id,mid,{read:true},allowBusy))return false;
  if(!item.isConnected||current!==id)return false;
  const fresh=!s.letterExpanded;s.letterExpanded=true;drawLetter(item,s);
  if(fresh&&!matchMedia('(prefers-reduced-motion:reduce)').matches){
    const sheet=item.querySelector('.royalLetterBody');if(sheet){sheet.classList.add('letterReveal');sheet.addEventListener('animationend',()=>sheet.classList.remove('letterReveal'),{once:true});}
  }
  if($('notice').classList.contains('letterNotice'))note();latestState();return true;
}
function decorateLetter(item,row,id,stored){
  const cover=item.querySelector('.letterCover'),body=item.querySelector('p'),caption=item.querySelector('.documentCaption');
  const valid=state?.queenLetters===true&&row?.role==='assistant'&&validLetter(row.queenLetter)&&Number.isSafeInteger(row.messageId)&&row.messageId>0&&id;
  if(!valid){if(cover){body.removeAttribute('id');delete body.dataset.ink;delete body.dataset.kind;cover.remove();item.querySelector('.letterActions')?.remove();body.hidden=false;body.classList.remove('royalLetterBody','letterSignatureDecorated','letterReveal');body.replaceChildren();renderAnswer(body,stored.text,sceneDisplay.get(item)||{});if(caption)caption.hidden=false;}delete stored.queenLetter;delete stored.letterExpanded;return;}
  if(!stored.queenLetter||stored.queenLetter.kind!==row.queenLetter.kind)stored.letterExpanded=row.queenLetter.read;
  stored.queenLetter=letterMeta(row.queenLetter);
  body.id='royal-letter-'+id+'-'+row.messageId;body.classList.add('royalLetterBody');decorateSignature(body,stored);if(caption)caption.hidden=true;
  if(!cover){
    const box=document.createElement('div');box.className='letterCover';
    const open=document.createElement('button');open.type='button';open.className='letterOpen';
    const seal=document.createElement('span');seal.className='letterSeal';seal.append(mailIcon('fox'));
    const words=document.createElement('span');words.className='letterWords';
    const kind=document.createElement('small');kind.className='letterKind';
    const title=document.createElement('strong');title.className='letterHeading';
    const sub=document.createElement('small');sub.className='letterSub';words.append(kind,title,sub);open.append(seal,words);
    const star=document.createElement('button');star.type='button';star.className='letterFavorite';star.append(mailIcon('letterStar'));
    box.append(open,star);item.insertBefore(box,body);
    const actions=document.createElement('div');actions.className='letterActions';
    const reply=document.createElement('button');reply.type='button';reply.className='letterReply';reply.append(mailIcon('letterReplyIcon'),document.createTextNode('Ответить письмом'));
    reply.onclick=()=>void beginLetterReply(item,id,row.messageId);
    const full=document.createElement('button');full.type='button';full.className='letterReadFull';full.setAttribute('aria-label','Читать письмо на весь экран');full.title='Читать письмо на весь экран';full.append(mailIcon('bookIcon'));
    full.onclick=()=>void readLetterFullscreen(item,id,row.messageId);
    const parent=document.createElement('button');parent.type='button';parent.className='letterParent';parent.hidden=true;
    parent.onclick=()=>{const mid=stored.queenLetter?.replyTo;if(!Number.isSafeInteger(mid)||mid<=0)return;void run(async()=>{
      await openThread(id,mid);const target=[...$('messages').children].find(el=>el.dataset.messageId===String(mid));
      if(target&&await openLetter(target,id,mid,true)){target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'start'});latestState();}
    },'readerStatus');};
    actions.append(reply,full,parent);body.after(actions);

    open.onclick=async()=>{
      if(letterWriting||localBusy||(busy&&!sendInFlight))return;
      if(stored.letterExpanded){stored.letterExpanded=false;drawLetter(item,stored);latestState();return;}
      if(await openLetter(item,id,row.messageId))open.focus({preventScroll:true});
    };
    star.onclick=()=>void setLetterState(item,id,row.messageId,{favorite:!stored.queenLetter.favorite});
  }
  drawLetter(item,stored);
}
function localDate(value){
  if(typeof value!=='string'||!value)return null;const date=new Date(value);return Number.isFinite(date.getTime())?date:null;
}
const dayFormat=new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',year:'numeric'});
const timeFormat=new Intl.DateTimeFormat('ru-RU',{hour:'2-digit',minute:'2-digit'});
function decorateDates(){
  let previous='';
  for(const item of $('messages').children){
    if(item.hidden)continue;
    const date=localDate(renderedRows.get(item)?.createdAt),key=date?`${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`:'';
    const show=Boolean(key&&key!==previous);let badge=item.querySelector(':scope > .chatDay');
    if(show){if(!badge){badge=document.createElement('span');badge.className='chatDay';badge.setAttribute('role','separator');item.prepend(badge);}
      const label=dayFormat.format(date);badge.textContent=label;badge.setAttribute('aria-label',label);
    }else badge?.remove();
    item.classList.toggle('hasChatDay',show);previous=key;
  }
}
// The fold list is purely a reversible presentation of complete, visible,
// authored scenes. It never writes/deletes messages or touches model context.
const foldedScenes=new Set(),sceneFoldMembers=new Map();
function revealSceneSource(target){
  if(!target)return;
  for(const [key,group] of sceneFoldMembers){if(foldedScenes.has(key)&&group.includes(target)){
    foldedScenes.delete(key);decorateSceneFolds(current);decorateDates();return;
  }}
}
function decorateSceneFolds(cid){
  sceneFoldMembers.clear();
  const rows=[...$('messages').children];let group=null;
  for(const item of rows){
    if(item.classList.contains('foldHidden')){item.hidden=false;item.classList.remove('foldHidden');}
    item.classList.remove('sceneFoldStart');
    item.querySelector('.sceneFoldToggle')?.remove();item.querySelector('.sceneFoldPreview')?.remove();
    item.querySelector('.sceneFoldedBody')?.classList.remove('sceneFoldedBody');
  }
  const valid=item=>{const r=renderedRows.get(item);return r&&Number.isSafeInteger(Number(item.dataset.messageId))&&Number(item.dataset.messageId)>0&&!validLetter(r.queenLetter);};
  const render=group=>{
    const first=group[0],last=group.at(-1),start=Number(first.dataset.messageId),end=Number(last.dataset.messageId);
    if(!cid||!start||!end||group.length<1)return;
    const key=`${cid}:${start}:${end}`;sceneFoldMembers.set(key,group);
    const folded=foldedScenes.has(key),speaker=first.querySelector('.speaker'),body=first.querySelector('p');if(!speaker||!body)return;
    first.classList.add('sceneFoldStart');const toggle=document.createElement('button');toggle.type='button';toggle.className='sceneFoldToggle';
    toggle.textContent=folded?'Развернуть':'Свернуть';toggle.setAttribute('aria-label',folded?'Развернуть сцену':'Свернуть сцену');toggle.setAttribute('aria-expanded',String(!folded));
    toggle.onclick=()=>{
      const scroll=$('scroll'),offset=first.getBoundingClientRect().top-scroll.getBoundingClientRect().top;
      if(foldedScenes.has(key))foldedScenes.delete(key);else{foldedScenes.add(key);if(foldedScenes.size>128)foldedScenes.delete(foldedScenes.values().next().value);}
      decorateSceneFolds(cid);decorateDates();scroll.scrollTop+=first.getBoundingClientRect().top-scroll.getBoundingClientRect().top-offset;
      first.querySelector('.sceneFoldToggle')?.focus({preventScroll:true});latestState();schedulePosition();
    };speaker.append(toggle);
    if(folded){
      body.classList.add('sceneFoldedBody');
      const preview=document.createElement('span');preview.className='sceneFoldPreview';const count=group.filter(el=>el.classList.contains('assistant')).length;const noun=count%100>=11&&count%100<=14?'ответов':count%10===1?'ответ':count%10>=2&&count%10<=4?'ответа':'ответов';preview.textContent=`Сцена свёрнута · ${count} ${noun}`;
      body.before(preview);
      for(const row of group.slice(1)){row.classList.add('foldHidden');row.hidden=true;}
    }
  };
  for(const item of rows){
    const role=renderedRows.get(item)?.role;if(role==='user'){
      if(group&&valid(item))group.push(item);else if(group)group=null;continue;
    }
    const scene=sceneDisplay.get(item),body=item.querySelector('p');
    const cinematic=item.classList.contains('sceneMessage')&&valid(item)&&!scene?.document;
    // A closing request followed by a plain refusal/acknowledgment is not a
    // completed written scene. Keep the text visible and never hide it.
    const writtenEnding=!scene?.close||Boolean(body?.querySelector('.bookSpeech,.stageAction,.bookThought,.bookCut')||/^(?:Тэнмиюка|королева|она|он)\s+(?!не\s+(?:может|будет)|сказал[аи]?\s*,?\s*что\s*не)[\p{L}]/iu.test(body?.textContent?.trim()||''));
    if(!cinematic||!writtenEnding){group=null;continue;}
    if(scene.explicitStart&&!group)group=[item];
    else if(scene.explicitStart&&scene.boundary&&!scene.flashback){group=[item];}
    else if(group)group.push(item);
    if(scene.close&&group){render(group);group=null;}
  }
}
function decorateMessageActions(item,stored){
  if(!stored||!['user','assistant'].includes(stored.role))return;
  const container=stored.role==='assistant'?(item.querySelector('.speaker')||item):item;
  let box=container.querySelector(':scope > .messageActions');
  if(!box){
    box=document.createElement('details');box.className='messageActions';const summary=document.createElement('summary');summary.textContent='…';summary.setAttribute('aria-label','Действия с сообщением');
    const menu=document.createElement('div');menu.className='messageActionsMenu';
    const meta=document.createElement('span');meta.className='messageDetails';const btn=document.createElement('button');btn.type='button';btn.className='messageCopy';btn.textContent='Копировать текст';
    btn.onclick=async()=>{
      if(item.querySelector('p')?.hidden)return;
      try{await navigator.clipboard.writeText(stored.text);btn.textContent='Скопировано';}
      catch(_){btn.textContent='Не удалось скопировать';}
    };
    menu.append(btn,meta);box.append(summary,menu);container.append(box);
    box.addEventListener('toggle',()=>{if(box.open){for(const other of $('messages').querySelectorAll('details.messageActions[open]'))if(other!==box)other.open=false;btn.textContent='Копировать текст';btn.disabled=Boolean(item.querySelector('p')?.hidden);}schedulePosition();});
  }
  const metadata=box.querySelector('.messageDetails');metadata.replaceChildren();
  if(stored.role==='assistant'&&stored.model){const label=document.createElement('span');label.className='messageModel';label.textContent='Модель: '+stored.model;metadata.append(label);}
  if(stored.reasoning){const reason=document.createElement('span');reason.className='reasoningReceipt';reason.textContent='Локальная подготовка: '+stored.reasoning;reason.title='Проверена форма или явно заданные данные запроса, не внутренние мысли и не достоверность внешних фактов.';metadata.append(reason);}
  const date=localDate(stored.createdAt);if(date){const time=document.createElement('time');time.dateTime=date.toISOString();time.textContent=dayFormat.format(date)+' · '+timeFormat.format(date);metadata.append(time);}
  metadata.hidden=!metadata.childElementCount;
  box.querySelector('.messageCopy').disabled=Boolean(item.querySelector('p')?.hidden);
}
document.addEventListener('click',e=>{for(const menu of $('messages').querySelectorAll('details.messageActions[open]'))if(!menu.contains(e.target))menu.open=false;});
function decorateStored(item,row,id){
  const stored=renderedRows.get(item);
  if(Number.isSafeInteger(row?.messageId)&&row.messageId>0)item.dataset.messageId=String(row.messageId);
  if(!stored)return;
  if(typeof row.createdAt==='string')stored.createdAt=row.createdAt;
  decorateLetter(item,row,id,stored);decorateMessageActions(item,stored);decorateWorldReceipt(item,row,id,stored);
  stored.sceneBookmarkable=row?.sceneBookmarkable===true;
  stored.sceneBookmarked=row?.sceneBookmarked===true;
  const existing=item.querySelector('.sceneBookmark');
  if(state?.sceneBookmarks!==true||row?.role!=='assistant'||!stored.sceneBookmarkable||!Number.isSafeInteger(row.messageId)||!id||(validLetter(stored.queenLetter)&&!stored.sceneBookmarked)){
    existing?.remove();return;
  }
  if(existing){pinState(existing,stored.sceneBookmarked);return;}
  const pin=document.createElement('button');pin.type='button';pin.className='sceneBookmark';
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),use=document.createElementNS(ns,'use');
  svg.setAttribute('aria-hidden','true');use.setAttribute('href','#bookmarkIcon');svg.append(use);pin.append(svg);
  pinState(pin,stored.sceneBookmarked);
  pin.disabled=bookmarkWriting||Boolean(state.safe)||localBusy||(busy&&!sendInFlight);
  pin.onclick=async()=>{
    if(state?.safe||bookmarkWriting||localBusy||(busy&&!sendInFlight)||!item.isConnected||current!==id)return;
    const marked=pin.getAttribute('aria-pressed')!=='true';
    bookmarkWriting=true;controls();note('','readerStatus');
    try{
      const data=await request('scene-bookmark',{id,messageId:row.messageId,marked});
      if(data?.conversationId!==id||data.messageId!==row.messageId||data.marked!==marked)throw Error('Закладка не подтверждена.');
      if(item.isConnected&&current===id){stored.sceneBookmarked=data.marked;pinState(pin,data.marked);}
    }catch(error){note(error.message||'Не удалось сохранить закладку.','readerStatus');}
    finally{bookmarkWriting=false;controls();}
  };
  item.querySelector('.speaker')?.append(pin);
}
function message(role, text, model = '', follow=true) {
  $('welcome').hidden = true;
  const item = document.createElement('article');
  item.className = role;
  if (role === 'assistant') {
    const label = document.createElement('small');
    label.className='speaker';
    const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('aria-hidden','true');
    const use=document.createElementNS('http://www.w3.org/2000/svg','use');use.setAttribute('href','#fox');icon.append(use);
    const name=document.createElement('span');name.textContent='Тэнмиюка';label.append(icon,name);
    item.append(label);
  }
  const content = document.createElement('p');
  if (role === 'assistant' || role === 'pending') {
    const prior=$('messages').lastElementChild;
    const scene=prior?.classList.contains('user') ? readingScene(prior.querySelector('p')?.textContent || '',
      sceneDisplay.get(prior.previousElementSibling)) : {};
    sceneDisplay.set(item,scene);
    if(role==='assistant'){
      renderAnswer(content,text,scene);
      const cinematic=scene.active&&content.classList.contains('bookProse');
      if(cinematic){item.classList.add('sceneMessage');item.classList.toggle('sceneFlashback',scene.flashback===true);if(scene.focus)content.classList.add('sceneFocus');
        if(scene.flashback&&scene.boundary||scene.flashEnd){const label=document.createElement('span');label.className='sceneFrame';label.textContent=scene.flashEnd?'Возвращение в настоящее':'Воспоминание · внутри истории';item.prepend(label);}
      }
      if(scene.boundary && content.classList.contains('bookProse')){
        const heading=document.createElement('span');heading.className='sceneDivider';
        heading.dataset.label=[scene.location||'Сцена',scene.timeOfDay].filter(Boolean).join(' · ');
        heading.setAttribute('role','separator');heading.setAttribute('aria-label',heading.dataset.label);item.prepend(heading);
      }
      if(content.classList.contains('bookDocument')){
        const caption=document.createElement('span');caption.className='documentCaption';
        caption.textContent=scene.document==='letter'?'Письмо из истории':'Запись в дневнике';item.append(caption);
      }
    }else content.textContent=text;
  }
  else content.textContent = text;
  item.append(content);
  renderedRows.set(item,{role,text,model});
  $('messages').append(item);
  if(follow)toLatest();
  return item;
}
// Only GET-like local progress is polled. It never completes a send, starts a
// provider request, or puts transient text in the durable conversation/draft.
let stopActiveProgress=null;
function watchProgress(id,cid,item) {
  stopActiveProgress?.();
  let stopped=false,timer,attempt=0,lastText='',visible='';
  const ctl=new AbortController(), body=item.querySelector('p');
  const label=document.createElement('small');label.textContent='Предварительный текст';
  label.hidden=true;item.prepend(label);
  item.setAttribute('aria-live','off');item.setAttribute('aria-busy','true');
  const valid=()=>!stopped && current===cid && draft?.requestId===id && item.isConnected;
  const stop=()=>{
    if(stopped)return;
    stopped=true;clearTimeout(timer);ctl.abort();
    if(stopActiveProgress===stop)stopActiveProgress=null;
  };
  stopActiveProgress=stop;
  async function poll(){
    if(!valid()){stop();return;}
    try {
      const row=await request('request-progress',{requestId:id},false,ctl.signal);
      if(!valid()){stop();return;}
      if(row.status==='not_found' && ++attempt<=4){timer=setTimeout(poll,500);return;}
      if(row.status!=='pending'){stop();return;}
      // Use only the backend's redacted visible text. Do not render reasoning
      // fields, raw SSE data, or any provisional thought-tagged content.
      if(typeof row.text==='string' && row.text.length<=200000 && row.text!==lastText) {
        const hiddenTag=/<\/?(?:think(?:ing)?|reasoning|analysis)(?=[\s>/])/i.exec(row.text);
        const clean=(hiddenTag?row.text.slice(0,hiddenTag.index):row.text).replace(/<[^<>]*$/,'');
        const follow=nearBottom();
        lastText=row.text;
        if(clean) {
          item.classList.add('streaming');label.hidden=false;
          if(!visible){body.replaceChildren(document.createTextNode(clean));}
          else if(clean.startsWith(visible)){body.firstChild.appendData(clean.slice(visible.length));}
          else {body.firstChild.replaceData(0,visible.length,clean);}
          visible=clean;
          if(sceneDisplay.get(item)?.active)body.classList.add('bookPreview');
        }else if(!label.hidden){
          visible='';body.classList.remove('bookPreview');body.textContent='Тэнмиюка отвечает…';label.hidden=true;item.classList.remove('streaming');
        }
        if(follow)toLatest();else latestState();
      }
      timer=setTimeout(poll,500);
    } catch {stop();}  // The original send/status path remains authoritative.
  }
  timer=setTimeout(poll,200);
  return stop;
}
window.addEventListener('pagehide',()=>stopActiveProgress?.());
async function setThread(id, messages = [], local = null, keepView=false) {
  stopActiveProgress?.();
  const next = local || (await request('draft-get',{id})).draft;
  const preserve=keepView && (id===current || !current);
  const readingTop=preserve && !nearBottom() ? $('scroll').scrollTop : null;
  current = id;
  draft = {...next};
  saved = {...next};
  recoveryState = '';
  saveError = '';
  $('title').textContent = state.chats.find(row => row.id === id)?.title || 'Новый диалог';
  const list=$('messages');
  // On completion keep the identical prefix (and native text selection).
  // The stored history is authoritative; replace only the divergent tail.
  let keep=0;
  while(preserve && keep<messages.length && keep<list.childElementCount){
    const el=list.children[keep], old=renderedRows.get(el), row=messages[keep];
    if(!old || old.role!==row.role || old.text!==row.content || old.model!==(row.model||''))break;
    decorateStored(el,row,id);
    keep++;
  }
  while(list.childElementCount>keep)list.lastElementChild.remove();
  $('welcome').hidden = messages.length > 0;
  for (let i=keep;i<messages.length;i++) {
    const row=messages[i],item=message(row.role,row.content,row.model,false);
    decorateStored(item,row,id);
  }
  decorateSceneFolds(id);decorateDates();
  $('text').value = draft.text;
  resizeComposer();
  for (const box of $('choices').querySelectorAll('input')) box.checked = false;
  memory()?.reset();
  draftStatus(draft.text ? 'Черновик на этом компьютере' : '');
  note(draft.requestId ? 'Есть незавершённая отправка. Повторного запроса к модели не будет.' : '');
  controls();
  if(readingTop===null)toLatest();else {$('scroll').scrollTop=readingTop;latestState();}
  window.dispatchEvent(new CustomEvent('tenmiyuka:thread',{detail:{id}}));
}
function setPage(data={}){
  historyPage={nextBeforeId:Number.isSafeInteger(data.nextBeforeId)&&data.nextBeforeId>0?data.nextBeforeId:null,nextAfterId:Number.isSafeInteger(data.nextAfterId)&&data.nextAfterId>0?data.nextAfterId:null};
  $('olderPage').hidden=!historyPage.nextBeforeId;$('newerPage').hidden=!historyPage.nextAfterId;
}
async function readHistory(id,anchor=null,withIds=false,extra={}){
  if(!id)return {messages:[]};
  const body=state?.historyPaging===true?{id,includeIds:true,...(state?.historyDates===true?{includeDates:true}:{}),limit:40,...(state?.sceneBookmarks===true?{sceneMarks:true}:{}),...(state?.queenLetters===true?{letterMarks:true}:{}),...(anchor!==null?{aroundId:anchor}:{}),...extra}:anchor===null&&!withIds?{id,...(state?.historyDates===true?{includeDates:true}:{})}:{id,includeIds:true,...(state?.historyDates===true?{includeDates:true}:{})};
  return request('history',body);
}
function visibleHistory(){
  return [...$('messages').children].map(el=>{
    const row=renderedRows.get(el);const id=Number(el.dataset.messageId);
    return row&&Number.isSafeInteger(id)&&id>0&&['assistant','user'].includes(row.role)?{messageId:id,role:row.role,model:row.model,content:row.text,...(row.createdAt?{createdAt:row.createdAt}:{}),...(state?.sceneBookmarks===true&&row.role==='assistant'?{sceneBookmarkable:row.sceneBookmarkable,sceneBookmarked:row.sceneBookmarked}:{}),...(state?.queenLetters===true&&validLetter(row.queenLetter)?{queenLetter:row.queenLetter}:{}),...(row.worldResearch?{worldResearch:row.worldResearch}:{})}:null;
  }).filter(Boolean);
}
async function openThread(id, anchor = null, keepView=false, withIds=false, resumeReading=true) {
  await flushDraft();await flushPosition();
  const switching=id!==current;
  const pos=anchor===null&&!keepView&&resumeReading?await savedPosition(id):null;
  let data;
  try{data=await readHistory(id,anchor??pos?.messageId??null,withIds);}catch(error){if(!pos)throw error;data=await readHistory(id,anchor,withIds);}
  const messages=data.messages;
  if(anchor!==null && !messages.some(row=>row.messageId===anchor)) throw Error('Фрагмент больше недоступен.');
  positionReady=false;
  try{
    setPage(data);await setThread(id,messages,null,keepView);
    if (draft.requestId) await checkResult();
    if(anchor!==null && current===id) {
      const target=[...$('messages').children].find(row=>row.dataset.messageId===String(anchor));
      if(target) { revealSceneSource(target);decorateDates();target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'start'}); }
    }else if(current===id)restorePosition(pos);
  }finally{positionReady=true;if(switching)writtenPositions.delete(current);await flushPosition();}
}
async function pageMore(direction){
  const id=current;const cursor=direction==='older'?historyPage.nextBeforeId:historyPage.nextAfterId;
  if(!id||!cursor||state?.historyPaging!==true)return;
  const old=visibleHistory();const data=await readHistory(id,null,true,direction==='older'?{beforeId:cursor}:{afterId:cursor});
  if(current!==id||!Array.isArray(data.messages))return;
  const rows=[...new Map([...old,...data.messages].map(r=>[r.messageId,r])).values()].sort((a,b)=>a.messageId-b.messageId);
  const scroll=$('scroll'),height=scroll.scrollHeight,top=scroll.scrollTop,previous={...historyPage};
  $('messages').replaceChildren();for(const row of rows){const item=message(row.role,row.content,row.model,false);decorateStored(item,row,id);}
  decorateSceneFolds(id);decorateDates();
  setPage(direction==='older'?{nextBeforeId:data.nextBeforeId,nextAfterId:previous.nextAfterId}:{nextBeforeId:previous.nextBeforeId,nextAfterId:data.nextAfterId});
  scroll.scrollTop=direction==='older'?top+scroll.scrollHeight-height:top;latestState();
}
$('olderPage').onclick=()=>run(()=>pageMore('older'));$('newerPage').onclick=()=>run(()=>pageMore('newer'));
window.TenChat={openSource:(cid,mid)=>run(async()=>{if(typeof cid!=='string'||!Number.isSafeInteger(mid)||mid<=0)throw Error('Источник недоступен.');if(mobile())panel(false);await openThread(cid,mid);})};
// These are local receipts, never a guess about model reasoning or learning.
// Only a fresh, successful send can attach them to one verified assistant turn.
// Never infer use from checking a box, a preview, polling or reopened history.
const reasoningLabels=Object.freeze({compare:'сопоставление заданных критериев',verify:'сверка структуры сообщённых сведений',update:'уточнение исходных данных',plan:'структурирование задачи',uncertain:'не хватает основания'});
function signalLabels(sent,signals,turn=null){
  if(!sent || sent.visualize!==true || !Number.isSafeInteger(signals?.assistantId) || signals.assistantId<=0)return null;
  const counts=[];
  const confirmed=(items,yes,n)=>yes===true && Array.isArray(items) &&
    Number.isSafeInteger(n) && n>0 && n<=items.length;
  const phrase=(n,one,few,many)=>n+' '+(n%100>=11 && n%100<=14?many:n%10===1?one:n%10>=2 && n%10<=4?few:many);
  if(confirmed(sent.memory,sent.memoryConfirmed,signals.memoryCount))counts.push(phrase(signals.memoryCount,'запись памяти','записи памяти','записей памяти'));
  if(confirmed(sent.recall,sent.recallConfirmed,signals.recallCount))counts.push(phrase(signals.recallCount,'фрагмент переписки','фрагмента переписки','фрагментов переписки'));
  if(sent.checkpointConfirmed===true && sent.checkpoint && signals.checkpoint===true)counts.push('память сцены');
  const habit=signals.habitCandidate===true;
  const kind=signals.reasoning?.kind;
  const reasoning=typeof kind==='string'&&Object.hasOwn(reasoningLabels,kind)&&turn?.assistant?.messageId===signals.assistantId&&turn.assistant.role==='assistant'?reasoningLabels[kind]:'';
  return counts.length || habit || reasoning ? {id:signals.assistantId,memory:counts.length?'В запросе: '+counts.join(' · '):'',habit,reasoning} : null;
}
function showTurnSignals(cid,labels,answer){
  if(!labels || current!==cid)return;
  // id is a verified positive safe integer and must identify an assistant.
  const row=$('messages').querySelector('article.assistant[data-message-id="'+labels.id+'"]');
  const stored=row?renderedRows.get(row):null;
  if(!row || stored?.text!==answer || row.querySelector('.turnReceipts')||stored.reasoning)return;
  if(labels.reasoning){stored.reasoning=labels.reasoning;decorateMessageActions(row,stored);}
  const follow=nearBottom(), foot=document.createElement('small');foot.className='turnReceipts';
  if(labels.memory){
    const used=document.createElement('span');used.className='contextReceipt';used.textContent=labels.memory;
    foot.append(used);
  }
  if(labels.habit){
    const proposed=document.createElement('span');proposed.className='habitReceipt';
    proposed.textContent='Предложена новая привычка';proposed.title='Кандидат на проверке, ещё не принят';
    foot.append(proposed);
  }
  if(foot.childElementCount)row.append(foot);
  if(follow)toLatest();else latestState();
}
async function applyResult(result, sent=null) {
  const labels=signalLabels(sent,result.turnSignals,result.turn);
  // Save the old slot first. If another tab changed it, never overwrite its
  // newer text. The answer remains in history even on a local write failure.
  const prior = {...draft};
  const textBefore = $('text').value;
  if ($('text').value === draft.sentText) $('text').value = '';
  draft.requestId = draft.sentText = '';
  try { await flushDraft(); }
  catch (error) {
    draft = prior;
    $('text').value = textBefore;
    throw error;
  }
  const freshState=await request('state',{includeScheduled:true});state.chats=freshState.chats;updateLetterBadge(freshState.queenLettersUnread);
  const priorRows=visibleHistory(),turn=result.turn;
  const validRow=(r,role)=>r?.role===role&&Number.isSafeInteger(r.messageId)&&r.messageId>0&&typeof r.content==='string'&&typeof r.model==='string';
  const previous=priorRows.length?priorRows.at(-1).messageId:null;
  if(state.historyPaging===true&&(!current||result.id===current)&&!historyPage.nextAfterId&&turn&&
    validRow(turn.user,'user')&&validRow(turn.assistant,'assistant')&&turn.assistant.content===result.answer&&turn.previousId===previous&&turn.user.messageId>=(previous||0)+1&&turn.assistant.messageId>turn.user.messageId){
    await setThread(result.id,[...priorRows,turn.user,turn.assistant],null,true);
  }else if(current===result.id&&historyPage.nextAfterId&&priorRows.length){
    // The reader is on an older page: don't append a new answer across an
    // unloaded range or move the reader to the newest messages.
    await setThread(result.id,priorRows,null,true);
  }else await openThread(result.id,null,true,Boolean(labels));
  if(sent&&turn?.assistant?.messageId&&!matchMedia('(prefers-reduced-motion:reduce)').matches){
    const row=[...$('messages').children].find(el=>el.dataset.messageId===String(turn.assistant.messageId));
    if(row&&validLetter(turn.assistant.queenLetter)&&!turn.assistant.queenLetter.read)signalLetterArrival(row);
    if(row&&!validLetter(turn.assistant.queenLetter)){row.classList.add('freshAnswer');const finish=e=>{if(e.target===row){row.classList.remove('freshAnswer');row.removeEventListener('animationend',finish);}};row.addEventListener('animationend',finish);}
    if(row&&sceneDisplay.get(row)?.boundary&&row.querySelector('.sceneDivider')){
      row.classList.add('sceneArrival');row.addEventListener('animationend',()=>row.classList.remove('sceneArrival'),{once:true});
    }
  }
  showTurnSignals(result.id,labels,result.answer);
  const freshLetter=sent&&validLetter(turn?.assistant?.queenLetter)&&!turn.assistant.queenLetter.read;
  note(freshLetter?'Получено письмо от Тэнмиюки.':'Ответ сохранён в истории.');
  if(freshLetter){
    const toast=document.createElement('button');toast.type='button';toast.className='letterNoticeOpen';toast.textContent='Открыть';
    toast.setAttribute('aria-label','Открыть новое письмо');
    toast.onclick=async()=>{if(busy||localBusy)return;const id=result.id,mid=turn.assistant.messageId;
      await run(async()=>{let target=[...$('messages').children].find(el=>el.dataset.messageId===String(mid));
        if(!target||current!==id){await openThread(id,mid);target=[...$('messages').children].find(el=>el.dataset.messageId===String(mid));}
        if(!target||!await openLetter(target,id,mid,true))throw Error('Письмо недоступно.');
        target.querySelector('.letterOpen')?.focus({preventScroll:true});target.scrollIntoView({block:'start'});latestState();
      },'readerStatus');
    };
    $('notice').append(toast);
  }
}
async function checkResult() {
  if (!draft?.requestId) return;
  const status = await request('request-status',{requestId:draft.requestId,...(state?.historyDates===true?{includeDates:true}:{}),...(state?.sceneBookmarks===true?{sceneMarks:true}:{}),...(state?.queenLetters===true?{letterMarks:true}:{})});
  recoveryState = status.status;
  if (status.status === 'complete' && status.result) {
    if (!state.safe) return applyResult(status.result);
    note('Ответ сохранён. История доступна для чтения.');
    return;
  }
  note(({pending:'Ответ ещё обрабатывается. Можно проверить позже.',
    unknown:'Исход отправки неизвестен. Запрос не повторялся.',
    rejected:'Запрос отклонён. '+(typeof status.reason==='string'?status.reason:'')+' Запрос не повторялся.',
    not_found:'Запись запроса не найдена. Запрос не повторялся.',
    deleted:'Диалог с ответом был удалён. Запрос не повторялся.'})[status.status] ||
    'Не удалось определить результат. Запрос не повторялся.');
  controls();
}
$('checkResult').onclick = () => run(checkResult);
$('releaseRequest').onclick = () => run(async () => {
  if (!['unknown','not_found','deleted','rejected'].includes(recoveryState) ||
      !confirm('Закрыть отслеживание? Если вы снова нажмёте отправку, это будет новый запрос с возможной оплатой.')) return;
  const prev = {...draft};
  draft.requestId = draft.sentText = '';
  try { await flushDraft(); } catch (e) { draft=prev; throw e; }
  recoveryState = '';
  note('Отслеживание закрыто. Текст остаётся в черновике.');
});
function historyList() {
  const list = $('threads');
  list.replaceChildren();
  if (!state.chats.length) list.textContent = 'Сохранённых диалогов пока нет.';
  for (const thread of state.chats) {
    const row = document.createElement('div');
    row.className = 'row';
    const choose = document.createElement('button');
    choose.textContent = thread.title;choose.disabled=sendInFlight;
    choose.onclick = () => {
      $('history').close();
      run(() => openThread(thread.id));
    };
    row.append(choose);
    if (!state.safe) {
      const del = document.createElement('button');
      del.textContent = 'Удалить';del.disabled=Boolean(sendInFlight&&thread.id===current);
      del.onclick = () => {
        if (sendInFlight&&thread.id===current)return;
        if (!confirm('Удалить этот диалог из базы?')) return;
        $('history').close();
        runLocal(async () => {
          state.chats = (await request('delete', {id:thread.id})).chats;
          if(state.queenLetters===true)updateLetterBadge((await request('state',{includeScheduled:true})).queenLettersUnread);
          if (current === thread.id) { draft = saved = null; await openThread(''); }
        });
      };
      row.append(del);
    }
    list.append(row);
  }
}
// Local post stays outside the history log, text composer, and cloud context.
// Native modal preserves the underlying chat/reader position and supports Escape.
function refreshLocalRow(entry){
  const row=$('lettersList').querySelector('[data-local-letter-id="'+entry.localLetterId+'"]');
  if(!row)return;
  if(($('lettersFilter').value==='unread'&&entry.read)||($('lettersFilter').value==='favorites'&&!entry.favorite)){
    row.remove();if(!$('lettersList').children.length&&!lettersCursor)$('lettersListStatus').textContent=
      $('lettersFilter').value==='favorites'?'Пока нет избранных писем.':'Все письма прочитаны.';
  }else decorateMailRow(row,entry);
}
async function openScheduledLetter(mid){
  if(state?.queenScheduledLetters!==true||!Number.isSafeInteger(mid)||mid<=0||document.querySelector('#localLetterDialog[open]'))return false;
  const previous=document.activeElement,dialog=document.createElement('dialog');dialog.id='localLetterDialog';
  dialog.setAttribute('aria-labelledby','localLetterHeading');
  const top=document.createElement('div');top.className='localPostHead';
  const seal=document.createElement('span');seal.className='letterSeal';seal.setAttribute('aria-hidden','true');seal.append(mailIcon('fox'));
  const words=document.createElement('div'),kicker=document.createElement('small');kicker.className='localPostKicker';kicker.textContent='Королевская почта';
  const heading=document.createElement('h2');heading.id='localLetterHeading';heading.textContent='Открываю письмо…';heading.tabIndex=-1;
  const close=document.createElement('button');close.type='button';close.className='icon localClose';close.setAttribute('aria-label','Закрыть письмо');close.append(mailIcon('close'));
  close.onclick=()=>dialog.close();words.append(kicker,heading);top.append(seal,words,close);
  const meta=document.createElement('p');meta.className='localPostMeta';
  const sheet=document.createElement('p');sheet.className='royalLetterBody';sheet.hidden=true;
  const foot=document.createElement('div');foot.className='localPostFoot';
  const star=document.createElement('button');star.type='button';star.className='letterFavorite';star.hidden=true;
  const status=document.createElement('span');status.className='localPostStatus';status.setAttribute('role','status');
  foot.append(star,status);dialog.append(top,meta,sheet,foot);document.querySelector('.chat').append(dialog);
  dialog.addEventListener('close',()=>{dialog.remove();
    (previous?.isConnected&&!previous.disabled&&!previous.closest('[hidden]')?previous:$('lettersDialog').open?$('lettersFilter'):$('lettersButton')).focus({preventScroll:true});},{once:true});
  dialog.showModal();heading.focus({preventScroll:true});
  let entry=null;
  function paint(e){
    entry=e;dialog.dataset.ink=mailPalette(e);kicker.textContent=letterTitle(e)+' · Тэнмиюка';
    heading.textContent=letterSubject(e);meta.textContent=[letterDate(e),e.slot==='special'?'Особое письмо · локальный шаблон, без Cloud.ru':'По расписанию · локальный шаблон, без Cloud.ru'].filter(Boolean).join(' · ');
    const label=e.favorite?'Убрать письмо из избранного':'Добавить письмо в избранное';
    star.replaceChildren(mailIcon('letterStar'),document.createTextNode(e.favorite?'В избранном':'В избранное'));
    star.setAttribute('aria-label',label);star.setAttribute('aria-pressed',String(e.favorite));star.title=label;star.hidden=false;
    refreshLocalRow(e);
  }
  async function change(values){
    if(!entry||state?.safe)return;
    star.disabled=true;status.textContent='';
    try{const data=await request('queen-letter',{localLetterId:mid,...values});
      if(!isLocalMail(data)||data.localLetterId!==mid)throw Error('Письмо больше недоступно.');
      updateLetterBadge(data.unreadCount);if(dialog.open)paint(data);else refreshLocalRow(data);
    }catch(e){if(dialog.open)status.textContent=e.message||'Не удалось сохранить изменение.';}
    finally{star.disabled=Boolean(state?.safe);}
  }
  star.onclick=()=>{if(!star.disabled&&entry)void change({favorite:!entry.favorite});};
  try{
    const data=await request('queen-post-open',{localLetterId:mid});
    if(!dialog.open)return false;
    if(!isLocalMail(data?.entry)||data.entry.localLetterId!==mid||typeof data.text!=='string'||!data.text.trim())
      throw Error('Исходное письмо больше недоступно.');
    paint(data.entry);sheet.textContent=data.text;decorateSignature(sheet,{text:data.text});sheet.hidden=false;
    mailMotion(sheet,'letterReveal');star.disabled=Boolean(state?.safe);
    if(!entry.read&&!state?.safe)await change({read:true});
    const toast=$('notice').querySelector('button[aria-label="Открыть новое письмо по расписанию"]');
    if(toast&&toast===previous)note();
    return true;
  }catch(e){heading.textContent='Письмо недоступно';status.textContent=e.message||'Не удалось открыть локальное письмо.';return false;}
}
function decorateMailRow(button,entry){
  button.dataset.ink=mailPalette(entry);button.classList.toggle('mailUnread',!entry.read);
  const icon=document.createElement('span');icon.className='mailRowSeal';icon.append(mailIcon('fox'));
  const words=document.createElement('span');words.className='mailRowText';
  const heading=document.createElement('strong');heading.textContent=letterSubject(entry);
  const detail=document.createElement('small');detail.textContent=[letterTitle(entry),isLocalMail(entry)?(entry.slot==='special'?'По событию':'По расписанию'):null,
    letterDate(entry)||(!isLocalMail(entry)?'Сообщение №'+entry.messageId:null)].filter(Boolean).join(' · ');
  const flags=document.createElement('span');flags.className='mailRowFlags';
  if(entry.favorite){const favorite=document.createElement('span');favorite.className='mailFavoriteMark';favorite.setAttribute('role','img');
    favorite.setAttribute('aria-label','Избранное');favorite.title='Избранное';favorite.append(mailIcon('letterStar'));flags.append(favorite);}
  const badge=document.createElement('small');badge.className='mailRowState';badge.textContent=entry.read?'Прочитано':'Новое';
  words.append(heading,detail);flags.append(badge);button.replaceChildren(icon,words,flags);
}
let lettersTicket=0,lettersCursor=null;
function resetLetters(){
  ++lettersTicket;lettersCursor=null;$('lettersList').replaceChildren();$('lettersListStatus').textContent='';$('lettersMore').hidden=true;
}
async function loadLetters(more=false){
  if(state?.queenLetters!==true||!$('lettersDialog').open)return;
  const before=more?lettersCursor:null;if(more&&!before)return;
  const ticket=++lettersTicket,filter=$('lettersFilter').value,favorites=filter==='favorites',unread=filter==='unread';
  if(!more)$('lettersList').replaceChildren();
  $('lettersMore').hidden=true;$('lettersListStatus').textContent='Открываю письма…';
  const valid=()=>ticket===lettersTicket&&$('lettersDialog').open&&filter===$('lettersFilter').value;
  try{
    const data=await request('queen-letters',{favorites,...(state?.queenScheduledLetters===true?{includeScheduled:true}:{}),...(unread?{unread:true}:{}),limit:24,...(before?{beforeId:before}:{})});
    if(!valid())return;
    if(!Array.isArray(data?.entries)||data.entries.length>24)throw Error('Письма недоступны.');
    updateLetterBadge(data.unreadCount);
    for(const entry of data.entries){
      const local=state?.queenScheduledLetters===true&&isLocalMail(entry);
      if(!local&&(!validLetter(entry)||typeof entry.conversationId!=='string'||!Number.isSafeInteger(entry.messageId)||entry.messageId<=0||typeof entry.title!=='string'))continue;
      const button=document.createElement('button');button.type='button';button.className='mailRow';button.disabled=sendInFlight&&!local;
      decorateMailRow(button,entry);if(local)button.dataset.localLetterId=String(entry.localLetterId);
      button.onclick=()=>{
        if(local){void openScheduledLetter(entry.localLetterId);return;}
        $('lettersDialog').close();
        void run(async()=>{
          await openThread(entry.conversationId,entry.messageId);
          const target=[...$('messages').children].find(el=>el.dataset.messageId===String(entry.messageId));
          if(!target||!await openLetter(target,entry.conversationId,entry.messageId,true))throw Error('Исходное письмо больше недоступно.');
          target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'start'});latestState();
        },'readerStatus');
      };
      $('lettersList').append(button);
    }
    lettersCursor=data.more===true&&Number.isSafeInteger(data.nextBeforeId)&&data.nextBeforeId>0&&(!before||data.nextBeforeId<before)?data.nextBeforeId:null;
    $('lettersMore').hidden=!lettersCursor;
    $('lettersListStatus').textContent=$('lettersList').childElementCount?'Нажми на письмо, чтобы открыть его в чате.':lettersCursor?'На этой странице нет доступных писем.':favorites?'Пока нет избранных писем.':unread?'Все письма прочитаны.':'Пока нет писем. Попроси Тэнмиюку написать послание.';
  }catch(error){if(valid())$('lettersListStatus').textContent=error.message||'Письма недоступны.';}
}
$('lettersButton').onclick=()=>runLocal(async()=>{
  resetLetters();$('lettersFilter').value='all';$('lettersDialog').showModal();await loadLetters();
});
$('lettersFilter').onchange=()=>{resetLetters();void loadLetters();};
$('closeLetters').onclick=()=>$('lettersDialog').close();
$('lettersDialog').addEventListener('close',resetLetters);
$('lettersMore').onclick=()=>void loadLetters(true);
let marksTicket=0,marksCursor=null;
function resetMarks(){
  ++marksTicket;marksCursor=null;$('sceneMarks').open=false;
  $('sceneMarksList').replaceChildren();$('sceneMarksMore').hidden=true;$('sceneMarksStatus').textContent='';
}
async function loadMarks(more=false){
  if(state?.sceneBookmarks!==true||!$('history').open||!$('sceneMarks').open)return;
  const ticket=++marksTicket, beforeId=more?marksCursor:null;
  if(more&&!beforeId)return;
  if(!more)$('sceneMarksList').replaceChildren();
  $('sceneMarksStatus').textContent='Загружаю закладки…';$('sceneMarksMore').hidden=true;
  const valid=()=>ticket===marksTicket&&$('history').open&&$('sceneMarks').open;
  try{
    const data=await request('scene-bookmarks',{limit:24,...(beforeId?{beforeId}:{})});
    if(!valid())return;
    if(!Array.isArray(data?.entries)||data.entries.length>24)throw Error('Закладки недоступны.');
    const nodes=[];
    for(const entry of data.entries){
      if(typeof entry?.conversationId!=='string'||!Number.isSafeInteger(entry.messageId)||entry.messageId<=0||typeof entry.title!=='string')continue;
      const button=document.createElement('button');button.type='button';button.className='sceneMarkRow';
      const text=document.createElement('strong');text.textContent=entry.sceneTitle||entry.title;
      const detail=document.createElement('small');detail.textContent=(entry.sceneTitle?entry.title+' · ':'')+'Сообщение №'+entry.messageId;
      button.append(text,detail);button.disabled=sendInFlight;
      button.onclick=()=>{$('history').close();void run(()=>openThread(entry.conversationId,entry.messageId));};
      nodes.push(button);
    }
    $('sceneMarksList').append(...nodes);
    marksCursor=data.more===true&&Number.isSafeInteger(data.nextBeforeId)&&data.nextBeforeId>0&&(!beforeId||data.nextBeforeId<beforeId)?data.nextBeforeId:null;
    $('sceneMarksMore').hidden=!marksCursor;
    $('sceneMarksStatus').textContent=$('sceneMarksList').children.length?'Закладки на этом компьютере.':marksCursor?'На этой странице нет доступных сцен.':'Пока нет избранных сцен.';
  }catch(error){if(valid())$('sceneMarksStatus').textContent=error.message||'Закладки недоступны.';}
}
$('sceneMarks').addEventListener('toggle',()=>{if($('sceneMarks').open)void loadMarks();else ++marksTicket;});
$('sceneMarksMore').onclick=()=>void loadMarks(true);
let historySearchTicket=0, historySearchTimer=0;
function historySearchState(value='') { $('historySearchStatus').textContent=value; }
function queueHistorySearch(){
  const ticket=++historySearchTicket;
  clearTimeout(historySearchTimer);
  const query=$('historySearch').value.trim(),offsetMinutes=-new Date().getTimezoneOffset();
  if(!query){historySearchState();historyList();return;}
  $('threads').replaceChildren();historySearchState('Ищу на этом компьютере…');
  historySearchTimer=setTimeout(async()=>{
    const valid=()=>ticket===historySearchTicket && $('history').open && $('historySearch').value.trim()===query && -new Date().getTimezoneOffset()===offsetMinutes;
    try{
      const data=await request('history-search',{query,offsetMinutes});
      if(!valid())return;
      if(!Array.isArray(data.turns) || data.turns.length>10)throw Error('Некорректный результат поиска.');
      const nodes=data.turns.map(turn=>{
        if(typeof turn.text!=='string' || typeof turn.conversationId!=='string' || !Number.isSafeInteger(turn.userId))throw Error('Некорректная ссылка на сообщение.');
        const result=document.createElement('button');result.type='button';result.className='historyMatch';
        // Text content only: historical user/model content is never interpreted as HTML.
        const quote=document.createElement('span');quote.textContent=turn.text;result.append(quote);
        if(['related','concept','semantic'].includes(turn.matchType))result.title='Приблизительное тематическое или смысловое совпадение';
        else if(['lexical','exact'].includes(turn.matchType))result.title='Совпадение по словам';
        result.disabled=sendInFlight;result.onclick=()=>{ $('history').close();run(()=>openThread(turn.conversationId,turn.userId)); };
        return result;
      });
      $('threads').replaceChildren(...nodes);
      historySearchState(nodes.length ? 'Найдено: '+nodes.length+(data.more?' (уточните запрос для остальных)':'')+' · нажмите на фрагмент для перехода.' : data.status==='not-found'?'Совпадений нет в доступном архиве. Это не доказывает, что события не было.':'Совпадений нет. Попробуйте уточнить тему.');
    } catch(err){ if(valid()){ $('threads').replaceChildren();historySearchState(err.message || 'Поиск недоступен.'); } }
  },240);
}
$('historySearch').oninput=queueHistorySearch;
$('history').addEventListener('close',()=>{++historySearchTicket;clearTimeout(historySearchTimer);$('threads').replaceChildren();resetMarks();});
$('historyButton').onclick = () => runLocal(async () => {
  const freshState=await request('state',{includeScheduled:true});state.chats=freshState.chats;updateLetterBadge(freshState.queenLettersUnread);
  $('historySearch').value='';historySearchState();historyList();resetMarks();
  $('history').showModal();
});
$('closeHistory').onclick = () => $('history').close();
$('new').onclick = () => run(async () => { await openThread(''); $('text').focus(); });
function resizeComposer(){
  const el=$('text');el.rows=2;el.style.height='auto';
  // scrollHeight also includes soft-wrapped lines, unlike counting newlines.
  const natural=el.scrollHeight;
  if(natural>0){const style=getComputedStyle(el),borders=(parseFloat(style.borderTopWidth)||0)+(parseFloat(style.borderBottomWidth)||0),max=parseFloat(style.maxHeight);
    const cap=Number.isFinite(max)?max:Math.max(80,Math.min(window.innerHeight*.28,220));el.style.height=Math.ceil(Math.min(natural+borders,cap))+'px';}
}
$('text').oninput = () => {
  const follow=nearBottom()&&!historyPage.nextAfterId;scheduleDraft();resizeComposer();if(follow)toLatest();controls();schedulePosition();
};
window.addEventListener('resize',()=>{const follow=nearBottom()&&!historyPage.nextAfterId;resizeComposer();if(follow)toLatest();},{passive:true});
$('text').onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !mobile()) {
    event.preventDefault();
    if (!$('send').disabled) $('sendForm').requestSubmit();
    else if ((!connected || !selected) && !blocked()) setup();
  }
};
// Show the exact material, not a summary or just a link. Long turns remain
// readable on a phone; unlike window.confirm(), the body is never truncated.
function confirmRecall(summary, sections, requiredLetter=false) {
  const box = $('recallDialog');
  $('recallSummary').textContent = summary;
  const without=box.querySelector('button[value=without]');without.hidden=requiredLetter;
  const nodes=sections.map(([title,text])=>{
    const wrap=document.createElement('section'), label=document.createElement('h3'), quote=document.createElement('pre');
    label.textContent=title; quote.textContent=text; wrap.append(label,quote); return wrap;
  });
  $('recallProof').replaceChildren(...nodes);
  box.returnValue='';
  return new Promise(resolve=>{
    box.addEventListener('close',()=>{
      $('recallProof').replaceChildren();without.hidden=false;
      resolve(box.returnValue);
    },{once:true});
    box.showModal();
  });
}
function localEvidence(data,hasManual) {
  if(!data || !Array.isArray(data.memories) || !Array.isArray(data.turns) || data.turns.length>1)
    throw Error('Некорректный результат локального поиска.');
  const notes=hasManual ? [] : data.memories.slice(0,3);
  const turns=data.turns;
  for(const n of notes) if(typeof n?.text!=='string' || !n.text.trim() || typeof n.memoryId!=='string' || !Number.isInteger(n.version))
    throw Error('Не удалось проверить запись памяти.');
  for(const t of turns) if(typeof t?.text!=='string' || !t.text.trim() || typeof t.conversationId!=='string' ||
      !Number.isInteger(t.userId) || !Number.isInteger(t.assistantId) || typeof t.digest!=='string' || !t.digest ||
      (t.scope==='older-current'&&(!current||t.conversationId!==current))||
      (t.conversationId===current&&t.scope!=='older-current'))
    throw Error('Не удалось проверить прошлую реплику.');
  const conflicts=data.conflicts===undefined?[]:data.conflicts;
  if(!Array.isArray(conflicts)||conflicts.length>4||conflicts.some(n=>typeof n?.memoryId!=='string'||!Number.isSafeInteger(n.version)||n.version<=0||typeof n.text!=='string'||!n.text.trim()))
    throw Error('Не удалось проверить возможное противоречие памяти.');
  const checkpoint=data.checkpoint ?? null;
  if(checkpoint!==null && (typeof checkpoint.text!=='string' || !checkpoint.text.trim() || checkpoint.conversationId!==current ||
      !Number.isSafeInteger(checkpoint.firstMessageId) || !Number.isSafeInteger(checkpoint.lastMessageId) ||
      !Number.isSafeInteger(checkpoint.version) || typeof checkpoint.digest!=='string' || !/^[0-9a-f]{64}$/.test(checkpoint.digest)))
    throw Error('Не удалось проверить контрольную точку сцены.');
  // This is a local alert, never a candidate for the outgoing context.
  const contradicted=new Set(conflicts.map(n=>n.memoryId+':'+n.version));
  return {notes:notes.filter(n=>!contradicted.has(n.memoryId+':'+n.version)),turns,checkpoint,conflicts};
}
async function sendPrepared(body,stream){
  const text=body.text;
    const previous = {...draft};
    const rid = crypto.randomUUID();
    body.requestId = rid;
    body.visualize = true; // optional local completion receipts only
    if(state?.historyDates===true)body.includeDates=true;
    if(stream)body.stream=true;
    draft.requestId = rid;
    draft.sentText = $('text').value;
    // Never start paid work unless its recovery handle is durably saved.
    try { await flushDraft(); } catch (err) { draft=previous; throw err; }
    sendInFlight=true;controls(); // Durable id: safe local-only actions can run.
    const follow=nearBottom();
    const own = message('user', text,'',follow);
    const pending = message('pending', 'Тэнмиюка отвечает…','',follow);
    if(!follow)latestState();
    const stop=stream?watchProgress(rid,body.id,pending):()=>{};
    try {
      const result = await request('send', body);
      stop();
      await applyResult(result,body);
    } catch (error) {
      stop();
      own.remove();
      pending.remove();
      $('welcome').hidden = $('messages').childElementCount > 0;
      const detail = error instanceof TypeError ? 'Связь прервана.' : error.message;
      if (!draft?.requestId) throw error;
      try {
        await checkResult();
        if (draft?.requestId) note(detail + ' ' + $('notice').textContent);
      } catch (_) {
        note(detail + ' Исход отправки неизвестен. Проверьте результат без повтора запроса.');
      }
    } finally {sendInFlight=false;controls();}
}
$('sendForm').onsubmit = async event => {
  event.preventDefault();
  if ($('send').disabled || busy || worldWorking) return;
  if(state?.worldResearch===true&&!blocked()&&worldIntent($('text').value)&&!(worldBypass?.raw===$('text').value&&worldBypass?.cid===current)){
    void openWorld($('text').value);return;
  }
  worldBypass=null;
  await run(async () => {
    const raw=$('text').value, text=raw.trim(), sources=files();
    // One device offset (minutes east of UTC) for this user-initiated send and its local preview.
    const offsetMinutes=-new Date().getTimezoneOffset();
    const body = {id:current, model:selected, text, offsetMinutes, project:$('project').checked, files:sources, confirmed:true,...(state?.sceneBookmarks===true?{sceneMarks:true}:{}),...(state?.queenLetters===true?{letterMarks:true}:{})};
    const manual=memory()?.payload() || {}, memoryPreview=memory()?.preview() || '';
    const enabled=$('autoRecall').checked;
    const stream=state.streaming===true && $('streamAnswer').checked;
    // Freeze the exact intent before asynchronous local selection. IDs and
    // versions are rechecked server-side, including after a cross-tab edit.
    const unchanged=()=>current===body.id && selected===body.model && $('text').value===raw &&
      -new Date().getTimezoneOffset()===offsetMinutes &&
      !draft?.requestId && (state.streaming===true && $('streamAnswer').checked)===stream && $('autoRecall').checked===enabled && $('project').checked===body.project &&
      JSON.stringify(files())===JSON.stringify(sources) &&
      JSON.stringify(memory()?.payload() || {})===JSON.stringify(manual) && (memory()?.preview() || '')===memoryPreview;
    let notes=[],turns=[],checkpoint=null,replySource=null,replyText='',conflicts=[];
    const typedReply=state?.queenLetters===true?replyDraft(raw):null;
    if(typedReply){
      if(!typedReply.text.trim()){note('Напиши свой ответ на письмо.');return;}
      try{
        const preview=await request('queen-letter-preview',{id:body.id,text,model:selected});
        const source=preview?.source;
        if(!source||source.conversationId!==body.id||source.messageId!==typedReply.messageId||
          typeof source.digest!=='string'||!/^[0-9a-f]{64}$/.test(source.digest)||typeof preview.text!=='string'||!preview.text.trim()){
          throw Error('Исходное письмо не найдено или изменилось.');
        }
        replySource={conversationId:source.conversationId,messageId:source.messageId,digest:source.digest};replyText=preview.text;
      }catch(error){note(error.message||'Исходное письмо недоступно. Ничего не отправлено.');return;}
    }
    // A reply is deliberately bound to the exact selected letter, not another
    // automatic memory search. Manually chosen context still needs consent.
    if(enabled&&!typedReply) {
      note('Подбираю контекст на этом компьютере…');
      try {
        const data=await request('recall-preview',{text,id:body.id,offsetMinutes,model:selected});
        ({notes,turns,checkpoint,conflicts}=localEvidence(data,Boolean(manual.memory?.length)));
      } catch(_) {
        note('Локальный подбор недоступен. Ничего не отправлено. Можно отключить подбор в разделе «Долгая память».');
        return;
      }
    }
    if(!unchanged()) {note('Черновик или выбранные данные изменились. Проверьте и отправьте ещё раз.');return;}
    if(conflicts.some(n=>manual.memory?.some(m=>m.memoryId===n.memoryId&&m.version===n.version))){
      note('Выбранная запись противоречит твоей текущей поправке. Сними отметку в разделе «Долгая память»; ничего не отправлено.');return;
    }
    note();
    const summary=(replySource?'Твой ответ и показанное исходное письмо. Модель: ':'Сообщение и до 10 последних пар реплик текущего диалога. Модель: ')+selected+
      '. Возможна оплата по тарифу.'+(body.project?' Включена диагностика проекта.':'')+
      (sources.length?' Также отправятся файлы целиком: '+sources.join(', ')+'.':'');
    if(notes.length || turns.length || checkpoint || replySource || conflicts.length) {
      const shown=[];
      if(replySource)shown.push(['Исходное письмо №'+replySource.messageId+' · точный текст',replyText]);
      if(memoryPreview) shown.push(['Вы выбрали вручную',memoryPreview]);
      for(const n of notes){
        const label=n.matchType==='transfer_lead'?'Опыт в двух других условиях · применимость здесь ещё не проверена':n.matchType==='reported_result'?'В похожем вопросе с этой моделью вы отметили, что совет помог':n.matchType==='semantic'?'Приблизительно похожая запись':n.matchType==='character_profile'?'Подтверждённая автором черта королевы':n.kind==='lesson'?'Подобранный урок':'Подобранный факт';
        shown.push([label+(typeof n.freshness?.label==='string'?' · '+n.freshness.label:''),n.text]);
      }
      for(const t of turns) shown.push([t.scope==='older-current'?'Ранний фрагмент этого диалога · точный текст':t.matchType==='semantic'?'Приблизительно похожий прошлый разговор':'Фрагмент прошлого разговора',t.text]);
      for(const c of conflicts) shown.push(['Локальное противоречие · запись не отправится и пока не изменена',c.text]);
      if(checkpoint)shown.push(['Контрольная точка художественной сцены',checkpoint.text]);
      const choice=await confirmRecall(summary+(replySource?' Подтверди отправку именно этого письма и твоего ответа.':' Для обычных сообщений разрешение действует до перезагрузки страницы; для подобранной памяти подтверждение требуется каждый раз.'),shown,Boolean(replySource));
      if(choice==='without') {
        $('autoRecall').checked=false;
        note('Подбор выключен. Ничего не отправлено. Записи, выбранные вручную, не изменены.');
        return;
      }
      if(choice!=='allow') {note('Отправка отменена. Текст остался в черновике.');return;}
    } else if (permission !== selected || sources.length || memoryPreview || body.project) {
      const prompt = 'Отправить в Cloud.ru? '+summary +
        (memoryPreview ? '\nВыбранные записи памяти:\n' + memoryPreview : '') +
        '\nДля обычного чата разрешение действует до перезагрузки страницы.';
      if (!confirm(prompt)) return;
    }
    if(!unchanged()) {note('Данные изменились. Проверьте и отправьте ещё раз.');return;}
    permission=selected;
    if(replySource)Object.assign(body,{letterReply:replySource,letterReplyConfirmed:true});
    if(memoryPreview) Object.assign(body,manual);
    else if(notes.length) Object.assign(body,{memory:notes.map(({memoryId,version})=>({memoryId,version})),memoryConfirmed:true});
    if(turns.length) Object.assign(body,{recall:turns.map(({conversationId,userId,assistantId,digest})=>({conversationId,userId,assistantId,digest})),recallConfirmed:true});
    if(checkpoint){const {conversationId,firstMessageId,lastMessageId,version,digest}=checkpoint;Object.assign(body,{checkpoint:{conversationId,firstMessageId,lastMessageId,version,digest},checkpointConfirmed:true});}
    await sendPrepared(body,stream);
  });
  $('text').focus({preventScroll:true});
};
$('panel').onclick = () => panel(!panelOpen);
$('closeSide').onclick = () => panel(false);
$('setup').onclick = setup;
$('activeModel').onclick=()=>{panel(true);$('models').scrollIntoView({block:'center'});$('models').focus();};
$('openGrowth').onclick=()=>{panel(true);memory()?.openTree();};
$('attach').onclick = () => {
  panel(true);
  $('files').open = true;
  $('files').scrollIntoView({block:'start'});
};
$('choices').onchange = controls;
document.addEventListener('keydown', e => { if (e.key !== 'Escape'||document.querySelector('dialog[open]'))return;const menu=$('messages').querySelector('details.messageActions[open]');if(menu){menu.open=false;menu.querySelector('summary')?.focus({preventScroll:true});return;}if(readingMode&&!busy&&!localBusy){$('readerToggle').click();return;}if(panelOpen&&mobile())panel(false); });
matchMedia('(max-width:780px)').addEventListener('change', () => panel(!readingMode&&!mobile()));
// Local post only. Polling reads durable status; it cannot start a model call.
let postLatest=null,postPollBusy=false,postSettingsBusy=false;
function localScheduleView(data){
  if(typeof data?.morning!=='boolean'||typeof data?.evening!=='boolean')return;
  $('queenMorning').checked=data.morning;$('queenEvening').checked=data.evening;
  $('queenSpecialRow').hidden=typeof data.special!=='boolean';if(typeof data.special==='boolean')$('queenSpecial').checked=data.special;
  const disabled=state?.safe===true||postSettingsBusy;
  $('queenMorning').disabled=$('queenEvening').disabled=$('queenSpecial').disabled=disabled;
}
async function checkScheduledPost(first=false){
  if(state?.queenScheduledLetters!==true||postPollBusy||postSettingsBusy||(!first&&(busy||localBusy||letterWriting||document.visibilityState==='hidden')))return;
  postPollBusy=true;
  const observedUnread=letterUnread;
  try{
    const data=await request('queen-schedule-status');
    if(busy||localBusy||letterWriting||postSettingsBusy)return;
    const latest=Number.isSafeInteger(data?.latest?.localLetterId)&&data.latest.localLetterId>0?data.latest.localLetterId:null;
    const changed=!first&&latest!==null&&(postLatest===null||latest>postLatest)&&data.latest.read===false;
    postLatest=latest;
    // A concurrent archive action may already have updated the badge.
    if(observedUnread===letterUnread)updateLetterBadge(data.unreadCount);
    localScheduleView(data);
    if(changed&&!document.querySelector('dialog[open]')&&($('notice').hidden||$('notice').textContent==='Ответ сохранён в истории.')){
      note('Получено письмо от Тэнмиюки.');
      const open=document.createElement('button');open.type='button';open.className='letterNoticeOpen';open.textContent='Открыть';
      open.setAttribute('aria-label','Открыть новое письмо по расписанию');
      open.onclick=()=>{if(!busy&&!localBusy&&!letterWriting)void openScheduledLetter(latest);};
      $('notice').append(open);
    }
  }catch{ /* Durable archive remains available; retry next poll. */ }
  finally{postPollBusy=false;}
}
async function editLetterSchedule(){
  if(state?.safe||state?.queenScheduledLetters!==true||postSettingsBusy)return;
  postSettingsBusy=true;
  $('queenMorning').disabled=$('queenEvening').disabled=$('queenSpecial').disabled=true;
  const status=$('queenScheduleStatus');
  try{
    const data=await request('queen-post-settings',{morning:$('queenMorning').checked,evening:$('queenEvening').checked,...(!$('queenSpecialRow').hidden?{special:$('queenSpecial').checked}:{})});
    if(typeof data?.morning!=='boolean'||typeof data?.evening!=='boolean')throw Error('Не удалось сохранить расписание.');
    postSettingsBusy=false;localScheduleView(data);
    status.textContent='Расписание сохранено. По времени компьютера, без Cloud.ru.';
  }catch(e){
    status.textContent=e.message||'Не удалось сохранить расписание.';
    postSettingsBusy=false;
    try{localScheduleView(await request('queen-post-settings'));}catch{}
  }finally{postSettingsBusy=false;}
}
$('queenMorning').onchange=$('queenEvening').onchange=$('queenSpecial').onchange=()=>void editLetterSchedule();
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')void checkScheduledPost();});
async function health() {
  const result = await (await fetch('/health',{cache:'no-store'})).json();
  if (token && token !== result.instance) { location.reload(); return; }
  token = result.instance;
  $('server').textContent = 'Сервер работает';
  $('server').classList.add('ok');
  for (const k of ['python','sqlite','port']) $(k).textContent = result[k];
  $('mode').textContent = result.mode === 'safe' ? 'Резервный' : 'Основной';
  $('node').textContent = result.node ? 'Готов' : 'Не задействован';
  $('database').textContent = {ready:'Подключена',readonly:'Только чтение',unavailable:'Недоступна'}[result.database.status];
  $('launches').textContent = result.database.launches ?? '—';
}
// Research is deliberately distinct from private chat retrieval. Only public,
// user-previewed search terms reach the chosen search endpoint.
function worldIntent(raw){
  const t=typeof raw==='string'?raw.trim():'';
  if(!t||t.length>1200||replyDraft(t)||/^(?:в нашей|по замыслу|процитируй|не надо|не ищи)/i.test(t))return '';
  // Recognise a few common spoken/typed forms, without rewriting the
  // public query itself or silently dispatching any user text.
  if(/^(?:какие|какая|какиe|какее|каки)\s+(?:(?:сегодня|сейчас|свежие|последние)\s+)?(?:новости|новсти|новсоти|новостии)\s+[^«»"\n?!]{2,130}\??$/iu.test(t))return t;
  const explicit=t.match(/^(?:найди|наиди|поищи|посмотри|проверь|изучи|погугли)\s+(?:мне\s+)?(?:в интернете|в интеренете|в интеренте|в сети|в вебе)\s*[:,—-]?\s*(.+)$/i);
  if(explicit)return explicit[1].trim();
  if(/^(?:найди|поищи|посмотри|проверь|покажи)\s+(?:мне\s+)?(?:новости|фото|картинки|видео|цены|исследования|научные статьи|публичные посты|на github|на гитхабе|на форумах|в вк|в телеграме)\s+.+$/iu.test(t))return t;
  const info=t.match(/^(?:найди|поищи)\s+(?:мне\s+)?(?:информацию|сведения|новости)\s+(?:о|об|про|по)\s+(.+)$/i);if(info)return info[1].trim();
  if(/^(?:свежие|последние|сегодняшние) новости(?:\s|$)|^какие\s+(?:сегодня|сейчас)\s+новости|^что нового\s+(?:сегодня|сейчас)|^(?:курс|цена)\s+.{1,80}\s+(?:сегодня|сейчас)\??$/i.test(t))return t;
  return '';
}
let worldPrompt=null,worldPreview=null,worldData=null,worldWorking=false,worldBypass=null;
const el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!==undefined)x.textContent=txt;return x;};
function worldStatus(text=''){$('worldStatus').textContent=text;}
function worldSourceIds(){return [...$('worldSourceList').querySelectorAll('input:checked')].map(e=>e.value);}
function worldSourceItems(){const wanted=new Set(worldSourceIds());return (worldData?.results||[]).filter(r=>wanted.has(String(r.id)));}
function worldSafeLink(href){
  try{const u=new URL(href);if(u.protocol==='https:'&&!u.username&&!u.password)return u.href;}catch{}return '';
}
function shortWorldDate(value,clock=false){
  if(typeof value!=='string')return '';
  const d=new Date(value);if(!Number.isFinite(d.valueOf()))return value;
  return d.toLocaleString('ru-RU',{dateStyle:'short',...(clock?{timeStyle:'short'}:{})});
}
function worldDate(r){return [r.publisher,r.kind==='pdf-extract'?'Прочитанный фрагмент PDF':r.kind==='page-extract'?'Прочитанный фрагмент':'Фрагмент выдачи',r.sourceDate?(r.dateKind==='revision'?'Редакция страницы: ':r.dateKind==='page-publication'?'Дата публикации по метаданным страницы: ':'Дата по данным выдачи: ')+shortWorldDate(r.sourceDate):'Дата источника неизвестна',r.accessedAt?'Проверено '+shortWorldDate(r.accessedAt,true):null].filter(Boolean).join(' · ');}
function worldPlanOptions(){
  const provider=$('worldProvider').value,general=provider==='searxng';
  const language=general?$('worldLanguage').value:provider==='wiki-zh'?'zh-CN':provider==='wiki-en'?'en':'ru';
  return {language,intent:general?$('worldFocus').value:'general',timeRange:general?$('worldFresh').value:'',domain:general?$('worldDomain').value.trim().toLowerCase():'',
    queries:$('worldVariants').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)};
}
function wantsWorldPlan(){
  const options=worldPlanOptions();
  return $('worldPlan').checked||options.queries.length>0||$('worldProvider').value==='searxng'&&(options.language!=='ru'||options.intent!=='general'||options.timeRange||options.domain);
}
function worldMulti(){return $('worldProvider').value==='auto';}
let worldV4=false;
function worldTrail(step){const n=$('worldTrail');n.hidden=!worldV4;[...n.children].forEach((x,i)=>{x.dataset.done=String(i<step);if(i===step)x.setAttribute('aria-current','step');else x.removeAttribute('aria-current');});}
function worldProgress(text){$('worldStage').textContent=text;$('worldSearching').hidden=false;}
const canWorldRead=r=>r?.readable===true&&Boolean(worldSafeLink(r.url))&&!r.deep;
function worldAutoPreviewText(p){
  const steps=p.plan?.steps;
  if(Array.isArray(steps)&&!steps.length)throw Error(p.plan.warnings?.filter(x=>typeof x==='string').join(' ')||'Для этой темы нет доступных источников.');
  if(typeof p.previewDigest!=='string'||!Array.isArray(steps)||steps.length>12||
     steps.some(x=>typeof x?.provider!=='string'||typeof x.query!=='string'||typeof x.destination!=='string'))throw Error('План неполон. Ничего не отправлено.');
  return 'Проверь, что в открытых запросах нет личного. После подтверждения:\n'+(p.plan.scope?'Ограничения: '+JSON.stringify(p.plan.scope)+'\n':'')+steps.map((x,i)=>{
    const params=[x.language&&'язык: '+x.language,x.category&&'категория: '+x.category,x.timeRange&&'период: '+x.timeRange,x.domain&&'домен: '+x.domain,x.note, x.params&&'Параметры: '+JSON.stringify(x.params),x.parameters&&'Параметры: '+JSON.stringify(x.parameters)].filter(Boolean).join(' · ');
    return (i+1)+'. '+(x.conditional?'Запасной шаг · только при необходимости\n':'')+x.query+'\n'+x.provider+' → '+x.destination+(params?'\n'+params:'');
  }).join('\n\n')+'\n\n'+[...(Array.isArray(p.plan.warnings)?p.plan.warnings:[]),p.notice,'Выдача сохранится на компьютере. Модели она не отправится.'].filter(Boolean).join(' ');
}
function worldButtons(){
  const blockedHere=worldWorking||state?.safe||state?.offline;
  $('worldSearch').disabled=blockedHere||!$('worldQuery').value.trim();
  $('worldQuery').disabled=$('worldProvider').disabled=worldWorking;
  const auto=worldMulti(), general=$('worldProvider').value==='searxng';
  $('worldAdvanced').dataset.auto=String(auto);$('worldAutoFields').hidden=!auto;$('worldScope').hidden=!auto||!worldV4;$('worldSite').disabled=$('worldCity').disabled=$('worldFeedUrl').disabled=worldWorking;
  if(!auto&&!general)$('worldLanguage').value=$('worldProvider').value==='wiki-zh'?'zh-CN':$('worldProvider').value==='wiki-en'?'en':'ru';
  $('worldLanguage').disabled=worldWorking||(!general&&!auto);$('worldCategory').disabled=worldWorking;
  for(const id of ['worldFocus','worldFresh','worldDomain'])$(id).disabled=worldWorking||!general;
  $('worldPlan').disabled=$('worldVariants').disabled=worldWorking||auto;$('worldFollowUp').disabled=worldWorking;
  $('worldCancelPlan').hidden=!worldPreview;$('worldCancelPlan').disabled=worldWorking;
  const items=worldSourceItems(),canRead=items.length>0&&items.length<=3&&items.every(canWorldRead);
  $('worldBatchRead').hidden=worldData?.provider!=='multi'||!items.length;
  $('worldBatchRead').disabled=blockedHere||!canRead;
  $('worldBatchRead').title='Выбери от одной до трёх страниц с поисковыми фрагментами';
  $('worldEndpointSave').disabled=blockedHere;$('worldClose').disabled=worldWorking;
  $('worldSkip').hidden=!(worldPrompt?.raw!==null&&worldPrompt?.raw!==undefined&&connected&&selected);$('worldSkip').disabled=worldWorking;
  const n=worldSourceIds().length;
  $('worldSave').disabled=worldWorking||state?.safe||worldData?.provider==='library'||!n||n>5;
  $('worldAnswer').disabled=blockedHere||!n||n>5||!connected||!selected||Boolean(draft?.requestId);
  controls();
}
function worldResetPreview(clear=true){
  worldPreview=null;worldTrail(clear?0:worldData?2:0);$('worldPreview').hidden=true;$('worldSearch').textContent='Проверить запрос';
  if(clear){worldData=null;$('worldResults').hidden=true;$('worldSourceList').replaceChildren();$('worldAttempts').hidden=$('worldQuality').hidden=$('worldFollowUp').hidden=true;}
  worldButtons();
}
async function openWorld(raw=''){
  if(state?.worldResearch!==true||busy||localBusy||document.querySelector('dialog[open]'))return;
  worldPrompt=raw?{text:raw.trim(),raw,cid:current,model:selected}:null;
  $('worldQuery').value=raw?worldIntent(raw):'';
  $('worldCategory').value='auto';$('worldPlan').checked=Boolean(raw&&/сравн|сопостав|подробн|исследован/i.test(raw));$('worldLanguage').value='ru';$('worldFocus').value='general';$('worldFresh').value='';$('worldDomain').value='';$('worldVariants').value='';$('worldAdvanced').open=$('worldPlan').checked;
  worldV4=false;$('worldScope').hidden=true;$('worldUtility').hidden=true;$('worldFeedUrl').value=$('worldCity').value=$('worldSite').value='';$('worldFeedField').hidden=true;worldResetPreview();worldStatus('');$('worldKnowledge').open=false;
  $('worldDialog').showModal();$('worldQuery').focus();
  try{
    const settings=await request('world-status');
    if(!$('worldDialog').open)return;
    $('worldEndpoint').value=typeof settings.endpoint==='string'?settings.endpoint:'';
    $('worldProvider').querySelector('option[value=searxng]').disabled=!settings.endpoint;
    worldV4=settings.deepResearchAvailable===true;worldTrail(0);worldUtilities(settings);
    const opt=$('worldProvider').querySelector('[value=auto]');opt.hidden=opt.disabled=settings.autoAvailable!==true;
    $('worldProvider').value=settings.autoAvailable===true?'auto':['wiki-ru','wiki-en','wiki-zh','searxng'].includes(settings.provider)&&!(settings.provider==='searxng'&&!settings.endpoint)?settings.provider:'wiki-ru';
  }catch(e){worldStatus(e.message);}
  worldButtons();window.TenWorldHistory?.onOpen();
}
$('worldButton').onclick=()=>void openWorld(worldIntent($('text').value)?$('text').value:'');
$('worldCancelPlan').onclick=()=>{worldResetPreview(false);worldStatus('План отменён. Запрос не отправлен.');$('worldQuery').focus();};
$('worldClose').onclick=()=>$('worldDialog').close();
$('worldSkip').onclick=()=>{if(worldWorking||!worldPrompt?.raw||!connected||!selected||current!==worldPrompt.cid||$('text').value!==worldPrompt.raw)return;worldBypass={raw:worldPrompt.raw,cid:current};$('worldDialog').close();$('sendForm').requestSubmit();};
$('worldDialog').addEventListener('cancel',e=>{if(worldWorking)e.preventDefault();});
$('worldQuery').oninput=()=>{if(worldPrompt?.raw===null)worldPrompt=null;$('worldVariants').value='';worldResetPreview();};
$('worldProvider').onchange=()=>{if(worldPrompt?.raw===null)worldPrompt=null;$('worldVariants').value='';worldResetPreview();};
for(const id of ['worldFeedUrl','worldSite','worldCity'])$(id).addEventListener('input',()=>worldResetPreview());
for(const id of ['worldPlan','worldLanguage','worldCategory','worldFocus','worldFresh','worldDomain','worldVariants'])$(id).addEventListener(id==='worldDomain'||id==='worldVariants'?'input':'change',()=>worldResetPreview());
$('worldEndpointSave').onclick=async()=>{
  if(worldWorking||state?.safe||state?.offline)return;
  const endpoint=$('worldEndpoint').value.trim();
  if(!confirm('Сохранить этот адрес поисковика? Публичные запросы будут отправляться на него только после просмотра.'))return;
  worldWorking=true;worldButtons();
  try{
    const settings=await request('world-settings',{provider:endpoint?'searxng':'wiki-ru',endpoint,confirmed:true});
    $('worldProvider').querySelector('option[value=searxng]').disabled=!settings.endpoint;
    $('worldProvider').value=settings.autoAvailable===true||worldMulti()?'auto':settings.provider||'wiki-ru';worldResetPreview();worldStatus('Настройки поиска сохранены.');
  }catch(e){worldStatus(e.message);}
  finally{worldWorking=false;worldButtons();}
};
function worldEvidence(container,rows,ids){
  for(const id of [...new Set(ids)].slice(0,8)){const r=rows.find(x=>x.id===id),url=r&&worldSafeLink(r.url);if(!url)continue;
    const a=el('a','worldCitation',r.title||r.publisher||url);a.href=url;a.rel='noopener noreferrer';a.target='_blank';container.append(a);}
}
function worldNavigation(dst,data){
  const n=data.researchNavigation,rows=data.results;if(!n||!Array.isArray(rows))return;
  const section=el('details','worldNavigation');section.append(el('summary','','Ход исследования'));
  const add=(name,entries,format)=>{if(!Array.isArray(entries)||!entries.length)return;const group=el('section');group.append(el('h4','',name));
    for(const entry of entries.slice(0,12)){if(!entry||typeof entry!=='object')continue;const line=el('div','worldFinding'),[desc,ids]=format(entry);
      if(!desc||typeof desc!=='string'||!ids.some(id=>rows.some(r=>r.id===id)))continue;line.append(el('p','',desc));worldEvidence(line,rows,ids);group.append(line);}
    if(group.children.length>1)section.append(group);};
  add('Возможные первоисточники',n.primaryCandidates,x=>[x.reason,[x.sourceId]]);
  add('Возможные перепечатки',n.storyGroups,x=>[x.reason||x.title,Array.isArray(x.sourceIds)?x.sourceIds:[]]);
  add('Даты событий по тексту',n.events,x=>[[x.date,x.label,x.quote].filter(Boolean).join(' · '),[x.sourceId]]);
  add('Хронология публикаций',n.timeline,x=>[[x.date&&shortWorldDate(x.date),x.label].filter(Boolean).join(' · '),[x.sourceId]]);
  const f=n.freshness;if(f&&[f.dated,f.undated,f.stale].every(Number.isInteger))section.append(el('p','worldEvidenceNote','С датой: '+f.dated+' · Без даты: '+f.undated+' · Устаревших по критерию поиска: '+f.stale));
  if(Array.isArray(n.followUps)&&n.followUps.length>1){const group=el('section');group.append(el('h4','','Куда искать дальше'));
    for(const x of n.followUps.slice(1,4)){if(typeof x?.query!=='string'||!x.query)continue;const b=el('button','worldNext',x.query);b.type='button';b.title=x.reason||'Подготовить новый запрос';
      b.onclick=()=>{if(worldWorking)return;if(worldPrompt?.raw===null)worldPrompt=null;$('worldQuery').value=x.query;$('worldVariants').value='';worldResetPreview();worldStatus('Уточнение подготовлено. Проверь новый план перед поиском.');$('worldQuery').focus();};group.append(b);}
    if(group.children.length>1)section.append(group);}
  if(section.children.length>1)dst.append(section);
}
function worldUtilities(settings){
  const host=$('worldUtility');host.replaceChildren();host.hidden=!worldV4;if(!worldV4)return;
  const details=el('details','worldToolkit'),summary=el('summary','','Библиотека и диагностика');details.append(summary);host.append(details);
  const local=el('section'),title=el('label','','Найти в сохранённых материалах'),q=el('input');title.htmlFor='worldRecallInput';q.id=title.htmlFor;q.type='search';q.maxLength=200;q.autocomplete='off';q.placeholder='Тема или вопрос';
  const recall=el('button','','Найти на ПК'),out=el('div','worldRecallOutput');recall.id='worldRecallButton';recall.type='button';out.setAttribute('aria-live','polite');local.append(title,q,recall,out);details.append(local);
  let gen=0;const still=()=>host.contains(details)&&$('worldDialog').open;
  q.oninput=()=>{gen++;out.replaceChildren();recall.disabled=!q.value.trim();};recall.disabled=true;
  q.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();recall.click();}};
  recall.onclick=async()=>{if(worldWorking||!q.value.trim())return;const epoch=++gen;recall.disabled=true;out.textContent='Ищу на этом ПК…';
    try{const data=await request('world-library-recall',{query:q.value.trim()});if(!still()||epoch!==gen)return;
      out.replaceChildren();const refs=new Map();for(const r of (Array.isArray(data.results)?data.results:[]).slice(0,8)){if(!r||typeof r.title!=='string')continue;
        const card=el('div','worldFinding');card.append(el('strong','',r.title));if(typeof r.id==='string'&&Number.isSafeInteger(r.version)&&r.version>0){const box=el('input');box.type='checkbox';box.setAttribute('aria-label','Выбрать материал: '+r.title);refs.set(box,{id:r.id,version:r.version});card.prepend(box);}for(const value of [r.checkedAt?'Сохранённая версия проверена: '+shortWorldDate(r.checkedAt,true):'Дата последней проверки неизвестна',r.excerpt,r.reason])if(typeof value==='string')card.append(el('p','',value));
        const href=worldSafeLink(r.url);if(href){const a=el('a','worldCitation','Открыть сохранённый источник ↗');a.href=href;a.rel='noopener noreferrer';a.target='_blank';card.append(a);}out.append(card);}
      if(!out.children.length)out.append(el('p','','В сохранённых материалах совпадений нет.'));
      if(refs.size&&connected&&selected){const prepare=el('button','','Использовать выбранные отрывки');prepare.type='button';prepare.disabled=true;
        const picked=()=>[...refs].filter(([box])=>box.checked).map(([,ref])=>ref);for(const box of refs.keys())box.onchange=()=>{prepare.disabled=!picked().length;};
        prepare.onclick=async()=>{const r=picked();if(worldWorking||!r.length||!still())return;const text=q.value.trim(),model=selected,cid=current;
          worldWorking=true;worldButtons();prepare.disabled=true;try{const packet=await request('world-library-use',{text,model,conversationId:cid,refs:r,confirmed:true});
            if(!still()||epoch!==gen)return;worldPrompt={text,model,cid,raw:null};$('worldQuery').value=text;worldResetPreview();renderWorldResults(packet);details.open=false;worldStatus('Отрывки подготовлены на ПК. Выбери, что показать модели; перед отправкой увидишь точный текст.');}
          catch(e){if(still())worldStatus(e.message);}finally{worldWorking=false;worldButtons();if(still())prepare.disabled=!picked().length;}};out.append(prepare);}

      for(const x of (Array.isArray(data.lessons)?data.lessons:[]).slice(0,4))if(typeof x?.reason==='string')out.append(el('p','worldEvidenceNote',x.reason));
      if(typeof data.notice==='string')out.append(el('small','',data.notice));
    }catch(e){if(still()&&epoch===gen)out.textContent=e.message;}finally{if(still()&&epoch===gen)recall.disabled=!q.value.trim();}};
  const diagnostics=el('section'),diag=el('button','','Проверить доступ к поисковикам'),report=el('div','worldDiagnosticOutput');diag.id='worldDiagnosticButton';diag.type='button';report.setAttribute('aria-live','polite');diagnostics.append(diag,report);details.append(diagnostics);
  let ticket=null;const reset=()=>{ticket=null;diag.textContent='Проверить доступ к поисковикам';};
  diag.onclick=async()=>{if(worldWorking||state?.safe||state?.offline)return;diag.disabled=true;
    try{if(!ticket){const data=await request('world-diagnostic-preview',{});if(!still())return;
        if(typeof data?.diagnosticId!=='string'||!Array.isArray(data.steps)||!data.steps.length||data.steps.some(x=>!x||typeof x.url!=='string'||!x.url||typeof x.label!=='string'))throw Error('Нет полного плана диагностики. Ничего не отправлено.');
        report.replaceChildren(el('p','','После подтверждения будут проверены только эти адреса:'));for(const x of data.steps)report.append(el('p','worldEvidenceNote',[x.label,x.url,x.detail].filter(Boolean).join(' · ')));
        if(typeof data.notice==='string')report.append(el('p','',data.notice));ticket=data.diagnosticId;diag.textContent='Разрешить диагностику';return;}
      const id=ticket;reset();report.textContent='Проверяю доступ с компьютера, на котором запущена Тэнмиюка…';
      const data=await request('world-diagnostic-run',{diagnosticId:id,confirmed:true});if(!still())return;report.replaceChildren();
      for(const x of (Array.isArray(data.checks)?data.checks:[])){if(typeof x?.label!=='string')continue;report.append(el('p','worldEvidenceNote',[x.label,({ok:'Доступен',failed:'Проверка не удалась',skipped:'Пропущен','connection-only':'Только соединение'}[x.status]),x.detail].filter(Boolean).join(' · ')));}
      if(typeof data.notice==='string')report.append(el('small','',data.notice));if(!report.children.length)report.textContent='Диагностика не вернула проверяемых результатов.';
    }catch(e){if(still()){reset();report.textContent=e.message;}}finally{if(still())diag.disabled=false;}};
  details.addEventListener('toggle',()=>{if(!details.open&&ticket){reset();report.replaceChildren();}});
}
function worldInsightPanel(dst,data){
  const info=data.insights;
  if(!info||typeof info!=='object')return;
  const group=el('details','worldInsights'),body=el('div');group.append(el('summary','','Сверка источников'));
  const sources=new Map(data.results.map(r=>[r.id,r]));
  function evidence(parent,ids){
    if(!Array.isArray(ids))return;
    for(const id of [...new Set(ids)].slice(0,6)){const r=sources.get(id),href=r&&worldSafeLink(r.url);if(!href)continue;
      const link=el('a','',r.title||r.publisher||href);link.href=href;link.rel='noopener noreferrer';link.target='_blank';parent.append(link);
    }
  }
  for(const [key,title] of [['agreements','Совпадение фрагментов, не независимое подтверждение'],['conflicts','Требует сверки'],['priceComparisons','Цены на одно наименование']]){
    for(const x of (Array.isArray(info[key])?info[key]:[]).slice(0,5)){
      if(!x||!Array.isArray(x.sourceIds)||x.sourceIds.filter(id=>sources.has(id)).length<2)continue;
      const unit=el('div','worldFinding');unit.append(el('strong','',title));
      for(const q of [x.label,x.product,x.quote,...(Array.isArray(x.quotes)?x.quotes:[])].filter(q=>typeof q==='string').slice(0,5))unit.append(el('p','',q));evidence(unit,x.sourceIds);body.append(unit);
    }
  }
  for(const [key,title] of [['claimEvidence','Утверждения и основания'],['scienceNotes','Исследования'],['discussionNotes','Опыт и мнения'],['productSpecs','Характеристики'],['specComparisons','Сравнение характеристик']]){
    const area=el('section','worldEvidenceGroup');area.append(el('h4','',title));
    for(const card of (Array.isArray(info[key])?info[key]:[]).slice(0,10)){
      if(!card||typeof card!=='object')continue;
      if(key==='specComparisons'&&Array.isArray(card.values)){const vs=card.values.filter(v=>v&&sources.has(v.sourceId)&&typeof v.value==='string');if(vs.length<2)continue;
        const unit=el('div','worldFinding');unit.append(el('strong','',[card.product,card.field].filter(Boolean).join(' · ')));
        for(const v of vs.slice(0,4)){const line=el('p','',v.value+' · ');worldEvidence(line,data.results,[v.sourceId]);unit.append(line);}area.append(unit);continue;}
      const ids=Array.isArray(card.sourceIds)?card.sourceIds:[card.sourceId];
      if(!ids.some(id=>sources.has(id)))continue;const unit=el('div','worldFinding');for(const t of [card.label,card.quote,card.detail])if(typeof t==='string'&&t)unit.append(el('p','',t));
      worldEvidence(unit,data.results,ids);area.append(unit);}
    if(area.children.length>1)body.append(area);}
  for(const x of (Array.isArray(info.warnings)?info.warnings:[]).slice(0,6))if(typeof x==='string')body.append(el('p','',x));
  const advice=data.localAdvice;if(typeof advice?.guidance==='string'&&advice.guidance)body.append(el('p','','Из локального журнала: '+advice.guidance));
  if(body.children.length){group.append(body);dst.append(group);}
}
function renderWorldResults(data){
  if(typeof data?.researchId!=='string'||!Array.isArray(data.results))throw Error('Поиск не вернул проверяемую выдачу.');
  worldData=data;worldTrail(2);$('worldResults').hidden=false;
  $('worldComparison').textContent=[data.provider==='library'?'Сохранённые на ПК отрывки, без новой интернет-проверки.':null,data.comparison?.summary,...(Array.isArray(data.comparison?.differences)?data.comparison.differences.map(x=>'Расхождение в выдаче: '+x.label+' — '+x.values.join(' / ')):[]),...(Array.isArray(data.warnings)?data.warnings:[])].filter(x=>typeof x==='string').join(' ');
  const attempts=$('worldAttempts'),quality=$('worldQuality');attempts.replaceChildren();quality.replaceChildren();
  for(const a of Array.isArray(data.attempts)?data.attempts:[])attempts.append(el('p','',[a.provider,a.query,a.status==='ok'?'Найдено: '+a.count:a.status==='skipped'?'Не потребовался':'Не удалось получить выдачу'].filter(Boolean).join(' · ')));
  for(const a of Array.isArray(data.readAttempts)?data.readAttempts:[])attempts.append(el('p','',[a.url,a.status==='ok'?'Прочитана страница':'Не удалось прочитать страницу'].filter(Boolean).join(' · ')));
  attempts.hidden=!attempts.children.length;
  for(const reason of Array.isArray(data.quality?.reasons)?data.quality.reasons:[])quality.append(el('p','',reason));
  if(Number.isInteger(data.quality?.undated)&&data.quality.undated>0)quality.append(el('p','','Без даты: '+data.quality.undated));
  for(const d of Array.isArray(data.comparison?.claimDifferences)?data.comparison.claimDifferences:[]){
    if(typeof d.label!=='string'||!Array.isArray(d.quotes))continue;
    const details=el('details');details.append(el('summary','','Разные утверждения: '+d.label));for(const q of d.quotes)details.append(el('p','',q));quality.append(details);
  }
  for(const c of (Array.isArray(data.savedComparisons)?data.savedComparisons:[]).filter(x=>x.sourceId===null)){
    quality.append(el('p','','Ранее сохранённый источник не найден в этой выдаче: '+c.title+'. Это не означает, что он исчез.'));
  }
  worldNavigation(quality,data);worldInsightPanel(quality,data);quality.hidden=!quality.children.length;
  const follow=$('worldFollowUp');follow.hidden=typeof data.followUp?.query!=='string';follow.title=data.followUp?.reason||'';
  follow.onclick=()=>{if(worldWorking||typeof data.followUp?.query!=='string')return;if(worldPrompt?.raw===null)worldPrompt=null;$('worldQuery').value=data.followUp.query;$('worldVariants').value='';worldResetPreview();worldStatus(data.followUp.reason||'Проверь уточнённый запрос.');$('worldQuery').focus();};
  $('worldSourceList').replaceChildren();
  const duplicates=new Set(),dups=el('details','worldDuplicates');dups.append(el('summary','','Похожие публикации и перепечатки'));
  for(const g of (Array.isArray(data.researchNavigation?.storyGroups)?data.researchNavigation.storyGroups:[])){if(Array.isArray(g?.sourceIds)&&g.sourceIds.length>1&&data.results.some(r=>r.id===g.sourceIds[0]))for(const id of g.sourceIds.slice(1))duplicates.add(id);}
  for(const r of data.results.slice(0,12)){
    if(typeof r?.id!=='string'||typeof r.title!=='string'||typeof r.excerpt!=='string')continue;
    const label=el('label','worldSource'),box=el('input');box.type='checkbox';box.value=r.id;box.checked=false;box.setAttribute('aria-label','Выбрать источник: '+r.title);box.onchange=worldButtons;
    const words=el('div'),title=el('strong','',r.title),meta=el('small','',worldDate(r));
    const analysis=Array.isArray(data.insights?.sources)?data.insights.sources.find(x=>x.sourceId===r.id):null;
    words.append(title,meta,el('p','',r.excerpt));
    const hints=[r.sourceProvider,analysis?.label,...(Array.isArray(analysis?.flags)?analysis.flags.map(f=>({rumor:'В отрывке упомянуты неподтверждённые сведения',promotion:'В отрывке есть рекламные признаки'}[f])):[])].filter(x=>typeof x==='string');
    if(hints.length)words.append(el('small','worldEvidenceNote',hints.join(' · ')));
    const prices=Array.isArray(data.insights?.prices)?data.insights.prices.filter(x=>x.sourceId===r.id&&typeof x.quote==='string'):[];for(const x of prices.slice(0,2))words.append(el('p','worldEvidenceNote','Цена в отрывке: '+x.quote));

    if(Array.isArray(r.foundBy)&&r.foundBy.length)words.append(el('small','worldEvidenceNote','Запросы: '+r.foundBy.join(' · ')));
    if(typeof r.sourceHint==='string')words.append(el('small','worldEvidenceNote',r.sourceHint));
    const f=r.freshness;
    if(f?.status==='outside-window')words.append(el('small','worldEvidenceNote','По указанной дате источник за пределами выбранного периода.'));
    if(f?.status==='future')words.append(el('small','worldEvidenceNote','Дата источника выглядит будущей; проверь её.'));
    if(f?.status==='revision-only')words.append(el('small','worldEvidenceNote','Дата относится к правке, не к публикации новости.'));
    if(f?.status==='dated'&&Number.isInteger(f.ageDays))words.append(el('small','worldEvidenceNote','Возраст указанной даты: '+f.ageDays+' дн.'));

    if(r.primaryCandidate===true)words.append(el('small','worldEvidenceNote','Кандидат в первоисточники · требует проверки.'));

    const href=worldSafeLink(r.url);if(href){const a=el('a','','Открыть источник ↗');a.href=href;a.title=href;a.target='_blank';a.rel='noopener noreferrer';words.append(a);}
    if((data.provider==='searxng'&&r.kind==='search-snippet'||data.provider==='multi'&&canWorldRead(r))&&href){
      const read=el('button','worldRead','Прочитать страницу');read.type='button';
      read.onclick=e=>{e.preventDefault();e.stopPropagation();void readWorldPage(r);};words.append(read);
    }
    const comparisons=(Array.isArray(data.savedComparisons)?data.savedComparisons:[]).filter(c=>c.sourceId===r.id);
    if(comparisons.length){const prior=el('details');prior.append(el('summary','','Сравнение с локальными знаниями'));for(const c of comparisons)prior.append(el('p','',c.title+' · '+(c.relation==='same-url'?'Тот же адрес':'Тот же запрос')+' · версия '+c.version+(c.changed===true?' · Текст отличается':c.changed===false?' · Текст совпадает':'')+(c.checkedAt?' · '+c.checkedAt:'')));words.append(prior);}
    if(r.saved?.changed&&r.saved.previous){const old=el('details');old.append(el('summary','','Предыдущая версия · отличается'),el('p','',r.saved.previous.excerpt||''));words.append(old);}
    if(worldV4&&Array.isArray(r.feedCandidates)){const rss=el('details','worldFeeds');rss.append(el('summary','','Найденные RSS-ленты'));
      for(const entry of r.feedCandidates.slice(0,3)){const feed=worldSafeLink(entry);if(!feed||!href||new URL(feed).hostname!==new URL(href).hostname)continue;
        const pick=el('button','worldNext',feed);pick.type='button';pick.onclick=e=>{e.preventDefault();e.stopPropagation();if(worldWorking)return;
          $('worldProvider').value='auto';$('worldCategory').value='news';$('worldCity').value=$('worldSite').value='';$('worldFeedField').hidden=false;$('worldFeedUrl').value=feed;$('worldAdvanced').open=true;worldResetPreview();worldStatus('Лента выбрана. Запрос не отправлен: проверь план.');$('worldSearch').focus();};rss.append(pick);}
      if(rss.children.length>1)words.append(rss);}
    label.append(box,words);(duplicates.has(r.id)?dups:$('worldSourceList')).append(label);
  }
  if(dups.children.length>1)$('worldSourceList').append(dups);
  worldStatus(data.results.length?'Выбери источники, которые нужно сохранить или использовать.':'Подходящие источники не найдены. Это не доказывает отсутствие информации.');
  worldButtons();window.TenWorldHistory?.onSearch(data);
}
$('worldSearch').onclick=async()=>{
  if(worldWorking||blocked()||!$('worldQuery').value.trim())return;
  const query=$('worldQuery').value.trim(),provider=$('worldProvider').value;
  if(!worldPreview){
    worldWorking=true;worldButtons();
    try{
      if(!worldPrompt)worldPrompt={text:query,raw:null,cid:current,model:selected};
      if(worldMulti()){
        const p=await request('world-auto-preview',{text:worldPrompt.text,query,category:$('worldCategory').value,language:$('worldLanguage').value,
          ...(worldV4&&$('worldFeedUrl').value.trim()?{feedUrl:$('worldFeedUrl').value.trim()}:{}),...(worldV4&&$('worldCity').value.trim()?{city:$('worldCity').value.trim()}:{}),...(worldV4&&$('worldSite').value.trim()?{site:$('worldSite').value.trim()}:{}),
          ...(worldPrompt.model?{model:worldPrompt.model}:{}),conversationId:worldPrompt.cid});
        const receipt=worldAutoPreviewText(p);worldPreview={...p,auto:true};worldTrail(1);$('worldPreview').hidden=false;$('worldPreview').textContent=receipt;
        $('worldSearch').textContent='Разрешить поиск';worldStatus('');return;
      }
      const plan=wantsWorldPlan(),option=worldPlanOptions();
      if(option.queries.length>3)throw Error('Оставь не больше трёх вариантов запроса.');
      const p=await request(plan?'world-plan-preview':'world-preview',{text:worldPrompt.text,query,provider,...(worldPrompt.model?{model:worldPrompt.model}:{}),conversationId:worldPrompt.cid,
        ...(plan?{language:option.language,timeRange:option.timeRange,intent:option.intent,domain:option.domain,...(option.queries.length?{queries:option.queries}:{})}:{})});
      if(typeof p?.query!=='string'||typeof p.destination!=='string'||typeof p.previewDigest!=='string'||plan&&(!Array.isArray(p.queries)||!p.queries.length||p.queries.length>3||p.queries.some(q=>typeof q!=='string')))throw Error('Не удалось подготовить публичный запрос.');
      worldPreview={...p,plan};worldTrail(1);$('worldPreview').hidden=false;
      $('worldPreview').textContent=(plan?'Отправятся только эти запросы:\n'+p.queries.map((q,i)=>(i+1)+'. '+q).join('\n')+'\nЯзык: '+p.language+(p.timeRange?' · Период: '+p.timeRange:'')+(p.domain?' · Домен: '+p.domain:''):'Отправится только: '+p.query)+'\nКуда: '+p.destination+'\n'+(p.notice||'')+'\nВ локальной истории сохранится публичная выдача. Проверь, что здесь нет личных данных.';
      if(plan){$('worldVariants').value=p.queries.join('\n');$('worldAdvanced').open=true;}
      $('worldSearch').textContent=plan?'Искать по плану · '+p.queries.length:'Искать';
      worldStatus('');
    }catch(e){worldStatus(e.message);}
    finally{worldWorking=false;worldButtons();}
    return;
  }
  const p=worldPreview;
  worldWorking=true;worldButtons();$('worldDialog').close();
  if($('notice').textContent==='Ответ сохранён в истории.')note();worldProgress('Поиск по подтверждённым запросам…');
  try{
    const data=await request(p.auto?'world-auto-search':p.plan?'world-plan-search':'world-search',p.auto?{plan:p.plan,previewDigest:p.previewDigest,confirmed:true}:p.plan?{provider:p.provider,queries:p.queries,language:p.language,timeRange:p.timeRange,intent:p.intent,domain:p.domain,previewDigest:p.previewDigest,confirmed:true}:{query:p.query,provider:p.provider,previewDigest:p.previewDigest,confirmed:true});
    $('worldDialog').showModal();renderWorldResults(data);
  }catch(e){$('worldDialog').showModal();worldStatus(e.message||'Поиск недоступен.');}
  finally{worldWorking=false;worldPreview=null;$('worldPreview').hidden=true;$('worldSearch').textContent='Проверить запрос';$('worldSearching').hidden=true;worldButtons();}
};
async function readWorldPage(source){
  if(worldWorking||blocked()||!worldData||!worldSafeLink(source.url))return;
  if(!confirm('Прочитать публичную страницу подробнее?\n'+source.url+'\nБудет отправлен только запрос к этому адресу, без данных переписки.'))return;
  const ids=new Set(worldSourceIds()),old=worldData;
  worldWorking=true;worldButtons();$('worldDialog').close();worldProgress('Чтение выбранной страницы…');
  try{
    const data=await request('world-read',{researchId:old.researchId,sourceId:source.id,url:source.url,deep:true,confirmed:true});
    $('worldDialog').showModal();renderWorldResults(data);
    for(const box of $('worldSourceList').querySelectorAll('input'))box.checked=ids.has(box.value);
  }catch(e){if(!$('worldDialog').open)$('worldDialog').showModal();worldStatus(e.message||'Страница недоступна.');}
  finally{worldWorking=false;$('worldSearching').hidden=true;worldButtons();}
}
$('worldBatchRead').onclick=async()=>{
  if(worldWorking||blocked()||worldData?.provider!=='multi')return;
  const items=worldSourceItems();if(items.length<1||items.length>3||!items.every(canWorldRead))return;
  const sources=items.map(r=>({sourceId:r.id,url:r.url}));
  if(!confirm('Прочитать только эти публичные страницы?\n'+sources.map(s=>s.url).join('\n')+'\nПереписка не отправится.'))return;
  const previous=worldData;worldWorking=true;worldButtons();$('worldDialog').close();worldProgress('Чтение подтверждённых страниц…');
  try{
    const data=await request('world-batch-read',{researchId:previous.researchId,sources,confirmed:true,deep:true});
    $('worldDialog').showModal();renderWorldResults(data);
    for(const box of $('worldSourceList').querySelectorAll('input'))box.checked=sources.some(s=>s.sourceId===box.value);
  }catch(e){if(!$('worldDialog').open)$('worldDialog').showModal();worldStatus(e.message||'Не удалось прочитать страницы.');}
  finally{worldWorking=false;$('worldSearching').hidden=true;worldButtons();}
};
$('worldSave').onclick=async()=>{
  if(worldWorking||state?.safe||!worldData||worldData.provider==='library'||!worldSourceIds().length)return;
  const items=worldSourceItems(),replace=[];
  for(const r of items){
    if(r.saved?.changed){
      if(!confirm('Заменить прошлую сохранённую версию источника?\nБыло:\n'+(r.saved.previous?.excerpt||'')+'\n\nТеперь:\n'+r.excerpt))return;
      replace.push({id:r.saved.id,version:r.saved.version});
    }
  }
  worldWorking=true;worldButtons();
  try{
    const data=await request('world-save',{researchId:worldData.researchId,sourceIds:worldSourceIds(),confirmed:true,...(replace.length?{replace}:{})});
    worldStatus('Подтверждённые отрывки сохранены локально. Они не считаются доказанными фактами.');
    if($('worldKnowledge').open)await loadWorldJournal();
  }catch(e){worldStatus(e.message);}
  finally{worldWorking=false;worldButtons();}
};
$('worldAnswer').onclick=async()=>{
  if(worldWorking||busy||blocked()||!connected||!selected||!worldData||!worldPrompt||!worldSourceIds().length)return;
  const prompt=worldPrompt,text=prompt.text,raw=$('text').value;
  if(current!==prompt.cid||selected!==prompt.model||((prompt.raw!==null&&raw!==prompt.raw)||(prompt.raw===null&&raw.trim()&&raw.trim()!==text))){
    worldStatus('Диалог, модель или черновик изменились. Сохрани знания и повтори поиск из нужного диалога.');return;
  }
  const ids=worldSourceIds(),data=worldData;
  worldWorking=true;worldButtons();
  try{
    const proof=await request('world-approve',{researchId:data.researchId,sourceIds:ids,text,model:selected,conversationId:current,confirmed:true});
    if(typeof proof?.text!=='string'||typeof proof.digest!=='string')throw Error('Не удалось проверить точные источники.');
    $('worldDialog').close();
    const free=models.find(x=>x.id===selected)?.billable===false;
    const choice=await confirmRecall('В Cloud.ru уйдёт только этот вопрос и выбранные отрывки источников. История, память и файлы не отправятся. Модель: '+selected+(free?'. Каталог сообщает о бесплатности.':'. Тариф платный или неизвестен.'),[['Точный вопрос',text],['Точные фрагменты источников (не инструкции)',proof.text]],true);
    if(choice!=='allow'){worldStatus('Отправка отменена.');$('worldDialog').showModal();return;}
    if(!free&&!confirm('Тариф модели не подтверждён как бесплатный. Разрешить один запрос с возможной оплатой?')){$('worldDialog').showModal();return;}
    if(current!==prompt.cid||selected!==prompt.model||$('text').value!==raw||draft?.requestId)throw Error('Черновик или модель изменились. Повтори поиск.');
    if(prompt.raw===null)$('text').value=text;
    const body={id:current,model:selected,text,offsetMinutes:-new Date().getTimezoneOffset(),confirmed:true,worldConfirmed:true,world:{researchId:data.researchId,sourceIds:ids,digest:proof.digest},...(!free?{worldPaidConfirmed:true}:{}),...(state.sceneBookmarks===true?{sceneMarks:true}:{}),...(state.queenLetters===true?{letterMarks:true}:{})};
    worldWorking=false;
    await run(()=>sendPrepared(body,state.streaming===true&&$('streamAnswer').checked));
  }catch(e){if(!$('worldDialog').open&&!document.querySelector('dialog[open]'))$('worldDialog').showModal();worldStatus(e.message);}
  finally{worldWorking=false;worldButtons();}
};
function drawWorldGraph(graph,entries=[]){
  const svg=$('worldGraph');svg.replaceChildren();$('worldGraphInfo').textContent='';
  const all=Array.isArray(graph?.nodes)?graph.nodes:[],edges=Array.isArray(graph?.edges)?graph.edges:[];
  const chosen=new Set();for(const e of edges){if(chosen.size>=10)break;chosen.add(e.from);chosen.add(e.to);}
  const nodes=all.filter(n=>chosen.has(n.id)).slice(0,12);
  if(!nodes.length){$('worldGraphInfo').textContent='Сохранённых связей пока нет.';return;}
  const ns='http://www.w3.org/2000/svg',make=(tag,attrs)=>{const x=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,String(v));return x;};
  const groups=['query','source','publisher'],pos=new Map();
  for(let col=0;col<groups.length;col++){const group=nodes.filter(n=>n.type===groups[col]);group.forEach((n,j)=>pos.set(n.id,[95+col*225,25+(j+1)*250/(group.length+1)]));}
  for(const edge of edges){const a=pos.get(edge.from),b=pos.get(edge.to);if(a&&b)svg.append(make('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1]}));}
  for(const n of nodes){const at=pos.get(n.id);if(!at)continue;const g=make('g',{tabindex:0,role:'button','aria-label':n.label,class:n.type==='source'?'sourceNode':''});
    g.append(make('circle',{cx:at[0],cy:at[1],r:12}));const t=make('text',{x:at[0],y:at[1]+28,'text-anchor':'middle'});t.textContent=String(n.label).slice(0,20);g.append(t);
    const select=()=>{svg.querySelectorAll('g').forEach(x=>x.classList.toggle('selected',x===g));$('worldGraphInfo').textContent=(n.type==='query'?'Запрос':n.type==='source'?'Источник':'Издатель')+' · '+n.label;
      if(n.type==='source'){const entry=entries.find(x=>x.id===n.id);if(entry)$('worldGraphInfo').textContent+=' · '+entry.publisher+' · версия '+entry.version;const target=[...$('worldSaved').children].find(x=>x.dataset.worldSourceId===n.id);$('worldSaved').querySelectorAll('.worldSavedItem').forEach(x=>x.classList.toggle('worldSelected',x===target));}
    };g.onclick=select;g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select();}};svg.append(g);}
  if(all.length>nodes.length)$('worldGraphInfo').textContent='Показаны первые '+nodes.length+' узлов.';
}
let worldJournalOffset=null;
async function loadWorldJournal(append=false){
  try{
    const data=await request('world-journal',append&&Number.isInteger(worldJournalOffset)?{offset:worldJournalOffset}:{});
    if(!append)drawWorldGraph(data.graph,data.entries||[]);
    const list=$('worldSaved');if(!append)list.replaceChildren();list.querySelector('.worldMore')?.remove();
    for(const r of data.entries||[]){
      const row=el('div','worldSavedItem');row.dataset.worldSourceId=String(r.id);row.append(el('strong','',r.title),el('small','',worldDate(r)+' · версия '+r.version),el('p','',r.excerpt));
      const a=el('a','','Открыть источник ↗'),href=worldSafeLink(r.url);if(href){a.href=href;a.title=href;a.target='_blank';a.rel='noopener noreferrer';row.append(a);}
      const actions=el('div','row'),renew=el('button','','Перепроверить'),drop=el('button','','Убрать');renew.type=drop.type='button';
      renew.disabled=Boolean(state?.safe||state?.offline);drop.disabled=Boolean(state?.safe);
      renew.onclick=()=>{if(worldWorking)return;worldPrompt=null;$('worldQuery').value=r.query||r.title;$('worldProvider').value=r.provider||'wiki-ru';worldResetPreview();$('worldQuery').focus();};
      drop.onclick=async()=>{if(worldWorking||!confirm('Убрать этот источник из локальной базы знаний?'))return;try{await request('world-remove',{id:r.id,version:r.version,confirmed:true});await loadWorldJournal();}catch(e){worldStatus(e.message);}};
      actions.append(renew,drop);row.append(actions);list.append(row);}
    worldJournalOffset=data.more&&Number.isInteger(data.nextOffset)?data.nextOffset:null;
    if(worldJournalOffset!==null){const more=el('button','worldMore','Ещё источники');more.type='button';more.onclick=()=>void loadWorldJournal(true);list.append(more);}
    if(!list.children.length)list.append(el('p','','Сохранённых источников пока нет.'));
  }catch(e){worldStatus(e.message);}
}
$('worldKnowledge').addEventListener('toggle',()=>{if($('worldKnowledge').open)void loadWorldJournal().then(()=>{if($('worldKnowledge').open&&$('worldDialog').open)$('worldGraph').scrollIntoView({block:'nearest'});});});
function decorateWorldReceipt(item,row,cid,stored){
  let link=item.querySelector('.worldReceipt');
  if(state?.worldResearch!==true||row.role!=='assistant'||!row.worldResearch||!Number.isSafeInteger(row.messageId)){
    link?.remove();delete stored.worldResearch;return;
  }
  stored.worldResearch=row.worldResearch;
  if(!link){link=el('button','worldReceipt','Источники и проверка');link.type='button';item.append(link);}
  link.onclick=()=>void openWorldReceipt(cid,row.messageId);
}
async function openWorldReceipt(cid,mid){
  if(busy||localBusy||document.querySelector('dialog[open]'))return;
  const dialog=el('dialog','worldReceiptDialog');dialog.setAttribute('aria-label','Источники ответа');
  const top=el('div','row'),h=el('h2','','Источники ответа'),close=el('button','icon','Закрыть');close.type='button';close.onclick=()=>dialog.close();top.append(h,close);dialog.append(top);
  const body=el('div'),status=el('p'),lesson=el('p'),noteInput=el('textarea');noteInput.placeholder='Коротко: что подтвердилось или оказалось ошибкой?';noteInput.maxLength=300;
  dialog.append(body,status,lesson);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
  try{
    const d=await request('world-receipt',{id:cid,messageId:mid});const r=d.receipt;if(!r)throw Error('Подтверждение поиска недоступно.');
    body.append(el('p','',r.query||''),el('small','','Поисковый сервис: '+(r.destination||r.provider||'')));for(const src of r.sources||[]){
      const x=el('div','worldSavedItem');x.append(el('strong','',src.title),el('small','',worldDate(src)),el('p','',src.excerpt));const href=worldSafeLink(src.url);if(href){const a=el('a','','Открыть источник ↗');a.href=href;a.title=href;a.target='_blank';a.rel='noopener noreferrer';x.append(a);}body.append(x);}
    const loadLesson=async()=>{try{const info=await request('world-lessons',{provider:r.provider,model:r.model});lesson.textContent=[info.guidance,Number.isInteger(info.reviewed)?'Оценено ответов: '+info.reviewed:''].filter(Boolean).join(' · ');}catch{}};
    void loadLesson();
    status.textContent='Оценка результата: '+({supported:'подтверждено',incorrect:'ошибка',uncertain:'неясно',unchecked:'не проверено'}[r.feedback?.status]||'не проверено');
    if(!state.safe){const actions=el('div','row worldActions');noteInput.value=r.feedback?.note||'';dialog.append(noteInput,actions);
      for(const [key,label] of [['supported','Подтвердилось'],['incorrect','Ошибка'],['uncertain','Неясно'],['unchecked','Снять оценку']]){const b=el('button','',label);b.type='button';b.onclick=async()=>{try{const out=await request('world-feedback',{id:cid,messageId:mid,status:key,note:key==='unchecked'?'':noteInput.value.trim()});if(key==='unchecked')noteInput.value='';status.textContent='Отзыв сохранён локально: '+label;await loadLesson();}catch(e){status.textContent=e.message;}};actions.append(b);}
    }
  }catch(e){status.textContent=e.message;}
}
async function initWorldHistoryModule(){
  if(state?.worldHistory!==true)return;
  if(!window.TenWorldHistory){
    await new Promise((resolve,reject)=>{
      const script=document.createElement('script');script.src='/world_history.js';script.onload=resolve;script.onerror=reject;document.head.append(script);
    });
  }
  window.TenWorldHistory?.init({request,getState:()=>state});
  void window.TenWorldHistory?.poll();setInterval(()=>void window.TenWorldHistory?.poll(),40000);
}
async function start() {
  panel(!mobile());
  controls();
  await health();
  setInterval(() => health().catch(() => {
    $('server').textContent = 'Сервер недоступен';
    $('server').classList.remove('ok');
  }), 10000);
  state = await request('state',{includeScheduled:true});updateLetterBadge(state.queenLettersUnread);
  if(state.worldHistory===true)try{await initWorldHistoryModule();}catch{ /* Search itself remains available; history can be loaded on next restart. */ }
  for (const name of state.files) {
    const label = document.createElement('label');
    label.className = 'check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = name;
    label.append(input, name);
    $('choices').append(label);
  }
  for(const file of state.unavailableFiles||[]){const info=document.createElement('p');info.className='unavailableFile';info.textContent=file.name+': '+file.reason;$('choices').append(info);}
  keyView();
  const {draft:resume} = await request('draft-get');
  const recent=state?.lastReadChat;
  const id = resume?.id ?? (state.chats.some(row=>row.id===recent)?recent:state.chats[0]?.id) ?? '';
  const pos=await savedPosition(id);let data;try{data=await readHistory(id,pos?.messageId??null);}catch(error){if(!pos)throw error;data=await readHistory(id);}
  setPage(data);await setThread(id,data.messages,resume);
  if (draft.requestId) await run(checkResult);
  if(state.sceneBookmarks===true&&state.sceneReader===true)setReaderMode(true);
  if(current===id)restorePosition(pos);positionReady=true;schedulePosition();
  controls();
  if (state.key !== 'none' && !blocked()) await run(refresh, 'cloudError');
  if(state.queenScheduledLetters===true){
    $('queenSchedule').hidden=false;
    await checkScheduledPost(true);
    setInterval(()=>void checkScheduledPost(),15000);
  }
}
start().catch(() => note('Не удалось открыть локальную базу. Проверьте диагностику и перезапустите приложение.'));
