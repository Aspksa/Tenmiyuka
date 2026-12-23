'use strict';
const $ = id => document.getElementById(id);
let token, state, models = [], selected = '', current = '', busy = false, connected = false;
let permission = '', loading = false;
const mobile = () => matchMedia('(max-width:780px)').matches;
const blocked = () => !state || state.safe || state.offline;
const files = () => Array.from($('choices').querySelectorAll('input:checked'), el => el.value);

function note(text = '', id = 'notice') {
  $(id).textContent = text;
  $(id).hidden = !text;
}
function panel(open) {
  $('side').classList.toggle('open', open);
  $('panel').setAttribute('aria-expanded', String(open));
  if (mobile()) document.querySelector('.chat').inert = open;
  if (!open && mobile()) $('panel').focus();
}
function setup() {
  panel(true);
  $('side').scrollTop = 0;
  if (!$('keys').hidden) $('key').focus();
  else $('refresh').focus();
}
function controls() {
  const hasKey = state && state.key !== 'none';
  const ready = connected && selected && !blocked();
  $('connect').disabled = busy || blocked() || !$('key').value.trim();
  $('key').disabled = busy || blocked();
  $('remember').disabled = busy || blocked() || !state.windows;
  $('models').disabled = busy || !ready;
  $('refresh').disabled = busy || blocked() || !hasKey;
  $('send').disabled = busy || !ready || !$('text').value.trim();
  $('text').disabled = !state || state.safe || busy;
  $('project').disabled = busy || blocked();
  $('attach').disabled = busy || blocked();
  $('new').disabled = $('historyButton').disabled = busy || !state;
  $('replace').disabled = busy || blocked();
  $('forget').disabled = busy || !state || state.safe;
  $('activeModel').textContent = ready ? selected.split('/').pop() : '';
  $('attached').textContent = files().length ? 'Файлов ' + files().length : 'Файлы проекта';
  $('setup').hidden = Boolean(ready || blocked());
  $('setup').textContent = hasKey ? 'Настроить Cloud.ru' : 'Подключить Cloud.ru';
  $('hint').textContent = !state ? 'Запуск приложения…' : state.safe ? 'Резервный режим. История доступна для чтения.' :
    state.offline ? 'Офлайн-режим. Для чата перезапустите без -Offline.' :
    ready ? 'Задайте вопрос или выберите файлы проекта.' : 'Подключите Cloud.ru, чтобы начать диалог.';
  const info = models.find(m => m.id === selected);
  $('billing').textContent = ready ? (info?.billable === false ? 'По данным каталога модель бесплатная.' :
    'Cloud.ru может списать средства за генерацию ответа.') : 'Модели загрузятся после подключения.';
  $('connection').classList.toggle('ok', Boolean(ready));
  $('connection').textContent = state?.safe ? 'Только чтение' : state?.offline ? 'Офлайн' :
    loading ? 'Загрузка моделей…' : ready ? 'Подключено · моделей ' + models.length :
    hasKey ? 'Ключ есть, каталог недоступен' : 'Нет подключения';
}
function keyView() {
  const saved = state.key !== 'none';
  $('keys').hidden = saved;
  $('saved').hidden = !saved;
  $('storeMode').textContent = state.key === 'windows' ? 'Ключ сохранён в Windows' : 'Ключ действует до остановки сервера';
  $('remember').checked = state.windows;
  $('connect').textContent = saved ? 'Заменить и подключить' : 'Подключить';
}
async function request(action, data = {}) {
  const response = await fetch('/api/' + action, {
    method:'POST', headers:{'Content-Type':'application/json','X-Tenmiyuka':token},
    body:JSON.stringify(data), cache:'no-store'
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Операция недоступна.');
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
function catalog(data) {
  models = data.models;
  selected = data.selected;
  state.key = data.key;
  connected = Boolean(selected);
  $('models').replaceChildren(...models.map(m => new Option(m.id, m.id)));
  if (!models.length) $('models').add(new Option('Нет доступных моделей',''));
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
    panel(false);
  }, 'cloudError');
};
$('replace').onclick = () => {
  $('keys').hidden = !$('keys').hidden;
  $('key').value = '';
  if (!$('keys').hidden) $('key').focus();
  controls();
};
$('forget').onclick = () => {
  if (!confirm('Удалить ключ Cloud.ru из приложения? История диалогов сохранится.')) return;
  run(async () => {
    await request('forget');
    permission = '';
    $('key').value = '';
    catalog({models:[], selected:'', key:'none'});
  },'cloudError');
};
$('refresh').onclick = () => run(refresh,'cloudError');
$('models').onchange = () => run(async () => {
  try {
    selected = (await request('select', {model:$('models').value})).selected;
    permission = '';
  } finally { $('models').value = selected; }
},'cloudError');

function message(role, text, model = '') {
  $('welcome').hidden = true;
  const item = document.createElement('article');
  item.className = role;
  if (role === 'assistant') {
    const label = document.createElement('small');
    label.textContent = 'Тэнмиюка · ' + model;
    item.append(label);
  }
  const content = document.createElement('p');
  content.textContent = text;
  item.append(content);
  $('messages').append(item);
  $('scroll').scrollTop = $('scroll').scrollHeight;
  return item;
}
function setThread(id, messages = []) {
  current = id;
  $('title').textContent = state.chats.find(row => row.id === id)?.title || 'Новый диалог';
  $('messages').replaceChildren();
  $('welcome').hidden = messages.length > 0;
  for (const row of messages) message(row.role, row.content, row.model);
  $('text').value = '';
  $('text').rows = 2;
  for (const box of $('choices').querySelectorAll('input')) box.checked = false;
  note();
  controls();
}
function historyList() {
  const list = $('threads');
  list.replaceChildren();
  if (!state.chats.length) list.textContent = 'Сохранённых диалогов пока нет.';
  for (const thread of state.chats) {
    const row = document.createElement('div');
    row.className = 'row';
    const choose = document.createElement('button');
    choose.textContent = thread.title;
    choose.onclick = () => {
      $('history').close();
      run(async () => setThread(thread.id, (await request('history', {id:thread.id})).messages));
    };
    row.append(choose);
    if (!state.safe) {
      const del = document.createElement('button');
      del.textContent = 'Удалить';
      del.onclick = () => {
        if (!confirm('Удалить этот диалог из базы?')) return;
        $('history').close();
        run(async () => {
          state.chats = (await request('delete', {id:thread.id})).chats;
          if (current === thread.id) setThread('');
        });
      };
      row.append(del);
    }
    list.append(row);
  }
}
$('historyButton').onclick = () => run(async () => {
  state.chats = (await request('state')).chats;
  historyList();
  $('history').showModal();
});
$('closeHistory').onclick = () => $('history').close();
$('new').onclick = () => { setThread(''); $('text').focus(); };
$('text').oninput = () => {
  $('text').rows = Math.min(7, Math.max(2, $('text').value.split('\n').length));
  controls();
};
$('text').onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !mobile()) {
    event.preventDefault();
    if (!$('send').disabled) $('sendForm').requestSubmit();
    else if (!connected && !blocked()) setup();
  }
};
$('sendForm').onsubmit = async event => {
  event.preventDefault();
  if ($('send').disabled || busy) return;
  const text = $('text').value.trim();
  const sources = files();
  const body = {id:current, model:selected, text, project:$('project').checked, files:sources, confirmed:true};
  if (permission !== selected || sources.length) {
    const prompt = 'Отправить сообщение и до 10 последних пар реплик в Cloud.ru?\nМодель ' + selected +
      '. Возможна оплата по тарифу.' + (body.project ? '\nВключена диагностика.' : '') +
      (sources.length ? '\nТакже отправятся файлы целиком\n' + sources.join('\n') : '') +
      '\nДля этой модели разрешение действует до перезагрузки страницы.';
    if (!confirm(prompt)) return;
    permission = selected;
  }
  await run(async () => {
    const own = message('user', text);
    const pending = message('pending', 'Тэнмиюка отвечает…');
    try {
      const result = await request('send', body);
      current = result.id;
      state.chats = result.chats;
      $('title').textContent = state.chats.find(c => c.id === current)?.title || 'Диалог';
      $('text').value = '';
      $('text').rows = 2;
      for (const box of $('choices').querySelectorAll('input')) box.checked = false;
      pending.remove();
      message('assistant', result.answer, selected);
    } catch (error) {
      own.remove();
      pending.remove();
      $('welcome').hidden = $('messages').childElementCount > 0;
      throw error;
    }
  });
  $('text').focus();
};
$('panel').onclick = () => panel(true);
$('closeSide').onclick = () => panel(false);
$('setup').onclick = setup;
$('attach').onclick = () => {
  panel(true);
  $('files').open = true;
  $('files').scrollIntoView({block:'start'});
};
$('choices').onchange = controls;
document.addEventListener('keydown', e => { if (e.key === 'Escape') panel(false); });
matchMedia('(max-width:780px)').addEventListener('change', () => panel(false));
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
async function start() {
  controls();
  await health();
  setInterval(() => health().catch(() => {
    $('server').textContent = 'Сервер недоступен';
    $('server').classList.remove('ok');
  }), 10000);
  state = await request('state');
  for (const name of state.files) {
    const label = document.createElement('label');
    label.className = 'check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = name;
    label.append(input, name);
    $('choices').append(label);
  }
  keyView();
  if (state.chats.length) {
    const id = state.chats[0].id;
    setThread(id, (await request('history', {id})).messages);
  }
  controls();
  if (state.key !== 'none' && !blocked()) await run(refresh, 'cloudError');
}
start().catch(() => note('Не удалось открыть локальную базу. Проверьте диагностику и перезапустите приложение.'));
