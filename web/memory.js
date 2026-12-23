'use strict';
// Local UI. No automatic extraction, cloud calls, or cross-thread attachment selection.
(() => {
  const panel = document.getElementById('memoryPanel');
  if (!panel) return;
  const picked = new Map();
  let generation = 0, editing = null, timer = null, writing = false;
  const elem = (name, value = '') => {
    const node = document.createElement(name);
    if (value) node.textContent = value;
    return node;
  };
  const button = (label, action) => {
    const node = elem('button', label);
    node.type = 'button'; node.addEventListener('click', action);
    return node;
  };
  const title = kind => kind === 'fact' ? 'Факт' : 'Урок';
  const notice = elem('p');
  notice.setAttribute('role','status');
  const filter = elem('input'); filter.type = 'search'; filter.maxLength = 400;
  filter.placeholder = 'Найти в памяти…'; filter.setAttribute('aria-label','Найти в памяти');
  const selectedLine = elem('p');
  const form = elem('details'), formCaption = elem('summary', 'Добавить запись');
  const kind = elem('select');
  kind.setAttribute('aria-label', 'Тип записи');
  kind.append(new Option('Факт', 'fact'), new Option('Урок', 'lesson'));
  const value = elem('textarea'); value.maxLength = 1200; value.rows = 3;
  value.placeholder = 'Что важно помнить в других диалогах?';
  value.setAttribute('aria-label','Текст записи');
  const sourceLine = elem('p'), actions = elem('div'); actions.className = 'memoryActions';
  const save = button('Сохранить на ПК', () => void storeNote());
  const cancel = button('Отмена', () => resetForm());
  actions.append(save, cancel);
  form.append(formCaption, kind, value, sourceLine, actions);
  const items = elem('div');
  panel.append(elem('p','Записи доступны во всех диалогах на этом компьютере. В облако уходят только отмеченные записи после подтверждения.'), filter, selectedLine, items, form, notice);
  const srcLabel = () => current ? (state?.chats || []).find(c => c.id === current)?.title || 'текущий диалог' : '';
  function updateSource() {
    const name = editing ? editing.sourceTitle : srcLabel();
    sourceLine.textContent = name ? 'Источник: ' + name : 'Без привязки к диалогу';
  }
  function count() { selectedLine.textContent = picked.size ? 'Для следующего ответа: ' + picked.size + ' из 3.' : ''; }
  function resetForm() {
    editing = null; value.value = ''; kind.value = 'fact';
    formCaption.textContent = 'Добавить запись'; form.open = false; updateSource();
  }
  async function storeNote() {
    if (writing || busy || state?.safe) return;
    if (!value.value.trim()) { value.focus(); return; }
    writing = true; save.disabled = true;
    const sourceId = editing ? editing.sourceId : current || null;
    const old = editing, input = value.value;
    try {
      const body = {kind:kind.value,text:input,sourceId};
      if (old) Object.assign(body, {memoryId:old.memoryId,version:old.version});
      const result = await request('memory-save', body);
      picked.delete(result.entry.memoryId); count();
      if (old === editing && input === value.value) resetForm();
      notice.textContent = 'Сохранено на этом компьютере.'; await refresh();
    } catch (e) { notice.textContent = e.message; }
    finally { writing = false; save.disabled = false; }
  }
  async function remove(entry) {
    if (writing || busy || state?.safe || !confirm('Удалить эту запись из активной памяти? Ранее сохранённые диалоги и резервные копии не изменятся.')) return;
    writing = true;
    try {
      await request('memory-revoke',{memoryId:entry.memoryId,version:entry.version});
      picked.delete(entry.memoryId); count();
      if (editing?.memoryId === entry.memoryId) resetForm();
      notice.textContent = 'Запись удалена из памяти.'; await refresh();
    } catch(e) { notice.textContent = e.message; }
    finally { writing = false; }
  }
  function record(entry) {
    const row = elem('section'); row.className = 'memoryRecord';
    const label = elem('label'), check = elem('input'); check.type = 'checkbox';
    check.checked = picked.get(entry.memoryId)?.version === entry.version;
    if (!check.checked) picked.delete(entry.memoryId);
    check.disabled = !state || state.safe || state.offline;
    check.setAttribute('aria-label','Приложить к запросу: ' + entry.text);
    check.onchange = () => {
      if (check.checked) {
        if (picked.size >= 3) { check.checked=false; notice.textContent='Не больше трёх записей за раз.'; return; }
        picked.set(entry.memoryId, entry);
      } else picked.delete(entry.memoryId);
      count();
    };
    label.append(check, elem('span', title(entry.kind) + ': ' + entry.text));
    row.append(label, elem('p', entry.sourceTitle ? 'Диалог: ' + entry.sourceTitle : 'Личная запись'));
    if (!state?.safe) {
      const ops = elem('div'); ops.className = 'memoryActions';
      ops.append(button('Изменить', () => {
        if (busy || writing) return;
        editing = entry; kind.value = entry.kind; value.value = entry.text;
        formCaption.textContent = 'Изменить запись'; updateSource(); form.open = true; value.focus();
      }), button('Удалить', () => void remove(entry)));
      row.append(ops);
    }
    return row;
  }
  async function refresh() {
    const ticket = ++generation;
    if (!panel.open || !state) return;
    form.hidden = Boolean(state.safe); updateSource();
    try {
      const data = await request('memory-search', {query:filter.value});
      if (ticket !== generation || !panel.open) return;
      items.replaceChildren(...data.entries.map(record)); count();
      if (!data.entries.length) items.append(elem('p',filter.value.trim() ? 'Совпадений нет.' : 'Записей пока нет.'));
      if (data.more) items.append(elem('p','Показаны первые 25. Уточните поиск.'));
    } catch(e) { if (ticket === generation) notice.textContent = e.message; }
  }
  panel.addEventListener('toggle', refresh);
  filter.oninput = () => {
    generation++; clearTimeout(timer);
    // When the search changes, hidden results should never remain selected.
    picked.clear(); count(); items.replaceChildren();
    timer = setTimeout(refresh, 150);
  };
  window.TenMemory = {
    payload: () => picked.size ? {memory:[...picked.values()].map(({memoryId,version})=>({memoryId,version})),memoryConfirmed:true} : {},
    preview: () => picked.size ? 'Выбранная локальная память (данные пользователя):\n' +
      [...picked.values()].map(e => title(e.kind)+': '+e.text).join('\n\n') : '',
    reset: () => {
      picked.clear(); count(); resetForm(); filter.value = ''; notice.textContent = '';
      items.querySelectorAll('input:checked').forEach(el => {el.checked=false;}); void refresh();
    }, refresh
  };
})();
