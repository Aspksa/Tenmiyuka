'use strict';
// Local review UI. Suggestions never become attachments without an explicit user choice.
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
  // Candidates and confirmed memory deliberately use separate lists. Only the
  // checkboxes produced by record() can contribute to the Cloud.ru payload.
  const proposals = elem('details'), proposalCaption = elem('summary', 'Из разговора');
  proposals.id = 'experienceReview';
  const proposalItems = elem('div'), proposalNotice = elem('p');
  proposalNotice.setAttribute('role','status');
  proposals.append(proposalCaption, elem('p','Это предложения, не память. Сохраняйте только то, что пригодится в следующих разговорах.'), proposalItems, proposalNotice);
  const undo = button('Отменить скрытие', () => { if (lastDismissed) void decide('restore',lastDismissed); });
  undo.hidden = true; proposals.append(undo);
  let proposalGeneration = 0, proposalWriting = false, lastDismissed = null;
  const kinds = {preference:'Предпочтение',event:'Событие',promise:'Обещание',feedback:'Отзыв'};
  function sourceQuote(text,caption) {
    const quote = elem('blockquote',text);
    quote.setAttribute('aria-label',caption);
    return quote;
  }
  function suggestion(e) {
    const row = elem('article'); row.className = 'experienceCard';
    const specifics={topic:'Открытая тема',joke:'Своя шутка',expression:'Наше выражение',moment:'Важный момент',scene:'Событие художественной сцены','scene-decision':'Решение королевы','scene-outcome':'Последствие решения',character:'Художественный вкус Тэнмиюки',knowledge:'Знание из разговора','style-error':'Замеченная ошибка общения','tone-reaction':'Реакция на тон','topic-reaction':'Реакция на тему','emotion-context':'Эмоция в прошлом разговоре','topic-interest':'Интерес к теме','observed-habit':'Новая привычка из опыта',success:'Что помогло',failure:'Что не помогло'};
    const facets={trait:'Черта характера',value:'Принцип',habit:'Привычка',preference:'Вкус',interest:'Интерес'};
    const name=e.detail==='character' && facets[e.characterFacet]?(e.replacement?'Изменение · ':'')+facets[e.characterFacet]:e.replacement?(e.detail==='character'?'Изменился вкус героини':'Изменилось предпочтение'):specifics[e.detail] || kinds[e.kind] || 'Предложение';
    const source = state?.chats?.find(c => c.id === e.sourceId)?.title || 'Сохранённый диалог';
    const sourceLine=elem('small','Диалог: '+source);
    sourceLine.title='Сообщение '+e.messageId;
    row.append(elem('strong',name+(e.importance==='important'?' · важное':'')),sourceLine);
    if(e.replacement) {
      const old=e.replacement;
      row.append(elem('small','Сейчас в памяти · версия '+old.version), sourceQuote(old.text,'Прежняя запись'),
        elem('small','Предложенная замена'), sourceQuote(e.text,'Новая запись'));
      if(old.valid!==true) row.append(elem('p','Прежняя запись уже изменилась или удалена. Эта замена недоступна.'));
      else if(old.sourceId && old.messageId){const oldSource=state?.chats?.find(c=>c.id===old.sourceId)?.title || 'Сохранённый диалог';row.append(elem('small','Прежний источник: '+oldSource+' · №'+old.messageId));}
    }
    if(e.detail!=='observed-habit'){
      if (e.priorQuote) row.append(elem('small','Предыдущая реплика'),sourceQuote(e.priorQuote,'Предыдущая реплика'));
      if(e.replacement) row.append(elem('small','Основание'), sourceQuote(e.quote,'Цитата из диалога'));
      else if (e.text !== e.quote) row.append(elem('small','Основание'),sourceQuote(e.quote,'Цитата из диалога'), elem('p','В память: '+e.text));
      else row.append(sourceQuote(e.quote,'Цитата для памяти'));
    }
    if(e.detail==='observed-habit' && Array.isArray(e.habitSources)){
      row.append(elem('p','В память: '+e.text),elem('small','Основание привычки · разные ответы'));
      for(const src of e.habitSources.slice(0,4)){if(Number.isSafeInteger(src?.messageId) && typeof src.quote==='string'){row.append(elem('small','Поправка №'+src.messageId+(Number.isSafeInteger(src.priorMessageId)?' · ответ №'+src.priorMessageId:'')),sourceQuote(src.quote,'Поправка к прежнему ответу'));}}
      row.append(elem('small','После принятия — локальная запись. Отправка в модель требует отдельного согласия.'));
    }
    if(Number.isInteger(e.evidenceCount) && e.evidenceCount>1)row.append(elem('small','Отдельных подтверждающих реплик: '+e.evidenceCount));
    if(typeof e.warning==='string' && e.warning)row.append(elem('small',e.warning));
    if(e.detail==='character' && typeof e.reason==='string' && e.reason.trim())row.append(elem('small','Названная причина: '+e.reason));
    if (e.kind === 'promise') row.append(elem('small','Запись о сказанном, не напоминание.'));
    if (!state?.safe) {
      const ops=elem('div'); ops.className='memoryActions';
      if(e.sourceValid!==false && (!e.replacement || e.replacement.valid===true)) {
        const label=e.replacement?'Подтвердить замену':'В память';
        const accept=button(label,()=>void decide('accept',e));
        accept.setAttribute('aria-label',label+': '+e.text); ops.append(accept);
      }
      ops.append(button('Не сохранять',()=>void decide('dismiss',e))); row.append(ops);
    }
    return row;
  }
  async function decide(action,e) {
    if (!state || state.safe || busy || proposalWriting) return;
    const body={experienceId:e.experienceId};
    if(action==='accept' && e.replacement) {
      const old=e.replacement;
      if(old.valid!==true || !confirm('Заменить показанную запись версии '+old.version+' новым предпочтением?'))return;
      body.replace={memoryId:old.memoryId,version:old.version};
    }
    proposalWriting=true;
    const wasOpen=proposals.open;
    const buttons=proposals.querySelectorAll('button');
    buttons.forEach(b=>b.disabled=true);
    try {
      await request('experience-'+action,body);
      if(body.replace) { picked.delete(body.replace.memoryId); count(); }
      lastDismissed=action==='dismiss' ? e : null;
      undo.hidden=!lastDismissed;
      const msg={accept:'Добавлено в память. В облако не отправлено.',dismiss:'Предложение скрыто.',restore:'Предложение возвращено.'}[action];
      notice.textContent=msg; proposalNotice.textContent=msg;
      await refreshAll();
      if(wasOpen && proposals.isConnected) { proposals.open=true; proposalCaption.focus(); }
    } catch(err) {
      if(err.status===409) await refreshAll();
      notice.textContent=proposalNotice.textContent=err.status===409 ? 'Запись изменилась. Список обновлён; замена не применена.' :
        err.message || 'Не удалось сохранить изменение.';
    }
    finally { proposalWriting=false; buttons.forEach(b=>b.disabled=false); }
  }
  async function refreshProposals() {
    const ticket=++proposalGeneration;
    if (!panel.open || !state) return;
    try {
      const data=await request('experience-list',{status:'pending'});
      if(ticket!==proposalGeneration || !panel.open) return;
      const pending=data.entries.filter(e=>e.status==='pending');
      if(!pending.length && !lastDismissed) { proposals.remove(); return; }
      if(!proposals.isConnected) panel.insertBefore(proposals,form);
      proposalCaption.textContent=pending.length ? 'Из разговора · '+pending.length+(data.more?'＋':'') : 'Из разговора';
      proposalItems.replaceChildren(...pending.map(suggestion));
      if(data.more) proposalItems.append(elem('p','Остальные появятся после разбора этих предложений.'));
      if(state.safe) undo.hidden=true;
    } catch(err) {
      // A failure in suggestions must not hide confirmed notes or leave stale controls.
      if(ticket!==proposalGeneration || !panel.open) return;
      proposalItems.replaceChildren();
      if(!proposals.isConnected) panel.insertBefore(proposals,form);
      proposalCaption.textContent='Из разговора';
      proposalNotice.textContent=err.message || 'Не удалось загрузить предложения.';
      undo.hidden=true;
    }
  }
  // The small topic shelf is local-only. Nothing is loaded while it is closed;
  // closing a discussion is a reversible bookmark, never execution or scheduling.
  const shelf=elem('details'), shelfLabel=elem('summary','Темы и обещания');
  shelf.id='growthShelf';
  const openItems=elem('div'), archived=elem('details'), archiveLabel=elem('summary','Закрытые');
  const closedItems=elem('div'), shelfNotice=elem('p');
  shelfNotice.setAttribute('role','status');
  archived.append(archiveLabel,closedItems);
  shelf.append(shelfLabel,elem('p','Открытое можно отложить и вернуть. Это журнал разговора, не планировщик задач.'),openItems,archived,shelfNotice);
  panel.insertBefore(shelf,form);
  let shelfGeneration=0, shelfWriting=false;
  const shelfPages={open:{entries:[],more:false},closed:{entries:[],more:false}};
  const eligible=e=>(e.kind==='promise' || e.detail==='topic') && ['pending','accepted'].includes(e.status);
  const topicTitle=e=>e.kind==='promise'?'Обещание в чате':'Тема разговора';
  function topicRow(e) {
    const row=elem('article');row.className='experienceCard';row.dataset.item=e.experienceId;
    const source=state?.chats?.find(c=>c.id===e.sourceId)?.title || 'Сохранённый диалог';
    row.append(elem('strong',topicTitle(e)),elem('small','Диалог: '+source+' · '+(e.status==='pending'?'не подтверждено':'в памяти')),
      sourceQuote(e.quote,'Цитата из диалога'));
    if(!state.safe) {
      const b=button(e.closed?'Вернуть в открытые':'Закрыть тему',()=>void changeTopic(e));
      b.setAttribute('aria-label',(e.closed?'Вернуть в открытые: ':'Закрыть тему: ')+e.quote);
      row.append(b);
    }
    return row;
  }
  async function changeTopic(e) {
    if(!state || state.safe || busy || shelfWriting)return;
    const action=e.closed?'reopen':'close';
    shelfWriting=true;
    const buttons=shelf.querySelectorAll('button');buttons.forEach(b=>b.disabled=true);
    try {
      await request('experience-'+action,{experienceId:e.experienceId});
      if(action==='close') archived.open=true;
      await refreshAll();
      shelfNotice.textContent=action==='close'?'Тема закрыта в журнале. Это не означает, что обещание выполнено.':'Тема снова открыта.';
      const target=[...shelf.querySelectorAll('[data-item]')].find(row=>row.dataset.item===e.experienceId);
      (target?.querySelector('button') || shelfLabel).focus();
    } catch(err) {
      if(err.status===404 || err.status===409) await refreshShelf();
      shelfNotice.textContent=err.message || 'Не удалось обновить тему.';
    } finally { shelfWriting=false; buttons.forEach(b=>b.disabled=false); }
  }
  function showTopics(status) {
    const slot=status==='open'?openItems:closedItems, page=shelfPages[status];
    const visible=page.entries.filter(e=>eligible(e) && Boolean(e.closed)===(status==='closed'));
    slot.replaceChildren(...visible.map(topicRow));
    if(status==='open' && !visible.length)slot.append(elem('p','Открытых тем и обещаний пока нет.'));
    if(status==='closed') { archived.hidden=!visible.length && !page.more;archiveLabel.textContent='Закрытые · '+visible.length+(page.more?'＋':''); }
    if(page.more)slot.append(button('Показать ещё',ev=>void moreTopics(status,ev.currentTarget)));
  }
  async function moreTopics(status,trigger) {
    const ticket=shelfGeneration,page=shelfPages[status];
    if(!panel.open || !shelf.open || trigger.disabled)return;
    trigger.disabled=true;
    try {
      const data=await request('experience-list',{status,offset:page.entries.length});
      if(ticket!==shelfGeneration || !panel.open || !shelf.open)return;
      const seen=new Set(page.entries.map(e=>e.experienceId));
      page.entries.push(...data.entries.filter(e=>!seen.has(e.experienceId)));page.more=data.more;
      showTopics(status);
    } catch(err){ if(ticket===shelfGeneration)shelfNotice.textContent=err.message; }
    finally{trigger.disabled=false;}
  }
  async function refreshShelf() {
    const ticket=++shelfGeneration;
    if(!state || !panel.open || !shelf.open)return;
    try {
      const rows=await Promise.all(['open','closed'].map(status=>request('experience-list',{status})));
      if(ticket!==shelfGeneration || !panel.open || !shelf.open)return;
      for(const [i,status] of ['open','closed'].entries()) {shelfPages[status]=rows[i];showTopics(status);}
    }catch(err){
      if(ticket!==shelfGeneration)return;
      openItems.replaceChildren();closedItems.replaceChildren();archived.hidden=true;
      shelfNotice.textContent=err.message || 'Не удалось прочитать журнал.';
    }
  }
  shelf.addEventListener('toggle',()=>{shelfNotice.textContent='';void refreshShelf();});
  // Local relationship map of confirmed notes, not an asserted knowledge graph.
  // It is closed by default, never chooses a note for the provider and uses
  // safe text nodes for every label or source.
  const semanticInfo=elem('p');semanticInfo.className='semanticInfo';semanticInfo.setAttribute('role','status');panel.insertBefore(semanticInfo,filter);
  const graph=elem('details'), graphCaption=elem('summary','Связи памяти');
  graph.id='memoryGraph';
  const graphNotice=elem('p');graphNotice.setAttribute('role','status');
  const graphCanvas=elem('div');graphCanvas.className='graphCanvas';
  const graphDetail=elem('div');graphDetail.className='graphDetail';
  graph.append(graphCaption,elem('p','Связи показывают общий источник или похожую тему, а не доказанный факт.'),graphCanvas,graphDetail,graphNotice);
  panel.insertBefore(graph,form);
  let graphGeneration=0, graphSelected=null;
  const svgEl=(name,attrs={})=>{const el=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));return el;};
  function graphDraw(data){
    graphCanvas.replaceChildren();graphDetail.replaceChildren();
    if(!Array.isArray(data.nodes) || !Array.isArray(data.edges) || data.nodes.length>20 || data.edges.length>100)throw Error('Некорректная карта памяти.');
    const nodes=data.nodes.filter(n=>typeof n?.memoryId==='string' && typeof n.text==='string' && Number.isInteger(n.version));
    if(!nodes.length){graphNotice.textContent='Подтверждённых записей пока нет.';graphSelected=null;return;}
    const ids=new Map(nodes.map((n,i)=>[n.memoryId,{n,i}]));
    const edges=data.edges.filter(e=>ids.has(e.source) && ids.has(e.target) && e.source!==e.target && typeof e.reason==='string');
    const canvas=svgEl('svg',{viewBox:'0 0 320 284',role:'group','aria-label':'Связи подтверждённых записей'});
    // Fixed stable orbit: relation lines are evidence of association, not motion.
    const cx=160,cy=137,r=nodes.length<=2?72:105;
    const coords=nodes.map((n,i)=>{const a=-Math.PI/2+2*Math.PI*i/nodes.length;return nodes.length===1?[cx,cy]:[cx+r*Math.cos(a),cy+r*Math.sin(a)];});
    canvas.append(svgEl('circle',{cx,cy,r,fill:'none',stroke:'#9d7c4734','stroke-dasharray':'3 6'}));
    for(const edge of edges){const [x1,y1]=coords[ids.get(edge.source).i],[x2,y2]=coords[ids.get(edge.target).i];const l=svgEl('line',{x1,y1,x2,y2,stroke:'#b48c55','stroke-width':1.2,opacity:.55});const title=svgEl('title');title.textContent=edge.reason;l.append(title);canvas.append(l);}
    const elements=new Map();
    function select(n){
      graphSelected=n.memoryId;for(const [id,g] of elements){g.classList.toggle('chosen',id===n.memoryId);g.setAttribute('aria-pressed',String(id===n.memoryId));}
      graphDetail.replaceChildren(elem('strong',title(n.kind)+(n.importance==='important'?' · важное':'')),elem('p',n.text),elem('small',n.sourceTitle?'Источник: '+n.sourceTitle:'Личная запись'));
      const links=edges.filter(e=>e.source===n.memoryId||e.target===n.memoryId);
      if(links.length){const list=elem('ul');for(const e of links){const other=ids.get(e.source===n.memoryId?e.target:e.source).n;const li=elem('li',e.reason+' · '+other.text);list.append(li);}graphDetail.append(list);}
      else graphDetail.append(elem('small','Прямых связей с показанными записями нет.'));
    }
    nodes.forEach((n,i)=>{
      const [x,y]=coords[i],g=svgEl('g',{class:'memoryGraphNode',role:'button',tabindex:'0','aria-label':title(n.kind)+': '+n.text,'aria-pressed':'false'});
      const ring=svgEl('circle',{cx:x,cy:y,r:13,fill:'#201b17',stroke:n.importance==='important'?'#f0ca91':'#98774e','stroke-width':1.6});
      const core=svgEl('circle',{cx:x,cy:y,r:4,fill:n.kind==='lesson'?'#b9d1c3':'#e9bf84'});
      const num=svgEl('text',{x,y:y+27,'text-anchor':'middle',fill:'#c7b591','font-size':11});num.textContent=String(i+1);
      const label=svgEl('title');label.textContent=n.text;g.append(ring,core,num,label);g.onclick=()=>select(n);
      g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(n);}};
      elements.set(n.memoryId,g);canvas.append(g);
    });
    graphCanvas.append(canvas);
    graphNotice.textContent=nodes.length+' записей · '+edges.length+' связей'+(data.more?' · показана часть карты':'');
    if(graphSelected && ids.has(graphSelected))select(ids.get(graphSelected).n);else graphSelected=null;
  }
  async function refreshGraph(){
    const ticket=++graphGeneration;
    if(!state || !panel.open || !graph.open)return;
    graphNotice.textContent='Читаю карту на этом компьютере…';
    try{const data=await request('memory-graph');if(ticket!==graphGeneration || !panel.open || !graph.open)return;graphDraw(data);}
    catch(e){if(ticket===graphGeneration){graphCanvas.replaceChildren();graphDetail.replaceChildren();graphNotice.textContent=e.message || 'Карта недоступна.';}}
  }
  graph.addEventListener('toggle',()=>{if(!graph.open){++graphGeneration;graphCanvas.replaceChildren();graphDetail.replaceChildren();graphSelected=null;}else void refreshGraph();});
  const checkpointBox=elem('details'),checkpointLabel=elem('summary','Текущая сцена');checkpointBox.id='sceneCheckpoint';
  const checkpointText=elem('p');checkpointText.className='checkpointText';
  const sceneLines=elem('p');sceneLines.className='sceneLines';
  checkpointBox.append(checkpointLabel,elem('p','Автоматическая локальная контрольная точка. Это художественные данные, не реальные события. Передача в модель требует отдельного просмотра.'),checkpointText,sceneLines);
  panel.insertBefore(checkpointBox,form);
  let checkpointGeneration=0;
  async function refreshCheckpoint(){
    const ticket=++checkpointGeneration;checkpointBox.hidden=state?.checkpoints!==true;
    if(checkpointBox.hidden || !panel.open || !checkpointBox.open)return;
    if(!current){checkpointText.textContent='Нет текущей сцены.';sceneLines.textContent='';return;}
    const id=current;checkpointText.textContent='Читаю локальную сцену…';
    try{const data=await request('scene-checkpoint',{id});if(ticket!==checkpointGeneration || current!==id || !checkpointBox.open || !panel.open)return;
      checkpointText.textContent=data?.checkpoint?.text || 'Активной сохранённой сцены нет.';
      const states={active:'активна',paused:'отложена',closed:'завершена'};
      const lines=Array.isArray(data?.lines)?data.lines.filter(l=>typeof l.name==='string' && states[l.status]):[];
      sceneLines.textContent=lines.length?'Линии: '+lines.map(l=>l.name+' ('+states[l.status]+')').join(' · '):'';
    }catch(e){if(ticket===checkpointGeneration)checkpointText.textContent=e.message || 'Контрольная точка недоступна.';}
  }
  checkpointBox.addEventListener('toggle',()=>void refreshCheckpoint());
  const ledgerBox=elem('details'),ledgerCaption=elem('summary','Опыт и хронология памяти');
  ledgerBox.id='memoryLedger';
  const ledgerList=elem('div'),ledgerNotice=elem('p');ledgerNotice.setAttribute('role','status');
  const trialsList=elem('div');trialsList.className='lessonTrialList';
  const evolutionList=elem('div');evolutionList.className='evolutionList';
  ledgerBox.append(ledgerCaption,elem('p','Версии, основания, важность и записи, которые стоит перепроверить. Старый текст не восстанавливается.'),evolutionList,ledgerList,trialsList,ledgerNotice);
  panel.insertBefore(ledgerBox,form);
  let ledgerGeneration=0;
  const groupLabels={event:'Событие',knowledge:'Знание',lesson:'Урок',character:'Художественная личность'};
  const proofLabels={author_confirmed:'Подтверждённая запись',author_report:'Со слов пользователя',model_statement:'Реплика персонажа, не внешний факт',confirmed_fiction:'Подтверждённый вымысел',metadata_only:'Только история версии'};
  const actionLabels={baseline:'Состояние при обновлении',created:'Добавлено',changed:'Изменено',revoked:'Удалено'};
  const characterFacets={trait:'Характер',value:'Принципы',habit:'Привычки',preference:'Вкусы',interest:'Интересы'};
  function ledgerCard(e){
    const card=elem('article');card.className='ledgerCard';
    const group=(e.decisionKind==='scene-decision'?'Решение королевы':e.decisionKind==='scene-outcome'?'Последствие решения':null) || characterFacets[e.characterFacet] || groupLabels[e.category] || 'Запись памяти',action=actionLabels[e.action] || 'Изменение';
    card.append(elem('strong',action+' · '+group+(e.importance==='important'?' · важное':'')));
    if(typeof e.when==='string'){
      const dt=new Date(e.when);card.append(elem('small',Number.isFinite(dt.valueOf())?dt.toLocaleString('ru-RU')+' · версия '+e.version:'Версия '+e.version));
    }
    if(e.current===true && typeof e.text==='string'){
      if(e.decision && typeof e.decision.choice==='string'){const dl=elem('dl');dl.className='decisionFields';for(const [key,label] of [['choice','Решение'],['reason','Причина'],['outcome','Последствие'],['revision','Пересмотр']]){if(typeof e.decision[key]==='string' && e.decision[key])dl.append(elem('dt',label),elem('dd',e.decision[key]));} card.append(dl);card.append(elem('small','Художественная сцена · со слов автора.'));}
      else card.append(elem('p',e.text));if(e.sourceTitle)card.append(elem('small','Источник: '+e.sourceTitle));if(e.observedAt){const dt=new Date(e.observedAt);if(Number.isFinite(dt.valueOf())) card.append(elem('small','Сообщение: '+dt.toLocaleString('ru-RU')));}}
    else card.append(elem('small','Текст предыдущей версии не хранится в журнале.'));
    if(e.current===true && Array.isArray(e.characterHistory) && e.characterHistory.length>1){
      const timeline=elem('details');timeline.className='characterHistory';timeline.append(elem('summary','Хроника характера'));
      for(const row of e.characterHistory.slice(0,12)){
        if(!Number.isInteger(row?.version))continue;
        const block=elem('div'),date=new Date(row.when);
        block.append(elem('small','Версия '+row.version+(Number.isFinite(date.valueOf())?' · '+date.toLocaleDateString('ru-RU'):'')+(row.current?' · действует':' · история')));
        if(row.sourceAvailable===true && typeof row.quote==='string'){if(typeof row.priorQuote==='string')block.append(elem('small','Предложение героини'),elem('p',row.priorQuote));block.append(elem('p',row.quote));if(row.sourceTitle)block.append(elem('small','Диалог: '+row.sourceTitle));}
        else if(!row.current)block.append(elem('small','Прежний источник недоступен.'));
        timeline.append(block);
      }
      if(e.moreCharacterHistory===true)timeline.append(elem('small','Показаны последние версии.'));
      card.append(timeline);
    }
    if(proofLabels[e.evidence])card.append(elem('small',proofLabels[e.evidence]));
    if(typeof e.warning==='string' && e.warning){const hint=elem('p',e.warning);hint.className='ledgerWarning';card.append(hint);}
    return card;
  }
  const evolutionOpen=new Set();
  function preserveGrowth(section,key){
    section.dataset.growth=key;section.open=evolutionOpen.has(key);
    section.addEventListener('toggle',()=>{if(!section.isConnected)return;if(section.open)evolutionOpen.add(key);else evolutionOpen.delete(key);});
    return section;
  }
  // The detailed evidence remains inside the existing tree. No new menu,
  // automatic memory selection, or cloud requests are introduced.
  const validCount=x=>Number.isSafeInteger(x)&&x>=0;
  const bounded=(x,n)=>Array.isArray(x)?x.slice(0,n):[];
  function evidenceIds(sources){
    const ids=[];
    for(const source of bounded(sources,8)){
      for(const field of ['messageId','answerId','feedbackId','promptId']){
        const id=source?.[field];if(Number.isSafeInteger(id)&&id>0&&!ids.includes(id))ids.push(id);
      }
    }
    return ids.length?'Основания: '+ids.map(x=>'№'+x).join(', '):'';
  }
  function growthCard(label,summary,detail,sources){
    const card=elem('article');card.className='ledgerCard';
    if(typeof label==='string')card.append(elem('strong',label));
    if(typeof summary==='string'&&summary)card.append(elem('small',summary));
    if(typeof detail==='string'&&detail)card.append(elem('p',detail));
    const ids=evidenceIds(sources);if(ids)card.append(elem('small',ids));
    return card;
  }
  function growthSection(key,label){
    const folded=preserveGrowth(elem('details'),key);folded.className='growthDetails';folded.append(elem('summary',label));return folded;
  }
  function drawGrowthProfile(profile,target){
    if(!profile||!Array.isArray(profile.facets))return;
    const folded=growthSection('profile','Характер, понимание и связи');
    const confidence={confirmed:'Есть подтверждённый источник',proposed:'Есть предложение, не принятое правило',none:'Пока нет подтверждения'};
    for(const row of bounded(profile.facets,15)){
      if(typeof row?.label!=='string'||!validCount(row.confirmed)||!validCount(row.pending))continue;
      folded.append(growthCard(row.label,'Подтверждено: '+row.confirmed+' · предложено: '+row.pending+(confidence[row.confidence]?' · '+confidence[row.confidence]:''),row.note,row.sources));
    }
    for(const conflict of bounded(profile.conflicts,4)){
      if(typeof conflict?.label!=='string')continue;
      const card=growthCard('Проверить противоречие: '+conflict.label,
        'Действует: '+(conflict.current?.value||'запись')+' · предложение: '+(conflict.proposed?.value||'поправка'),conflict.reason,[conflict.current,conflict.proposed]);
      card.classList.add('ledgerWarning');folded.append(card);
    }
    for(const link of bounded(profile.links,6)){
      if(typeof link?.fromLabel!=='string'||typeof link?.toLabel!=='string')continue;
      folded.append(growthCard(link.fromLabel+' ↔ '+link.toLabel,'Связь по источнику или критерию, не причинная зависимость',link.reason,link.sources));
    }
    if(profile.canon?.protected===true){
      const canon=profile.canon;
      folded.append(growthCard('Неизменный канон',typeof canon.name==='string'?canon.name:'Тэнмиюка',
        typeof canon.note==='string'?canon.note:'Основной облик не меняется автоматически.'));
    }
    if(profile.limited===true)folded.append(elem('small','Показана ограниченная выборка текущих источников.'));
    target.append(folded);
  }
  function drawGrowthTimeline(data,target){
    if(!data||!Array.isArray(data.periods))return;
    const period=growthSection('periods','Рост за неделю и месяц');
    period.append(elem('p','Сопоставляются равные периоды UTC и одна модель. Числа отражают объём наблюдений, не уровень интеллекта.'));
    const counts=row=>['turns','applications','success','failure','liked','disliked'].every(k=>validCount(row?.[k]))?
      'обменов '+row.turns+' · применений '+row.applications+' · помогло '+row.success+' · не помогло '+row.failure+' · нравится '+row.liked+' · не нравится '+row.disliked:'Нет измерения';
    for(const row of bounded(data.periods,24)){
      if(![7,30].includes(row?.days)||typeof row.model!=='string')continue;
      const card=growthCard(row.days===7?'7 дней':'30 дней',row.model);
      if(typeof row.currentFrom==='string'&&typeof row.through==='string')card.append(elem('small',row.currentFrom+' — '+row.through));
      card.append(elem('p','Сейчас: '+counts(row.current)),elem('p','Предыдущий период: '+counts(row.previous)));
      period.append(card);
    }
    if(!data.periods.length)period.append(elem('small','Пока нет подтверждённых наблюдений в выбранных периодах.'));
    target.append(period);
    const stability=growthSection('stability','Устойчивость и незавершённый опыт');
    stability.append(elem('p','Без явного сообщения о результате оценка ответа не считается успехом.'));
    const states={review:'Стоит пересмотреть',repeated:'Есть повторные подтверждения',insufficient:'Недостаточно данных'};
    for(const row of bounded(data.durability,12)){
      if(typeof row?.label!=='string'||!states[row.state])continue;
      const card=growthCard(row.label,states[row.state]+(validCount(row.distinctDays)?' · дней: '+row.distinctDays:''),row.reason,row.sources);
      if(row.state==='review')card.classList.add('ledgerWarning');stability.append(card);
    }
    for(const row of bounded(data.pendingOutcomes,12)){
      if(typeof row?.label!=='string')continue;
      stability.append(growthCard(row.label,'Результат не подтверждён',typeof row.when==='string'?row.when:'',[row]));
    }
    if(!data.pendingOutcomes?.length&&!data.durability?.length)stability.append(elem('small','Пока нет проверенных применений выбранных уроков.'));
    target.append(stability);
    const history=growthSection('timeline','Хронология развития и следующий шаг');
    const kinds={applied:'Применён урок',reported_success:'Сообщение об успехе',reported_failure:'Сообщение о неудаче',liked:'Положительный отзыв',disliked:'Отрицательный отзыв',format_met:'Форма соблюдена',format_exceeded:'Нарушена форма'};
    for(const row of bounded(data.history,16)){
      if(typeof row?.label!=='string'||!kinds[row.kind])continue;
      history.append(growthCard(kinds[row.kind]+': '+row.label,[row.when,row.model].filter(x=>typeof x==='string').join(' · '),'',[row]));
    }
    if(!data.history?.length)history.append(elem('small','Пока нет событий, подтверждённых источниками.'));
    for(const row of bounded(data.nextSteps,8)){
      if(typeof row?.label!=='string')continue;
      history.append(growthCard('Следующий шаг',row.model,row.label,[row]));
    }
    if(!data.nextSteps?.length)history.append(elem('small','Нет обоснованных предложений для пересмотра.'));
    if(Object.entries(data.limits||{}).some(([k,v])=>k.startsWith('more')&&v===true))history.append(elem('small','Показана часть локальных наблюдений; ранние записи могут не входить в сводку.'));
    target.append(history);
  }
  function drawGrowthChecks(data,target){
    if(!Array.isArray(data?.checks))return;
    const folded=growthSection('local-checks','Контрольные диалоги');
    folded.append(elem('p','Локальные синтетические проверки функций проекта. Они не измеряют качество живых ответов модели.'));
    for(const check of bounded(data.checks,24)){
      if(typeof check?.label!=='string'||typeof check.passed!=='boolean')continue;
      const card=growthCard(check.label,check.passed?'Проверка прошла':'Не пройдена',check.detail);
      if(!check.passed)card.classList.add('ledgerWarning');folded.append(card);
    }
    target.append(folded);
  }
  function drawEvolution(data){
    for(const old of evolutionList.querySelectorAll('details[data-growth]')){if(old.open)evolutionOpen.add(old.dataset.growth);else evolutionOpen.delete(old.dataset.growth);}
    evolutionList.replaceChildren();
    if(!data || !Array.isArray(data.patterns) || !Array.isArray(data.trials))return;
    const title=elem('strong','Дерево развития');title.className='evolutionHeading';
    const core=elem('div','Тэнмиюка');core.className='evolutionCore';
    const tree=elem('div');tree.className='evolutionTree';tree.setAttribute('aria-label','Четыре направления развития по локальным источникам');
    const branchLabels={character:['Характер','подтверждённые черты'],wisdom:['Мудрость','отзывы о результате совета'],understanding:['Понимание','типы повторных поправок'],humor:['Юмор','подтверждённые предпочтения и шутки']};
    for(const [key,[name,label]] of Object.entries(branchLabels)){
      const branch=elem('div');branch.className='evolutionBranch';
      const raw=data.branches?.[key],count=Number.isSafeInteger(raw)?raw:raw?.count;
      branch.append(elem('span',name));
      if(Number.isSafeInteger(count) && count>=0)branch.append(elem('strong',String(count)),elem('small',label));
      else branch.append(elem('small','Нет сводки'));
      tree.append(branch);
    }
    evolutionList.append(title,elem('p','Это учтённые источники, а не проценты сознания или уровни интеллекта.'),core,tree);
    if(Number.isSafeInteger(data.scanned)&&data.scanned>=0)evolutionList.append(elem('small','Локальных наблюдений об обменах: '+data.scanned));
    if(data.patterns.length){
      const folded=preserveGrowth(elem('details'),'patterns');folded.className='growthDetails';folded.append(elem('summary','Повторяющиеся наблюдения'));
      for(const row of data.patterns.slice(0,12)){
        if(typeof row?.label!=='string' || !Number.isSafeInteger(row.count))continue;
        const card=elem('article');card.className='ledgerCard';card.append(elem('p',row.label),elem('small','Наблюдений: '+row.count+(row.state==='review'?' · действующую привычку стоит пересмотреть':' · предложение, не принятое правило')));
        if(typeof row.suggestion==='string' && row.suggestion)card.append(elem('small',row.state==='review'?'Проверяемая привычка':'Предлагаемая привычка'),elem('p',row.suggestion));
        if(typeof row.proposalId==='string' && row.state!=='review')card.append(elem('small','Готово к рассмотрению в разделе «Из разговора».'));
        if(Array.isArray(row.sources)){const ids=row.sources.filter(r=>Number.isSafeInteger(r?.messageId)).slice(0,8).map(r=>'№'+r.messageId);if(ids.length)card.append(elem('small','Источники: '+ids.join(', ')));}
        folded.append(card);
      }
      evolutionList.append(folded);
    }
    if(data.trials.length){
      const folded=preserveGrowth(elem('details'),'trials');folded.className='growthDetails';folded.append(elem('summary','Сравнение до и после'));
      const stats=(row)=>Number.isSafeInteger(row?.checked)?'проверено '+row.checked+' · выполнено '+(row.met||0)+' · превышено '+(row.exceeded||0):'Нет измерения';
      const feedback=(r)=>'Отзывы: понравилось '+(r?.liked||0)+' · не понравилось '+(r?.disliked||0)+'; результаты: помогло '+(r?.success||0)+' · не помогло '+(r?.failure||0);
      for(const row of data.trials.slice(0,16)){
        if(typeof row?.label!=='string')continue;
        const card=elem('article');card.className='ledgerCard';card.append(elem('strong',row.label),elem('small',(typeof row.model==='string'?row.model:'Модель')+(Number.isInteger(row.version)?' · версия '+row.version:'')),elem('p','До: '+stats(row.before)),elem('p','После: '+stats(row.after)),elem('small','До · '+feedback(row.before)),elem('small','После · '+feedback(row.after)));
        if(row.review===true){const warn=elem('p','Стоит пересмотреть: '+(typeof row.reason==='string'?row.reason:'наблюдались замечания.'));warn.className='ledgerWarning';card.append(warn);}
        if(typeof row.reviewAdvice?.action==='string'){card.append(elem('p',row.reviewAdvice.action));const evidence=Array.isArray(row.reviewAdvice.evidence)?row.reviewAdvice.evidence.filter(x=>Number.isSafeInteger(x?.answerId)).slice(0,4):[];if(evidence.length)card.append(elem('small','Основания: '+evidence.map(x=>'ответ №'+x.answerId+(Number.isSafeInteger(x.feedbackId)?' / отзыв №'+x.feedbackId:'')).join(', ')));}
        folded.append(card);
      }
      folded.append(elem('small','Сравнение формы и отзывов не доказывает причинность или изменение модели.'));
      evolutionList.append(folded);
    }
    if(data.profile || data.timeline || data.localChecks){
      const expanded=growthSection('expanded','Подробнее о развитии');
      drawGrowthProfile(data.profile,expanded);drawGrowthTimeline(data.timeline,expanded);drawGrowthChecks(data.localChecks,expanded);
      evolutionList.append(expanded);
    }
    if(data.limited===true)evolutionList.append(elem('small','Показана ограниченная выборка локальных наблюдений.'));
  }
  function drawTrials(data){
    trialsList.replaceChildren();
    if(!Array.isArray(data?.entries) || !data.entries.length)return;
    const rating={like:'Ответ понравился',dislike:'Ответ не понравился',none:'Нет оценки ответа'};
    const outcomes={reported_success:'Со слов пользователя: помогло',reported_failure:'Со слов пользователя: не помогло',unknown:'Результат не подтверждён'};
    const formats={one_question_limit_met:'Проверка формы: не больше одного вопроса',one_question_limit_exceeded:'Проверка формы: больше одного вопроса',not_checked:'Форма автоматически не оценивалась'};
    trialsList.append(elem('strong','Проверка уроков'),elem('p','Зафиксирована передача выбранного урока модели. Ни отзыв, ни проверка формы не доказывают, что изменилась сама модель.'));
    for(const trial of data.entries.slice(0,32)){
      if(!trial || typeof trial.memoryId!=='string' || !Number.isInteger(trial.version))continue;
      const card=elem('article');card.className='ledgerCard lessonTrialCard';
      card.append(elem('p',typeof trial.text==='string'?trial.text:'Урок из памяти'),elem('small','Версия '+trial.version+(typeof trial.model==='string'?' · '+trial.model:'')),elem('small',formats[trial.formatCheck] || formats.not_checked),elem('small',rating[trial.rating] || rating.none),elem('small',outcomes[trial.outcome] || outcomes.unknown));
      if(trial.singleSelection===false)card.append(elem('small','Несколько выбранных записей: отдельный эффект не установлен.'));
      const trialChat=(state?.chats||[]).find(c=>c.id===trial.conversationId);
      if(Number.isSafeInteger(trial.answerId))card.append(elem('small',(trialChat?'Диалог: '+trialChat.title+' · ':'')+'Ответ №'+trial.answerId+(Number.isSafeInteger(trial.feedbackId)?' · отзыв №'+trial.feedbackId:'')));
      if(!state?.safe && (trial.rating==='dislike' || trial.outcome==='reported_failure' || trial.formatCheck==='one_question_limit_exceeded')){
        card.append(button('Отозвать урок',async()=>{await remove(trial);await refreshLedger();}));
      }
      trialsList.append(card);
    }
    if(data.more)trialsList.append(elem('small','Показаны последние проверки.'));
  }
  async function refreshLedger(){
    const ticket=++ledgerGeneration;ledgerBox.hidden=state?.ledger!==true;
    if(ledgerBox.hidden || !panel.open || !ledgerBox.open)return;
    ledgerNotice.textContent='Читаю журнал…';
    try{const data=await request('memory-ledger');if(ticket!==ledgerGeneration || !panel.open || !ledgerBox.open)return;
      if(!Array.isArray(data.entries)||data.entries.length>100)throw Error('Некорректный журнал памяти.');
      drawEvolution(data.evolution);ledgerList.replaceChildren(...data.entries.map(ledgerCard));drawTrials(data.lessonTrials);ledgerNotice.textContent=data.entries.length?(data.more?'Показаны недавние изменения.':''):'Записей пока нет.';
    }catch(e){if(ticket===ledgerGeneration){ledgerList.replaceChildren();trialsList.replaceChildren();evolutionList.replaceChildren();ledgerNotice.textContent=e.message || 'Журнал недоступен.';}}
  }
  ledgerBox.addEventListener('toggle',()=>void refreshLedger());
  const vectorBox=elem('details'),vectorCaption=elem('summary','Постоянный векторный индекс');vectorBox.id='vectorIndex';
  const vectorNotice=elem('p');vectorNotice.setAttribute('role','status');
  const vectorMeter=elem('progress');vectorMeter.max=1;vectorMeter.value=0;vectorMeter.setAttribute('aria-label','Покрытие локального индекса');
  const vectorAction=button('Построить индекс',()=>void toggleVector());
  vectorBox.append(vectorCaption,elem('p','Локальная обработка подходящих сообщений и подтверждённых записей. Сеть и Cloud.ru не используются. Поиск по словам остаётся доступен.'),vectorNotice,vectorMeter,vectorAction);
  panel.insertBefore(vectorBox,form);
  let vectorRunning=false,vectorGeneration=0,vectorCurrent=null;
  function showVector(data){
    const fields=['total','indexed','skipped','remaining','chunks'];
    if(!data || fields.some(k=>!Number.isSafeInteger(data[k]) || data[k]<0))throw Error('Некорректный статус индекса.');
    vectorCurrent=data;
    vectorMeter.max=Math.max(1,data.total);vectorMeter.value=Math.min(data.total,data.indexed+data.skipped);
    vectorNotice.textContent='Готово: '+data.indexed+' · пропущено: '+data.skipped+' · осталось: '+data.remaining+' · векторов: '+data.chunks+(data.modelReady?'':' · сначала установите локальную модель.');
    vectorAction.textContent=vectorRunning?'Остановить после пакета':data.complete?'Проверить обновления индекса':'Построить или продолжить индекс';
    vectorAction.disabled=Boolean(state?.safe || (!vectorRunning && !data.modelReady));
  }
  async function refreshVector(){
    vectorBox.hidden=state?.vectorIndex!==true;
    if(vectorBox.hidden || !panel.open || !vectorBox.open || vectorRunning)return;
    const ticket=++vectorGeneration;
    try{const data=await request('semantic-index-status');if(ticket!==vectorGeneration || !panel.open || !vectorBox.open)return;showVector(data);}
    catch(e){if(ticket===vectorGeneration) {vectorNotice.textContent=e.message || 'Индекс недоступен.';vectorAction.disabled=true;}}
  }
  async function toggleVector(){
    if(vectorRunning){vectorRunning=false;vectorAction.textContent='Завершаю текущий пакет…';vectorAction.disabled=true;return;}
    if(!state || state.safe || !vectorCurrent?.modelReady || busy || !vectorBox.open)return;
    if(!confirm('Построить постоянный смысловой индекс на этом компьютере? Это использует процессор и дисковое место, не отправляя переписку в облако.'))return;
    vectorRunning=true;const ticket=++vectorGeneration;vectorAction.textContent='Остановить после пакета';
    try{
      // Each request is a separate, bounded local batch. No hidden background
      // work continues when this panel closes or the user stops the build.
      while(vectorRunning && panel.open && vectorBox.open && ticket===vectorGeneration && !busy){
        const before=vectorCurrent?.remaining;
        const data=await request('semantic-index-step',{confirmed:true});
        if(ticket!==vectorGeneration)return;
        showVector(data);
        if(!vectorRunning || data.complete || !data.modelReady || data.busy || (!data.processedChunks && before===data.remaining))break;
        await new Promise(resolve=>setTimeout(resolve,120));
      }
    }catch(e){if(ticket===vectorGeneration)vectorNotice.textContent=e.message || 'Индексирование остановлено.';}
    finally{if(ticket===vectorGeneration){vectorRunning=false;vectorAction.disabled=Boolean(state?.safe || !vectorCurrent?.modelReady);vectorAction.textContent='Построить или продолжить индекс';if(panel.open&&vectorBox.open)void refreshVector();}}
  }
  vectorBox.addEventListener('toggle',()=>{if(!vectorBox.open){vectorRunning=false;}else void refreshVector();});
  panel.addEventListener('toggle',()=>{if(!panel.open)vectorRunning=false;});
  function refreshAll() { return Promise.all([refresh(),refreshProposals(),refreshShelf(),refreshGraph(),refreshCheckpoint(),refreshLedger(),refreshVector()]); }
  async function refresh() {
    const ticket = ++generation;
    if (!panel.open || !state) return;
    form.hidden = Boolean(state.safe); updateSource();
    semanticInfo.textContent=state.semantic?.label || '';semanticInfo.hidden=!semanticInfo.textContent;
    try {
      const data = await request('memory-search', {query:filter.value});
      if (ticket !== generation || !panel.open) return;
      items.replaceChildren(...data.entries.map(record)); count();
      if (!data.entries.length) items.append(elem('p',filter.value.trim() ? 'Совпадений нет.' : 'Записей пока нет.'));
      if (data.more) items.append(elem('p','Показаны первые 25. Уточните поиск.'));
    } catch(e) { if (ticket === generation) notice.textContent = e.message; }
  }
  panel.addEventListener('toggle', refreshAll);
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
      lastDismissed=null; undo.hidden=true; proposalNotice.textContent=''; proposalItems.replaceChildren();
      shelfNotice.textContent=''; openItems.replaceChildren(); closedItems.replaceChildren();graphSelected=null;graphCanvas.replaceChildren();graphDetail.replaceChildren();checkpointText.textContent='';sceneLines.textContent='';ledgerList.replaceChildren();trialsList.replaceChildren();evolutionList.replaceChildren();ledgerNotice.textContent='';
      items.querySelectorAll('input:checked').forEach(el => {el.checked=false;}); void refreshAll();
    }, refresh:refreshAll
  };
})();
