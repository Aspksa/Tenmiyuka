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
  let nextOffset=null;
  const moreMemory=button('Показать ещё',()=>void refresh(true));moreMemory.hidden=true;moreMemory.className='memoryMore';
  panel.append(elem('p','Записи доступны во всех диалогах на этом компьютере. В облако уходят только отмеченные записи после подтверждения.'), filter, selectedLine, items, moreMemory, form, notice);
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
    const row = elem('section'); row.className = 'memoryRecord';row.dataset.memoryId=entry.memoryId;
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
    if(typeof entry.freshness?.label==='string'&&['expired','valid-until','dated','invalid-date'].includes(entry.freshness.state)){
      const mark=elem('small',entry.freshness.label);mark.className='mindFreshness';mark.dataset.state=entry.freshness.state;row.append(mark);
    }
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
  const soulFacetLabels={value:'Ценности',interest:'Интерес',biography:'Биография',childhood:'Детство', 'coming-of-age':'Взросление',formative:'Становление характера',dream:'Мечта',aspiration:'Стремление',tradition:'Традиция', 'favorite-place':'Любимое место','favorite-music':'Любимая музыка','favorite-book':'Любимая книга','favorite-activity':'Любимое занятие',symbol:'Символ',association:'Ассоциация',reflection:'Размышление',milestone:'Важная веха',belief:'Убеждение',lesson:'Урок героини','revealed-trait':'Новая грань характера',decision:'Решение','decision-outcome':'Последствие', 'honor-code':'Кодекс чести','power-cost':'Цена могущества','past-mystery':'Тайна прошлого','tail-symbolism':'Символика хвостов','inner-conflict':'Внутреннее противоречие','cherished-memory':'Дорогое воспоминание','public-private':'При дворе и наедине','pride-choice':'Гордость в поступках','court-tastes':'Одежда, украшения и атмосфера','object-memory':'Память вещей','story-writing':'Письма и дневники','trust-episode':'Эпизод доверия','care-action':'Забота в поступках','shared-episode':'Совместное событие','shy-pride':'Смущение за гордостью','reconciliation':'Разногласия и примирения','story-language':'Свои фразы и обычаи'};
  function suggestion(e) {
    const row = elem('article'); row.className = 'experienceCard';
    const specifics={topic:'Открытая тема',joke:'Своя шутка',expression:'Наше выражение',moment:'Важный момент',scene:'Событие художественной сцены','scene-tradition':'Традиция из общей сцены','scene-decision':'Решение королевы','scene-outcome':'Последствие решения',character:'Художественный вкус Тэнмиюки',knowledge:'Знание из разговора','style-error':'Замеченная ошибка общения','tone-reaction':'Реакция на тон','topic-reaction':'Реакция на тему','emotion-context':'Эмоция в прошлом разговоре','topic-interest':'Интерес к теме','observed-habit':'Новая привычка из опыта',success:'Что помогло',failure:'Что не помогло'};
    const facets={trait:'Черта характера',value:'Принцип',habit:'Привычка',preference:'Вкус',interest:'Интерес',...soulFacetLabels};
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
    if(e.detail==='scene-tradition'&&Number.isSafeInteger(e.traditionSource?.messageId)&&e.traditionSource.messageId>0)
      row.append(sourceControl('Подтверждённая сцена · сообщение №'+e.traditionSource.messageId,e.traditionSource));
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
  const graphEvidence=elem('div');graphEvidence.className='graphEvidence';
  graph.append(graphCaption,elem('p','Связи показывают общий источник, тему или явную последовательность подтверждённых записей. Это не доказательство причинности само по себе.'),graphCanvas,graphDetail,graphEvidence,graphNotice);
  panel.insertBefore(graph,form);
  let graphGeneration=0, graphSelected=null;
  const svgEl=(name,attrs={})=>{const el=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));return el;};
  function graphDraw(data){
    graphCanvas.replaceChildren();graphDetail.replaceChildren();graphEvidence.replaceChildren();
    if(!Array.isArray(data.nodes) || !Array.isArray(data.edges) || data.nodes.length>20 || data.edges.length>100)throw Error('Некорректная карта памяти.');
    const nodes=data.nodes.filter(n=>typeof n?.memoryId==='string' && typeof n.text==='string' && Number.isInteger(n.version));
    if(!nodes.length){graphNotice.textContent='Подтверждённых записей пока нет.';graphSelected=null;return;}
    const ids=new Map(nodes.map((n,i)=>[n.memoryId,{n,i}]));
    const relationKinds={
      'decision-outcome':'Решение → последствие','outcome-position':'Последствие → позиция','event-tradition':'Эпизод → традиция',
      'shared-source':'Общий источник','topic':'Общая тема','same-dialogue':'Один диалог','exact-copy':'Точное совпадение'
    };
    const linksOf=(n)=>({conversationId:n.sourceId,messageId:n.messageId});
    const validLink=r=>typeof r?.conversationId==='string'&&Number.isSafeInteger(r?.messageId)&&r.messageId>0;
    const stamp=value=>{const d=typeof value==='string'?new Date(value):null;return d&&Number.isFinite(d.getTime())?d.toLocaleString('ru-RU',{dateStyle:'medium',timeStyle:'short'}):'';};
    const edges=data.edges.filter(e=>ids.has(e.source) && ids.has(e.target) && e.source!==e.target && typeof e.reason==='string');
    const canvas=svgEl('svg',{viewBox:'0 0 320 284',role:'group','aria-label':'Связи подтверждённых записей'});
    const defs=svgEl('defs'),arrow=svgEl('marker',{id:'memoryProofArrow',viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:5,markerHeight:5,orient:'auto'});arrow.append(svgEl('path',{d:'M0 0 L8 4 L0 8 Z',fill:'#e1ba7f'}));defs.append(arrow);canvas.append(defs);
    // Fixed stable orbit: relation lines are evidence of association, not motion.
    const cx=160,cy=137,r=nodes.length<=2?72:105;
    const coords=nodes.map((n,i)=>{const a=-Math.PI/2+2*Math.PI*i/nodes.length;return nodes.length===1?[cx,cy]:[cx+r*Math.cos(a),cy+r*Math.sin(a)];});
    canvas.append(svgEl('circle',{cx,cy,r,fill:'none',stroke:'#9d7c4734','stroke-dasharray':'3 6'}));
    for(const edge of edges){const [x1,y1]=coords[ids.get(edge.source).i],[x2,y2]=coords[ids.get(edge.target).i];
      const typed=['decision-outcome','outcome-position','event-tradition'].includes(edge.kind),exact=edge.kind==='exact-copy';
      const length=Math.hypot(x2-x1,y2-y1),inset=typed&&length>16?14/length:0;
      const l=svgEl('line',{x1,y1,x2:x2-(x2-x1)*inset,y2:y2-(y2-y1)*inset,stroke:typed?'#e1ba7f':exact?'#a6c4b1':'#b48c55','stroke-width':typed?2:1.2,opacity:typed ? .9 : .55});
      if(typed)l.setAttribute('marker-end','url(#memoryProofArrow)');if(exact)l.setAttribute('stroke-dasharray','2 3');l.dataset.relation=Object.hasOwn(relationKinds,edge.kind)?edge.kind:'association';
      const title=svgEl('title');title.textContent=edge.reason;l.append(title);canvas.append(l);}
    const elements=new Map();
    function select(n){
      graphSelected=n.memoryId;for(const [id,g] of elements){g.classList.toggle('chosen',id===n.memoryId);g.setAttribute('aria-pressed',String(id===n.memoryId));}
      graphDetail.replaceChildren(elem('strong',title(n.kind)+(n.importance==='important'?' · важное':'')),elem('p',n.text),elem('small',n.sourceTitle?'Источник: '+n.sourceTitle:'Личная запись'));
      if(n.status==='current'||n.status==='closed'){graphDetail.append(elem('small',(n.scope==='fiction'?'Художественная история · ':'')+(n.status==='closed'?'Закрытая запись':'Действующая версия')+' · версия '+n.version+(stamp(n.updatedAt)?' · '+stamp(n.updatedAt):'')));}
      if(n.previousVersion?.status==='historical'&&Number.isInteger(n.previousVersion.version)&&n.previousVersion.version<n.version)graphDetail.append(elem('small','Прежняя версия '+n.previousVersion.version+' · история'+(stamp(n.previousVersion.when)?' · '+stamp(n.previousVersion.when):'')+'; не используется как действующая.'));
      if(validCount(n.sourceCount)&&n.sourceCount>1)graphDetail.append(elem('small','Дословных совпадений в проверенной выборке: '+n.sourceCount));
      const seenSources=new Set();for(const ref of [linksOf(n),...bounded(n.sources,8)]){if(!validLink(ref))continue;const key=ref.conversationId+':'+ref.messageId;if(seenSources.has(key))continue;seenSources.add(key);graphDetail.append(sourceControl('К сообщению №'+ref.messageId,ref));}
      if(n.moreSources===true)graphDetail.append(elem('small','Показана часть точных источников.'));
      const links=edges.filter(e=>e.source===n.memoryId||e.target===n.memoryId);
      if(links.length){const list=elem('ul');for(const e of links){const other=ids.get(e.source===n.memoryId?e.target:e.source).n;const li=elem('li',e.reason+' · '+other.text);if(validLink(linksOf(other)))li.append(sourceControl('К сообщению №'+other.messageId,linksOf(other)));list.append(li);}graphDetail.append(list);}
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
    if(edges.some(e=>['decision-outcome','outcome-position','event-tradition','exact-copy'].includes(e.kind)))graphCanvas.append(elem('small','Стрелка: явно связанная запись · пунктир: точное совпадение'));
    // These are view-only, source-backed groups. No checkbox, merging, deletion
    // or attachment is performed from the knowledge graph.
    const conflicts=bounded(data.conflicts,8).filter(c=>typeof c?.current==='string'&&typeof c.proposed==='string'&&validLink({conversationId:c.sourceId,messageId:c.messageId}));
    const duplicates=bounded(data.duplicates,8).filter(d=>validCount(d?.count)&&d.count>=2&&Array.isArray(d.memoryIds)&&d.memoryIds.length>=2);
    if(conflicts.length||duplicates.length){
      const details=elem('details'),caption=elem('summary','Уточнения и совпадения');details.append(caption,elem('p','Предложения не меняют действующие записи. Совпадающие записи не объединяются автоматически.'));
      for(const row of conflicts){const card=elem('article');card.className='ledgerCard ledgerWarning';card.append(elem('strong','Возможное противоречие'),elem('small','Действует'),elem('p',row.current),elem('small','Предложено · не принято'),elem('p',row.proposed),sourceControl('К поправке №'+row.messageId,{conversationId:row.sourceId,messageId:row.messageId}));details.append(card);}
      for(const group of duplicates){const card=elem('article');card.className='ledgerCard';card.append(elem('strong','Точное совпадение · '+group.count+' записи'));
        for(const ident of new Set(group.memoryIds.slice(0,12))){const n=ids.get(ident)?.n;if(!n)continue;const line=elem('small','Версия '+n.version+(n.sourceTitle?' · '+n.sourceTitle:''));card.append(line);if(validLink(linksOf(n)))card.append(sourceControl('К сообщению №'+n.messageId,linksOf(n)));}details.append(card);}
      graphEvidence.append(details);
    }
    graphNotice.textContent=nodes.length+' записей · '+edges.length+' связей'+(data.more?' · показана часть карты':'');
    if(graphSelected && ids.has(graphSelected))select(ids.get(graphSelected).n);else graphSelected=null;
  }
  async function refreshGraph(){
    const ticket=++graphGeneration;
    if(!state || !panel.open || !graph.open)return;
    graphNotice.textContent='Читаю карту на этом компьютере…';
    try{const data=await request('memory-graph');if(ticket!==graphGeneration || !panel.open || !graph.open)return;graphDraw(data);}
    catch(e){if(ticket===graphGeneration){graphCanvas.replaceChildren();graphDetail.replaceChildren();graphEvidence.replaceChildren();graphNotice.textContent=e.message || 'Карта недоступна.';}}
  }
  graph.addEventListener('toggle',()=>{if(!graph.open){++graphGeneration;graphCanvas.replaceChildren();graphDetail.replaceChildren();graphEvidence.replaceChildren();graphSelected=null;}else void refreshGraph();});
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
      sceneLines.textContent=lines.length?'Линии: '+lines.map(l=>l.name+' ('+[states[l.status],typeof l.place==='string'?l.place:'',typeof l.timeOfDay==='string'?l.timeOfDay:''].filter(Boolean).join(' · ')+')').join(' · '):'';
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
  const characterFacets={trait:'Характер',value:'Принципы',habit:'Привычки',preference:'Вкусы',interest:'Интересы',...soulFacetLabels};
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
  function sourceControl(label,source){
    const cid=source?.conversationId||source?.sourceId,mid=source?.messageId||source?.answerId;
    if(typeof cid!=='string'||!Number.isSafeInteger(mid)||mid<=0||typeof window.TenChat?.openSource!=='function')return elem('small',label);
    const link=button(label,()=>void window.TenChat.openSource(cid,mid));link.className='growthSource';link.title='Открыть исходное сообщение';return link;
  }
  function growthCard(label,summary,detail,sources){
    const card=elem('article');card.className='ledgerCard';
    if(typeof label==='string')card.append(elem('strong',label));
    if(typeof summary==='string'&&summary)card.append(elem('small',summary));
    if(typeof detail==='string'&&detail)card.append(elem('p',detail));
    const ids=evidenceIds(sources);if(ids){card.append(elem('small',ids));const ref=bounded(sources,8).find(r=>typeof (r?.conversationId||r?.sourceId)==='string'&&Number.isSafeInteger(r?.messageId||r?.answerId));if(ref)card.append(sourceControl('К сообщению №'+(ref.messageId||ref.answerId),ref));}
    return card;
  }
  function growthSection(key,label){
    const folded=preserveGrowth(elem('details'),key);folded.className='growthDetails';folded.append(elem('summary',label));return folded;
  }
  const growthSvg=(tag,attrs={})=>{
    const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n;
  };
  // Actual counts on a common zero-based scale, never a target or level.
  function growthBar(a,b,max){
    const g=growthSvg('svg',{viewBox:'0 0 160 6',preserveAspectRatio:'none','aria-hidden':'true',class:'growthBar'});
    const scale=160/Math.max(1,max);
    g.append(growthSvg('rect',{width:160,height:6,rx:2,class:'growthTrack'}));
    if(a)g.append(growthSvg('rect',{width:a*scale,height:6,rx:1,class:'growthConfirmed'}));
    if(b)g.append(growthSvg('rect',{x:a*scale,width:b*scale,height:6,rx:1,class:'growthPending'}));
    return g;
  }
  const growthMetrics={turns:'Обмены',applications:'Применения',success:'Помогло',failure:'Не помогло',liked:'Понравилось',disliked:'Не понравилось'};
  let shownModel='',shownDays=7,shownSeries='outcomes',chartSelection=new Map(),restoreGrowthFocus='';
  const datePattern=/^\d{4}-\d{2}-\d{2}$/;
  function localChart(p,host){
    if(!Array.isArray(p.series)||!p.series.length||!datePattern.test(p.currentFrom)||!datePattern.test(p.through))return;
    const start=Date.parse(p.currentFrom+'T00:00:00Z'),end=Date.parse(p.through+'T00:00:00Z'),ms=86400000;
    if(!Number.isFinite(start)||end-start!==(p.days-1)*ms)return;
    const actual=new Map(bounded(p.series,30).filter(r=>r&&datePattern.test(r.day)&&r.day>=p.currentFrom&&r.day<=p.through).map(r=>[r.day,r]));
    const days=Array.from({length:p.days},(_,i)=>new Date(start+i*ms).toISOString().slice(0,10));
    const box=elem('div');box.className='growthPlotBox';const picker=elem('select');picker.setAttribute('aria-label','Показатель графика');
    for(const [v,t] of [['outcomes','Результаты советов'],['applications','Применения уроков'],['turns','Обмены'],['ratings','Оценки ответов']])picker.append(new Option(t,v));
    picker.value=shownSeries;
    const legend=elem('small'),plot=elem('div'),detail=elem('div');detail.className='growthPoint';detail.setAttribute('aria-live','polite');
    box.append(picker,legend,plot,detail);host.append(box);
    function paint(){
      const fields=picker.value==='outcomes'?['success','failure']:picker.value==='ratings'?['liked','disliked']:[picker.value];
      const peak=Math.max(0,...days.flatMap(day=>fields.map(k=>validCount(actual.get(day)?.[k])?actual.get(day)[k]:0)));
      const svg=growthSvg('svg',{viewBox:'0 0 300 65',preserveAspectRatio:'none',tabindex:0,role:'slider',
        'aria-label':'День графика: выберите точку или используйте стрелки','aria-valuemin':1,'aria-valuemax':days.length,class:'growthPlot'});
      const step=300/days.length,bar=Math.min(11,step*.73/fields.length);
      svg.append(growthSvg('line',{x1:0,x2:300,y1:59,y2:59,class:'growthAxis'}));
      days.forEach((day,i)=>fields.forEach((k,j)=>{
        const value=actual.get(day)?.[k];if(!validCount(value)||!value)return;
        const h=48*value/peak,x=(i+.5)*step+(j-fields.length/2)*bar;
        svg.append(growthSvg('rect',{x:x+.3,y:59-h,width:Math.max(.5,bar-.7),height:h,rx:1,
          class:j?'growthSeriesB':'growthSeriesA'}));
      }));
      const key=p.model+'|'+p.days+'|'+picker.value;const last=chartSelection.get(key);let index=last?days.indexOf(last):-1;const wasOpen=index>=0;if(index<0)index=days.findLastIndex(d=>actual.has(d));if(index<0)index=days.length-1;
      const cursor=growthSvg('line',{y1:2,y2:63,class:'growthCursor'});svg.append(cursor);
      const pick=(which,open=false)=>{
        index=Math.max(0,Math.min(days.length-1,which));const day=days[index],r=actual.get(day);
        const x=(index+.5)*step;cursor.setAttribute('x1',x);cursor.setAttribute('x2',x);
        const summary=r?fields.map(k=>growthMetrics[k]+': '+(validCount(r[k])?r[k]:'нет данных')).join(' · '):'Нет записей в выборке';
        svg.setAttribute('aria-valuenow',String(index+1));svg.setAttribute('aria-valuetext',day+' · '+summary);
        cursor.setAttribute('visibility',open?'visible':'hidden');
        detail.replaceChildren();
        if(!open)return;
        chartSelection.set(key,day);if(chartSelection.size>64)chartSelection.delete(chartSelection.keys().next().value);
        detail.append(elem('strong',day+' · UTC'),elem('p',summary));
        const refs=bounded(r?.sources,16).filter(src=>fields.includes(src?.metric)&&Number.isSafeInteger(src.messageId)&&src.messageId>0);
        for(const ref of refs){
          detail.append(sourceControl(growthMetrics[ref.metric]+': сообщение №'+ref.messageId+
            (Number.isSafeInteger(ref.answerId)&&ref.answerId>0&&ref.answerId!==ref.messageId?' · ответ №'+ref.answerId:''),ref));
        }
        if(r?.moreSources&&refs.length)detail.append(elem('small','Показаны примеры источников.'));
        if(!refs.length)detail.append(elem('small','Для выбранного показателя нет доступного источника в этом срезе.'));
      };
      pick(index,wasOpen);svg.addEventListener('click',e=>{const rect=svg.getBoundingClientRect();
        pick(e.detail===0?index:Math.floor((e.clientX-rect.left)*days.length/Math.max(1,rect.width)),true);
      });
      svg.addEventListener('keydown',e=>{const keys={ArrowLeft:index-1,ArrowRight:index+1,ArrowDown:index-1,ArrowUp:index+1,Home:0,End:days.length-1,Enter:index,' ':index};
        if(!Object.hasOwn(keys,e.key))return;e.preventDefault();pick(keys[e.key],true);
      });
      legend.textContent=(fields.length===2?growthMetrics[fields[0]]+' слева · '+growthMetrics[fields[1]]+' справа':growthMetrics[fields[0]])+
        (peak?' · шкала 0–'+peak:' · нет событий на графике');
      const axis=elem('div');axis.className='growthDates';axis.append(elem('span',p.currentFrom.slice(5)),elem('span',p.through.slice(5)+' UTC'));
      plot.replaceChildren(svg,axis,elem('small','Выбери день на графике, чтобы увидеть основания.'));
    }
    picker.onchange=()=>{shownSeries=picker.value;paint();};paint();
  }
  function growthPeriods(rows,period,counts){
    const models=[...new Set(rows.map(r=>r.model))];
    if(!models.length)return;
    const controls=elem('div');controls.className='growthPlotControls';
    const model=elem('select'),days=elem('select'),card=elem('article');card.className='ledgerCard growthPeriod';
    model.setAttribute('aria-label','Модель графика');days.setAttribute('aria-label','Период графика');
    models.forEach(m=>model.append(new Option(m,m)));model.value=models.includes(shownModel)?shownModel:models[0];
    controls.append(model,days);period.append(controls,card);
    function show(){
      const r=rows.find(p=>p.days===Number(days.value)&&p.model===model.value);if(!r)return;
      shownDays=r.days;shownModel=r.model;card.replaceChildren(elem('strong',r.model+' · '+r.days+' дней'));
      if(typeof r.currentFrom==='string'&&typeof r.through==='string')card.append(elem('small',r.currentFrom+' — '+r.through));
      localChart(r,card);card.append(elem('p','Сейчас: '+counts(r.current)),elem('p','Предыдущий период: '+counts(r.previous)));
    }
    function periods(){
      const choices=[...new Set(rows.filter(r=>r.model===model.value).map(r=>r.days))].sort((a,b)=>a-b);
      days.replaceChildren(...choices.map(d=>new Option(d+' дней',String(d))));
      days.value=String(choices.includes(shownDays)?shownDays:choices[0]);
      model.hidden=models.length<2;days.hidden=choices.length<2;controls.hidden=model.hidden&&days.hidden;show();
    }
    model.onchange=periods;days.onchange=show;periods();
  }
  function drawGrowthProfile(profile,target){
    if(!profile||!Array.isArray(profile.facets))return;
    const folded=growthSection('profile','Характер, понимание и связи');
    const confidence={confirmed:'Есть подтверждённый источник',proposed:'Есть предложение, не принятое правило',none:'Пока нет подтверждения'};
    const facets=bounded(profile.facets,15).filter(r=>typeof r?.label==='string'&&validCount(r.confirmed)&&validCount(r.pending)&&Number.isSafeInteger(r.confirmed+r.pending));
    const max=Math.max(1,...facets.map(r=>r.confirmed+r.pending));
    for(const row of facets){
      const card=growthCard(row.label,'Подтверждено: '+row.confirmed+' · предложено: '+row.pending+(confidence[row.confidence]?' · '+confidence[row.confidence]:''),row.note,row.sources);
      card.classList.add('growthFacet');card.insertBefore(growthBar(row.confirmed,row.pending,max),card.children[1]);folded.append(card);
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
  // A read-only opening spread inside the existing tree. Never turn evidence counts into levels.
  function drawSoulJournal(journal,host){
    if(!journal||!Array.isArray(journal.chronicle)||!Array.isArray(journal.milestones))return;
    const spread=growthSection('soul-journal','Дневник души');spread.classList.add('soulJournal');
    const refsOf=row=>{
      const refs=new Map();
      for(const src of bounded(row?.sources,8)){
        if(typeof src?.conversationId==='string'&&src.conversationId&&Number.isSafeInteger(src.messageId)&&src.messageId>0)
          refs.set(src.conversationId+':'+src.messageId,src);
      }
      return [...refs.values()];
    };
    const field=(title,text,refs=[],meta='')=>{
      const item=elem('li');item.append(elem('strong',title));
      if(meta)item.append(elem('small',meta));
      if(text)item.append(elem('p',text));
      if(refs.length){
        const links=elem('div');links.className='soulSources';
        for(const ref of refs)links.append(sourceControl('Источник №'+ref.messageId,ref));
        item.append(links);
      }
      return item;
    };
    const page=(name,rows,empty)=>{
      const section=elem('section');section.append(elem('h4',name));
      if(rows.length){const list=elem('ul');for(const row of rows)list.append(row);section.append(list);}
      else section.append(elem('small',empty));
      spread.append(section);
    };
    const canon=journal.canon;
    if(canon&&typeof canon.label==='string'&&typeof canon.detail==='string'){
      const conflict=canon.state==='conflict';
      page('Основа образа',[field(canon.label,canon.detail,conflict?refsOf(canon):[],
        conflict?'Предложение не принято':'Постоянный канон')]);
    }
    const marks=[];
    for(const row of bounded(journal.milestones,6)){
      const refs=refsOf(row);
      if(refs.length&&typeof row.label==='string'&&typeof row.state==='string'&&typeof row.detail==='string')
        marks.push(field(row.label,row.detail,refs,row.state));
    }
    page('Что меняется',marks,'Пока нет подтверждённых перемен.');
    // Read-only stages: a later accepted application is distinct from an outcome.
    // No synthetic score, timestamps or claims of inner feeling.
    if(Array.isArray(journal.practiceChecks)){
      const branches=[];
      const statuses=new Set(['pending','applied','reviewed']);
      for(const row of bounded(journal.practiceChecks,6)){
        const refs=refsOf(row);
        if(!refs.length||!statuses.has(row?.status)||typeof row.label!=='string'||
            typeof row.state!=='string'||typeof row.detail!=='string')continue;
        const branch=elem('li');branch.className='soulPath';branch.dataset.state=row.status;
        const header=elem('div');header.className='soulPathHeader';
        header.append(elem('strong',row.label),elem('span',row.state));
        branch.append(header,elem('p',row.detail));
        const trail=elem('ol');trail.className='soulPathTrail';
        const distinct=new Set();
        for(const step of bounded(row.steps,8)){
          const ref=step?.source;
          if(typeof step?.label!=='string'||typeof step.text!=='string'||
              typeof ref?.conversationId!=='string'||!Number.isSafeInteger(ref.messageId)||ref.messageId<=0||
              !refs.some(r=>r.conversationId===ref.conversationId&&r.messageId===ref.messageId))continue;
          const key=ref.conversationId+':'+ref.messageId+':'+step.label;
          if(distinct.has(key))continue;distinct.add(key);
          const point=elem('li');point.append(elem('strong',step.label),elem('p',step.text),
            sourceControl('К сообщению №'+ref.messageId,ref));trail.append(point);
        }
        if(!trail.childElementCount)continue;
        branch.append(trail);branches.push(branch);
      }
      page('Путь становления',branches,'Пока нет принятых изменений. Подтверди наблюдение в «Опыте», затем опиши следующий сопоставимый выбор королевы.');
    }
    const lines=[];
    for(const row of bounded(journal.chronicle,10)){
      const refs=refsOf(row);
      if(!refs.length||typeof row.label!=='string'||typeof row.text!=='string')continue;
      const date=typeof row.when==='string'?new Date(row.when):null;
      lines.push(field(row.label,row.text,refs,date&&Number.isFinite(date.valueOf())?date.toLocaleDateString('ru-RU'):''));
    }
    page('Хроника',lines,'Принятые сцены и решения появятся здесь со ссылкой на переписку.');
    host.append(spread);
  }
  function drawPersonalDevelopment(data,target){
    if(!data)return;
    const groups=[
      ['reflections','Дневник размышлений'],['diary','Летопись перемен'],['habits','Привычки из подтверждённых поправок'],
      ['comparisons','Прежнее и новое решение'],['arcs','Долгий путь королевы'],
      ['traditions','Традиции из совместных сцен'],['paths','Опыт, который меняет характер']
    ];
    for(const [key,title] of groups){
      const rows=bounded(data[key],12).filter(r=>typeof r?.label==='string'&&
        bounded(r.sources,8).some(ref=>typeof ref?.conversationId==='string'&&Number.isSafeInteger(ref?.messageId)&&ref.messageId>0));
      if(!rows.length)continue;
      const group=elem('div');group.className='soulGroup';group.dataset.development=key;
      group.append(elem('strong',title),elem('small','Только подтверждённые записи с основаниями.'));
      for(const row of rows){
        const card=growthCard(row.label,'',typeof row.detail==='string'?row.detail:'');
        if(key==='reflections'&&typeof row.text==='string'){const reflection=elem('blockquote',row.text);reflection.className='soulWriting';card.append(reflection);}
        if(typeof row.before==='string'&&typeof row.after==='string'){
          const compare=elem('dl');compare.className='decisionFields';
          for(const [label,value] of [['Было',row.before],['Стало',row.after]])compare.append(elem('dt',label),elem('dd',value));
          card.append(compare);
        }
        if(typeof row.reason==='string'&&row.reason.trim()){
          const why=elem('dl');why.className='decisionFields';why.append(elem('dt',key==='reflections'?'Основание':'Почему изменилась'),elem('dd',row.reason));card.append(why);
        }
        const chain=Array.isArray(row.steps)?row.steps:row.stages;
        if(Array.isArray(chain)){
          const stages=elem('ol');stages.className='soulArcStages';
          for(const stage of bounded(chain,8)){
            if(typeof stage?.label!=='string'||typeof stage.text!=='string')continue;
            if(key==='paths'&&(typeof stage.source?.conversationId!=='string'||!Number.isSafeInteger(stage.source?.messageId)||stage.source.messageId<=0))continue;
            const item=elem('li');item.append(elem('strong',stage.label),elem('p',stage.text));
            if(Number.isSafeInteger(stage.source?.messageId)&&stage.source.messageId>0)
              item.append(sourceControl('К сообщению №'+stage.source.messageId,stage.source));
            stages.append(item);
          }
          if(stages.childElementCount)card.append(stages);
        }
        const refs=elem('div');refs.className='soulSources';const seen=new Set();
        for(const ref of bounded(row.sources,8)){
          if(typeof ref?.conversationId!=='string'||!Number.isSafeInteger(ref.messageId)||ref.messageId<=0)continue;
          const id=ref.conversationId+':'+ref.messageId;if(seen.has(id))continue;seen.add(id);
          refs.append(sourceControl('Источник №'+ref.messageId,ref));
        }
        if(refs.childElementCount)card.append(refs);
        group.append(card);
      }
      target.append(group);
    }
    for(const row of bounded(data.canonWarnings,4)){
      if(typeof row?.label!=='string'||typeof row.detail!=='string'||!row.sources?.length)continue;
      const card=growthCard(row.label,'Предложение не принято',row.detail,row.sources);
      card.classList.add('ledgerWarning');target.append(card);
    }
    if(data.limited===true)target.append(elem('small','Показана часть подтверждённых перемен и их оснований.'));
  }
  function drawBiography(profile,target){
    const bio=profile?.biography,compass=profile?.compass;
    if(!Array.isArray(bio?.entries)&&!Array.isArray(compass)&&!profile?.development?.soulJournal)return;
    const folded=growthSection('soul','Душа · внутренний мир');
    folded.append(elem('p','Художественная личность Тэнмиюки. Основу образа, принятый канон и предложения не смешиваем с фактами о реальном мире.'));
    drawSoulJournal(profile?.development?.soulJournal,folded);
    if(Array.isArray(compass)&&compass.length){
      const base=elem('div');base.className='ledgerCard';base.append(elem('strong','Опора характера'),elem('small','Заданные принципы образа, не воспоминания.'));
      for(const row of bounded(compass,10))if(typeof row?.label==='string'&&typeof row.text==='string'){
        base.append(elem('small',row.label),elem('p',row.text));
      }
      folded.append(base);
    }
    const sections=[['Королева при дворе и наедине',['public-private','pride-choice','court-tastes','shy-pride']],['Отношения в художественной истории',['trust-episode','care-action','shared-episode','reconciliation','story-language']],['Письма, дневники и вещи',['story-writing','object-memory']],['Кодекс и внутренний мир',['value','honor-code','power-cost','tail-symbolism','inner-conflict']],['Нераскрытые и раскрытые тайны',['past-mystery']],['Жизнь и становление',['biography','childhood','coming-of-age','formative','milestone']],
      ['Мечты и убеждения',['dream','aspiration','belief','revealed-trait']],
      ['То, что ей дорого',['interest','tradition','favorite-place','favorite-music','favorite-book','favorite-activity','symbol','association','cherished-memory']],
      ['Размышления и решения',['reflection','lesson','decision','decision-outcome']]];
    const entries=bounded(bio?.entries,64).filter(x=>x?.status==='confirmed'&&typeof x.text==='string'&&typeof x.facet==='string'&&Object.hasOwn(soulFacetLabels,x.facet)&&Number.isSafeInteger(x.messageId)&&x.messageId>0&&Number.isSafeInteger(x.version)&&x.version>0);
    const stages={'childhood':'Детство','youth':'Юность','before-coronation':'Перед коронацией','after-coronation':'После коронации'};
    for(const [name,keys] of sections){
      const rows=entries.filter(x=>keys.includes(x.facet));
      if(!rows.length)continue;
      const group=elem('div');group.className='soulGroup';group.append(elem('strong',name));
      if(name==='Жизнь и становление'){
        group.append(elem('small','Вехи по названному автором этапу жизни; без выдуманных дат.'));
        const rank=x=>Object.hasOwn(stages,x.lifeStage)?Object.keys(stages).indexOf(x.lifeStage):4;
        rows.sort((a,b)=>rank(a)-rank(b)||a.messageId-b.messageId);
      }
      for(const row of rows){
        const stamp=typeof row.observedAt==='string'?new Date(row.observedAt):null;
        const when=stamp&&Number.isFinite(stamp.valueOf())?'Запись '+stamp.toLocaleDateString('ru-RU')+' · ':'';
        const stage=Object.hasOwn(stages,row.lifeStage)?stages[row.lifeStage]+' · ':'';
        const writing=row.facet==='story-writing'&&['letter','diary'].includes(row.writing?.kind)&&typeof row.writing.body==='string';
        const validText=v=>typeof v==='string'&&v.trim().length>0;
        const values=row.worldview, dilemma=row.dilemma, progress=row.aspirationProgress, interest=row.interestState;
        const goodValues=row.facet==='value'&&validText(values?.context)&&Array.isArray(values.priorities)&&
          values.priorities.length>=2&&values.priorities.length<=5&&values.priorities.every(validText);
        const goodDilemma=row.facet==='inner-conflict'&&[dilemma?.situation,dilemma?.choice,dilemma?.cost].every(validText)&&
          Array.isArray(dilemma.alternatives)&&dilemma.alternatives.length>=2&&dilemma.alternatives.length<=4&&dilemma.alternatives.every(validText);
        const goodProgress=row.facet==='aspiration'&&[progress?.goal,progress?.label].every(validText);
        const goodInterest=row.facet==='interest'&&validText(interest?.subject)&&['current','past'].includes(interest?.status);
        const card=growthCard(writing?(row.writing.kind==='letter'?'Письмо':'Дневник'):soulFacetLabels[row.facet],
          stage+when+'Принято · версия '+row.version,writing||goodValues||goodDilemma||goodProgress||goodInterest?'':row.text,[row]);
        if(goodValues){
          const ranking=elem('ol');ranking.className='soulValueOrder';
          for(const value of values.priorities)ranking.append(elem('li',value));
          card.append(elem('small',values.context+' · приоритеты по замыслу автора'),ranking);
        }
        if(goodDilemma){
          const dl=elem('dl');dl.className='decisionFields';
          for(const [label,value] of [['Ситуация',dilemma.situation],['Варианты',dilemma.alternatives.join(' / ')],['Выбор',dilemma.choice],['Цена решения',dilemma.cost]])
            dl.append(elem('dt',label),elem('dd',value));
          card.append(dl);
        }
        if(goodProgress){
          const goal=elem('div');goal.className='soulGoal';goal.append(elem('strong',progress.goal),elem('small',progress.label));
          card.append(goal);
        }
        if(goodInterest){
          const topic=elem('div');topic.className='soulGoal';topic.append(elem('strong',interest.subject),
            elem('small',interest.status==='current'?'Текущий интерес':'Бывший интерес'));
          card.append(topic);
        }
        const practice=row.characterPractice;
        if(practice&&['opinion','habit','lesson'].includes(practice.kind)&&
          [practice.before,practice.after,practice.because].every(v=>typeof v==='string'&&v.trim())){
          const dl=elem('dl');dl.className='decisionFields';
          for(const [key,label] of [['before','Прежде'],['after','Теперь'],['because','Причина со слов автора']])
            dl.append(elem('dt',label),elem('dd',practice[key]));
          card.append(dl);
        }
        if(writing){const page=elem('blockquote',row.writing.body);page.className='soulWriting';card.append(page);}
        if(row.episode?.previousSource&&Number.isSafeInteger(row.episode.previousSource.messageId)&&row.episode.previousSource.messageId>0)
          card.append(sourceControl('Ранее подтверждённый эпизод · №'+row.episode.previousSource.messageId,row.episode.previousSource));

        if(row.facet==='past-mystery'&&typeof row.mystery?.thread==='string'){
          const phases={question:'Вопрос открыт',clue:'Подтверждённая подсказка',revelation:'Раскрыто автором'};
          if(Object.hasOwn(phases,row.mystery.stage)){
            const mark=elem('small',row.mystery.thread+' · '+phases[row.mystery.stage]);
            mark.className='soulMysteryPhase';card.append(mark);
          }
        }

        if(row.facet==='cherished-memory'&&Number.isSafeInteger(row.sceneSource?.messageId)&&row.sceneSource.messageId>0)
          card.append(sourceControl('Ранее принятая сцена · сообщение №'+row.sceneSource.messageId,row.sceneSource));
        if(['decision','decision-outcome'].includes(row.facet)&&typeof row.decision?.choice==='string'){
          const dl=elem('dl');dl.className='decisionFields';
          for(const [key,label] of [['choice','Поступок'],['reason','Причина'],['outcome','Последствие'],['revision','Пересмотр']]){
            if(typeof row.decision[key]==='string'&&row.decision[key])dl.append(elem('dt',label),elem('dd',row.decision[key]));
          }
          card.append(dl);
        }
        group.append(card);
      }
      folded.append(group);
    }
    if(!entries.length)folded.append(elem('small','Подтверждённая биография пока пуста. События и черты героини появятся здесь после принятия их из обычной переписки.'));
    if(bio?.limited===true)folded.append(elem('small','Показана ограниченная выборка текущего канона.'));
    drawPersonalDevelopment(profile?.development,folded);
    target.append(folded);
  }
  function drawGrowthTimeline(data,target,assessment){
    if(!data||!Array.isArray(data.periods))return;
    const period=growthSection('periods','Рост за неделю и месяц');
    period.append(elem('p','Сопоставляются равные периоды UTC и одна модель. Числа отражают объём наблюдений, не уровень интеллекта.'));
    const counts=row=>['turns','applications','success','failure','liked','disliked'].every(k=>validCount(row?.[k]))?
      'обменов '+row.turns+' · применений '+row.applications+' · помогло '+row.success+' · не помогло '+row.failure+' · нравится '+row.liked+' · не нравится '+row.disliked:'Нет измерения';
    growthPeriods(data.periods.filter(r=>[7,30].includes(r?.days)&&typeof r.model==='string'),period,counts);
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
      const entry=growthCard(kinds[row.kind]+': '+row.label,[row.when,row.model].filter(x=>typeof x==='string').join(' · '),'',[row]);
      if(row.kind==='reported_success'||row.kind==='reported_failure')entry.dataset.outcome=row.kind;
      history.append(entry);
    }
    if(!data.history?.length)history.append(elem('small','Пока нет событий, подтверждённых источниками.'));
    const steps=Array.isArray(assessment?.nextSteps)?assessment.nextSteps:data.nextSteps;
    for(const row of bounded(steps,8)){
      if(typeof row?.label!=='string')continue;
      history.append(growthCard('Следующий шаг',row.model,row.label,row.sources||[row]));
      if(typeof row.reason==='string')history.lastElementChild.append(elem('small',row.reason));
    }
    if(!steps?.length)history.append(elem('small','Нет обоснованных предложений для пересмотра.'));
    if(Object.entries(data.limits||{}).some(([k,v])=>k.startsWith('more')&&v===true))history.append(elem('small','Показана часть локальных наблюдений; ранние записи могут не входить в сводку.'));
    target.append(history);
  }
  function drawLessonLab(data,target){
    if(!data||!Array.isArray(data.comparisons)||!Array.isArray(data.controls))return;
    const folded=growthSection('lesson-lab','Сопоставимый опыт · до и после');
    folded.append(elem('p','Сопоставляются одно и то же конкретное задание, модель и диалог. Это наблюдение о результате, не оценка интеллекта или доказательство переобучения.'));
    const statuses={positive_shift:'Наблюдается улучшение',negative_shift:'Наблюдается ухудшение',mixed:'Смешанные результаты',unchanged:'Разницы не видно',insufficient:'Недостаточно данных'};
    const metrics={reported_outcome:'Сообщение о результате',question_limit:'Ограничение числа вопросов'};
    const counts=(s,metric)=>['positive','negative','unknown'].every(k=>validCount(s?.[k]))?((metric==='question_limit'?'выполнено ':'помогло ')+s.positive+' · '+(metric==='question_limit'?'нарушено ':'не помогло ')+s.negative+' · неизвестно '+s.unknown):'Нет сопоставимых данных';
    const showRefs=(node,refs)=>{const container=elem('div');container.className='soulSources';const seen=new Set();for(const ref of bounded(refs,6)){if(typeof ref?.conversationId!=='string'||!Number.isSafeInteger(ref.messageId)||ref.messageId<=0)continue;const key=ref.conversationId+':'+ref.messageId;if(seen.has(key))continue;seen.add(key);container.append(sourceControl('Источник №'+ref.messageId,ref));}if(container.childElementCount)node.append(container);};
    for(const row of bounded(data.comparisons,12)){
      if(typeof row?.label!=='string'||typeof row.model!=='string'||!Object.hasOwn(statuses,row.status)||!Object.hasOwn(metrics,row.metric))continue;
      const card=growthCard(row.label,statuses[row.status]+' · '+metrics[row.metric],row.model+(Number.isInteger(row.version)?' · версия '+row.version:''));
      if(row.status==='negative_shift'||row.status==='mixed')card.classList.add('ledgerWarning');
      const before=elem('div');before.className='labComparison';before.append(elem('strong','До'),elem('small',counts(row.before,row.metric)));showRefs(before,row.sources?.before);
      const after=elem('div');after.className='labComparison';after.append(elem('strong','После'),elem('small',counts(row.after,row.metric)));showRefs(after,row.sources?.after);
      card.append(before,after);
      for(const issue of bounded(row.issues,4)){if(typeof issue?.label!=='string')continue;const warning=elem('p',issue.label);warning.className='ledgerWarning';card.append(warning);showRefs(card,issue.sources);}
      folded.append(card);
    }
    if(!data.comparisons.length)folded.append(elem('small','Пока нет одинаковых заданий с проверяемыми результатами.'));
    if(data.controls.length){const control=elem('details');control.append(elem('summary','Дополнительные контрольные диалоги'),elem('p','Локальные синтетические сценарии; живые ответы модели здесь не проверяются.'));
      for(const item of bounded(data.controls,24)){if(typeof item?.label!=='string'||typeof item.passed!=='boolean')continue;const card=growthCard(item.label,item.passed?'Проверка прошла':'Не пройдена',item.detail);if(!item.passed)card.classList.add('ledgerWarning');control.append(card);}folded.append(control);}
    if(data.limited===true)folded.append(elem('small','Показана ограниченная выборка наблюдений.'));
    target.append(folded);
  }
  function drawModelComparison(data,target){
    if(!data||data.scope!=='local_observations'||!Array.isArray(data.groups)||!Array.isArray(data.retries)||!Array.isArray(data.controls))return;
    const folded=growthSection('model-comparison','Сравнение моделей · одинаковые задачи');
    folded.append(elem('p','Только уже сохранённые отдельные ответы с одинаковой задачей и подтверждённо одинаковой исходной подготовкой. Не общий рейтинг моделей. Никаких дополнительных генераций.'));
    const states={insufficient:'Недостаточно данных',mixed:'Наблюдались разные результаты',observed:'Есть явные наблюдения'};
    const refs=(node,list)=>{const container=elem('div');container.className='soulSources';const seen=new Set();for(const r of bounded(list,6)){if(typeof r?.conversationId!=='string'||!Number.isSafeInteger(r.messageId)||r.messageId<=0)continue;const key=r.conversationId+':'+r.messageId;if(seen.has(key))continue;seen.add(key);container.append(sourceControl('Источник №'+r.messageId,r));if(Number.isSafeInteger(r.ratingMessageId)&&r.ratingMessageId>0&&r.ratingMessageId!==r.messageId){const ratingKey=r.conversationId+':'+r.ratingMessageId;if(!seen.has(ratingKey)){seen.add(ratingKey);container.append(sourceControl('Оценка №'+r.ratingMessageId,{conversationId:r.conversationId,messageId:r.ratingMessageId}));}}}if(container.childElementCount)node.append(container);};
    let groups=0;
    for(const group of bounded(data.groups,12)){
      if(group?.sameTask!==true||!Object.hasOwn(states,group.status)||!Array.isArray(group.models)||group.models.length<1)continue;
      const card=growthCard((group.models.length>1?'Одинаковое задание ':'Задание без пары ')+(++groups),states[group.status],'');
      if(group.status==='mixed')card.classList.add('ledgerWarning');
      for(const row of bounded(group.models,12)){
        if(typeof row?.model!=='string'||!['success','failure','unknown','liked','disliked'].every(k=>validCount(row[k])))continue;
        const block=elem('div');block.className='modelComparisonRow';
        block.append(elem('strong',row.model),elem('small','Со слов автора: помогло '+row.success+' · не помогло '+row.failure+' · неизвестно '+row.unknown),elem('small','Отдельно оценки: понравилось '+row.liked+' · не понравилось '+row.disliked));refs(block,row.sources);card.append(block);
      }
      folded.append(card);
    }
    if(!groups)folded.append(elem('small','Пока нет сопоставимых сохранённых ответов. Старые ответы без подтверждения одинаковых условий не учитываются.'));
    const retryStatus={reported_success:'Со слов автора: новый подход помог',reported_failure:'Со слов автора: снова не помогло',unknown:'Новый результат не подтверждён'};
    if(data.retries.length){const section=elem('div');section.className='soulGroup';section.append(elem('strong','Повтор задачи после неудачи'),elem('small','Сходство задачи не доказывает, что изменение ответа было причиной результата.'));
      for(const row of bounded(data.retries,8)){
        if(typeof row?.label!=='string'||typeof row.model!=='string'||!Object.hasOwn(retryStatus,row.status))continue;
        const card=growthCard(row.label,retryStatus[row.status],row.model+(row.changedAnswer===true?' · текст ответа изменён':row.changedAnswer===false?' · тот же текст ответа':''));
        for(const [label,ref] of [['Исходная попытка',row.from],['Следующая попытка',row.to]]){if(typeof ref?.conversationId==='string'&&Number.isSafeInteger(ref.messageId)&&ref.messageId>0)card.append(sourceControl(label+' · №'+ref.messageId,ref));}section.append(card);
      }folded.append(section);
    }
    if(data.controls.length){const controls=elem('details');controls.append(elem('summary','Проверки сопоставимости'),elem('p','Синтетические проверки локальных правил, не испытание живой модели.'));
      for(const row of bounded(data.controls,24)){if(typeof row?.label!=='string'||typeof row.passed!=='boolean')continue;const card=growthCard(row.label,row.passed?'Проверка прошла':'Не пройдена',row.detail);if(!row.passed)card.classList.add('ledgerWarning');controls.append(card);}folded.append(controls);}
    if(data.limited===true)folded.append(elem('small','Показана ограниченная выборка.'));
    target.append(folded);
  }
  // Evidence-backed reasoning tree: counts of locally observed checks, not ability scores.
  function drawMind(data,health,transfer,target){
    if(!Array.isArray(data?.categories)&&!health?.counts&&!Array.isArray(transfer?.groups))return;
    const folded=growthSection('mind','Разум · опыт и логика');folded.classList.add('mindTree');
    folded.append(elem('p','Только сохранённые наблюдения. Проверка, приложенная к ответу, не доказывает правильность ответа или рост интеллекта.'));
    const references=(node,list)=>{
      const box=elem('div');box.className='soulSources';const seen=new Set();
      for(const r of bounded(list,8)){
        if(typeof r?.conversationId!=='string'||!Number.isSafeInteger(r.messageId)||r.messageId<=0)continue;
        const id=r.conversationId+':'+r.messageId;if(seen.has(id))continue;seen.add(id);
        box.append(sourceControl((typeof r.label==='string'?r.label:'Источник')+' №'+r.messageId,r));
      }
      if(box.childElementCount)node.append(box);
    };
    if(Array.isArray(data?.categories)){
      const crown=elem('div','Локальная сверка');crown.className='mindCrown';
      const branches=elem('div');branches.className='mindBranches';
      for(const row of bounded(data.categories,8)){
        if(typeof row?.label!=='string'||!validCount(row.observed)||!validCount(row.reported)||row.reported>row.observed)continue;
        const branch=elem('article');branch.className='mindBranch';
        branch.append(elem('strong',row.label),elem('span',String(row.observed)),elem('small',row.observed?'Сохранённых применений · отзывов о результате '+row.reported:'Пока нет наблюдений'));
        branches.append(branch);
      }
      if(branches.childElementCount)folded.append(crown,branches);
      const heading=elem('h4','История применения');folded.append(heading);
      const outcome={reported_success:'Автор сообщил: помогло',reported_failure:'Автор сообщил: не помогло',unknown:'Итог ответа не подтверждён'};
      for(const row of bounded(data.history,12)){
        if(typeof row?.label!=='string'||typeof row.model!=='string'||!Object.hasOwn(outcome,row.outcome))continue;
        const date=typeof row.when==='string'?new Date(row.when):null;
        const meta=(date&&Number.isFinite(date.valueOf())?date.toLocaleDateString('ru-RU')+' · ':'')+row.model;
        const card=growthCard(row.label,outcome[row.outcome],meta);references(card,row.sources);folded.append(card);
      }
      if(!data.history?.length)folded.append(elem('small','Наблюдения появятся после обычных ответов с локальной сверкой, без дополнительных генераций.'));
      if(data.limited===true)folded.append(elem('small','Показана ограниченная выборка недавних проверок.'));
    }
    if(health?.counts){
      const section=elem('section');section.className='mindHealth';
      section.append(elem('h4','Актуальность памяти'),elem('small','Дата оценки: '+(typeof health.asOf==='string'?health.asOf:'не указана')+' · давняя запись не обязательно неверна.'));
      const labels={sourceAvailable:'Подтверждённый источник доступен',manual:'Личная запись',sourceUnavailable:'Источник недоступен',sourceLinked:'Есть связанный диалог',revised:'Есть история изменений',expired:'Срок уже истёк',validUntil:'Срок ещё действует',dated:'Датировано без срока',invalidDate:'Неверная дата',undated:'Нет даты',conflictGroups:'Несовпадающие активные записи'};
      const dl=elem('dl');dl.className='mindStats';
      for(const [key,label] of Object.entries(labels)){
        if(!validCount(health.counts[key]))continue;
        dl.append(elem('dt',label),elem('dd',String(health.counts[key])));
      }
      section.append(dl);
      if(health.limited===true)section.append(elem('small','Показана ограниченная выборка текущих записей.'));
      folded.append(section);
    }
    if(Array.isArray(transfer?.groups)){
      const section=elem('section');section.className='mindTransfer';
      section.append(elem('h4','Перенос опыта'),elem('p','Одна текущая версия урока и одна модель. Разные задачи или явно названные условия проверяются по отдельности; сходство не доказывает причинность.'));
      const states={consistent_positive:'Положительные наблюдения в разных пробах',mixed:'Наблюдались разные результаты',consistent_negative:'Повторились отрицательные наблюдения',insufficient:'Недостаточно данных'};
      for(const row of bounded(transfer.groups,8)){
        if(typeof row?.label!=='string'||typeof row.model!=='string'||!Object.hasOwn(states,row.status))continue;
        const form=row.metric==='question_limit';
        const card=growthCard(row.label,states[row.status],row.model+(Number.isSafeInteger(row.version)?' · версия '+row.version:'')+(form?' · проверка формы, не успех задачи':' · результат со слов автора'));
        if(row.ruleSource)references(card,[{...row.ruleSource,label:'Основание урока'}]);
        for(const ctx of bounded(row.contexts,8)){
          if(typeof ctx?.label!=='string'||!['positive','negative','unknown'].every(k=>validCount(ctx[k])))continue;
          const part=elem('div');part.className='mindContext';part.append(elem('strong',ctx.label),elem('small',(form?'Лимит соблюдён: ':'Помогло: ')+ctx.positive+(form?' · нарушен: ':' · не помогло: ')+ctx.negative+' · неизвестно: '+ctx.unknown));
          references(part,ctx.sources);card.append(part);
        }
        if(typeof row.review?.label==='string'){
          const issue=elem('div');issue.className='mindReview';issue.append(elem('strong',row.review.label));references(issue,row.review.sources);card.append(issue);
        }
        section.append(card);
      }
      if(!transfer.groups.length)section.append(elem('small','Пока нет разных подтверждённых проб с одной версией урока.'));
      if(Array.isArray(transfer.controls)&&transfer.controls.length){
        const controls=elem('details');controls.append(elem('summary','Проверка переноса опыта'),elem('small','Синтетические локальные случаи, не тест живой модели.'));
        for(const row of bounded(transfer.controls,16)){
          if(typeof row?.label!=='string'||typeof row.passed!=='boolean')continue;
          controls.append(growthCard(row.label,row.passed?'Проверка прошла':'Не пройдена',row.detail));
        }
        section.append(controls);
      }
      if(transfer.limited===true)section.append(elem('small','Показана ограниченная выборка.'));
      folded.append(section);
    }
    target.append(folded);
  }
  // Map derived from the same local evidence, without another store or model request.
  function drawWisdom(data,target){
    if(data?.scope!=='local_observations'||!Array.isArray(data.skills)||!Array.isArray(data.gaps)||!Array.isArray(data.plan))return;
    const folded=growthSection('wisdom-4','Мудрость · карта навыков');folded.classList.add('wisdomMap');
    folded.append(elem('p','Навыки, пробелы и следующие проверки выведены из текущих источников. Это не баллы интеллекта, не доказательство причинности и не переобучение модели.'));
    const metrics={reported_outcome:'Результат со слов автора',question_limit:'Проверка формы ответа'};
    const states={supported_contexts:'Поддержан в разных условиях',positive:'Положительное наблюдение',negative:'Отрицательное наблюдение',unknown:'Результат неизвестен',consistent_positive:'Устойчивые положительные наблюдения',consistent_negative:'Повторились отрицательные наблюдения',mixed:'Разные результаты',insufficient:'Недостаточно данных',positive_shift:'Наблюдается улучшение',negative_shift:'Наблюдается ухудшение',unchanged:'Разницы не видно',supported:'Поддержан наблюдениями',review:'Требует пересмотра',candidate:'В процессе проверки'};
    const countsOk=s=>['positive','negative','unknown'].every(k=>validCount(s?.[k]));
    const countText=(s,m)=>countsOk(s)?(m==='question_limit'?'Выполнено ':'Помогло ')+s.positive+' · '+(m==='question_limit'?'нарушено ':'не помогло ')+s.negative+' · неизвестно '+s.unknown:'Нет сопоставимых данных';
    const refs=(node,sources)=>{
      const box=elem('div');box.className='soulSources';const seen=new Set();
      for(const src of bounded(sources,8)){
        if(typeof src?.conversationId!=='string')continue;
        const id=src.messageId??src.answerId;
        if(!Number.isSafeInteger(id)||id<=0||seen.has(src.conversationId+':'+id))continue;
        seen.add(src.conversationId+':'+id);box.append(sourceControl('Источник №'+id,{...src,messageId:id}));
      }
      if(box.childElementCount)node.append(box);
    };
    const skills=bounded(data.skills,12).filter(x=>typeof x?.key==='string'&&typeof x.label==='string'&&Object.hasOwn(metrics,x.metric)&&countsOk(x)&&Object.hasOwn(states,x.state));
    const gaps=bounded(data.gaps,12).filter(x=>typeof x?.key==='string'&&typeof x.label==='string'&&typeof x.detail==='string');
    const plan=bounded(data.plan,12).filter(x=>typeof x?.key==='string'&&typeof x.label==='string'&&typeof x.detail==='string');
    const graph=elem('section');graph.className='wisdomGraph';graph.setAttribute('aria-label','Карта наблюдений и следующих проверок');
    const root=elem('div','Путь мудрости');root.className='wisdomRoot';root.append(elem('small','Тэнмиюка · локальная память'));
    const forks=elem('div');forks.className='wisdomForks';
    for(const [label,rows] of [['Навыки',skills],['Пробелы',gaps],['Шаги обучения',plan]]){
      const article=elem('article');article.className='wisdomFork';article.append(elem('strong',label),elem('span',String(rows.length)),elem('small','В этой выборке'));forks.append(article);
    }
    graph.append(root,forks);folded.append(graph);
    const section=(name)=>{const s=elem('section');s.className='wisdomSection';s.append(elem('h4',name));folded.append(s);return s;};
    const skillList=section('Навыки на основании опыта');
    const scale=Math.max(1,...skills.map(r=>r.positive+r.negative+r.unknown));
    for(const row of skills){
      const card=growthCard(row.label,states[row.state],metrics[row.metric]+(typeof row.model==='string'?' · '+row.model:''));
      const chart=growthSvg('svg',{viewBox:'0 0 160 7',preserveAspectRatio:'none','aria-hidden':'true',class:'wisdomEvidence'});
      chart.append(growthSvg('rect',{width:160,height:7,rx:2,class:'growthTrack'}));
      let start=0;
      for(const [key,cls] of [['positive','wisdomPositive'],['negative','wisdomNegative'],['unknown','wisdomUnknown']]){
        const w=160*row[key]/scale;if(w)chart.append(growthSvg('rect',{x:start,width:w,height:7,rx:1,class:cls}));start+=w;
      }
      card.append(chart,elem('small',countText(row,row.metric)));
      if(typeof row.detail==='string')card.append(elem('small',row.detail));
      if(validCount(row.contextsCount))card.append(elem('small','Различимых условий: '+row.contextsCount));
      else if(validCount(row.contexts))card.append(elem('small','Различимых условий: '+row.contexts));
      if(row.ruleSource)refs(card,[row.ruleSource]);
      refs(card,row.sources);
      const detailContexts=Array.isArray(row.contextDetails)?row.contextDetails:row.contexts;
      if(Array.isArray(detailContexts)&&detailContexts.length){
        const contexts=elem('ul');contexts.className='wisdomContexts';
        for(const ctx of bounded(detailContexts,8)){if(typeof ctx?.label!=='string'||!countsOk(ctx))continue;const li=elem('li',ctx.label);li.append(elem('small',countText(ctx,row.metric)));refs(li,ctx.sources);contexts.append(li);}
        if(contexts.childElementCount)card.append(contexts);
      }
      skillList.append(card);
    }
    if(!skills.length)skillList.append(elem('small','Пока нет подтверждённых проб навыков. Для вывода нужны отдельные проверяемые задачи.'));
    const gapList=section('Карта пробелов');
    for(const row of gaps){const card=growthCard(row.label,'Нужно уточнить',row.detail);refs(card,row.sources);gapList.append(card);}
    if(!gaps.length)gapList.append(elem('small','В доступной выборке пробелы не выделены. Это не означает, что все знания проверены.'));
    const planList=section('Учебный план');
    const ordered=elem('ol');ordered.className='wisdomPlan';
    const controls=new Map(bounded(data.controls,40).filter(c=>typeof c?.key==='string'&&typeof c.label==='string'&&typeof c.passed==='boolean').map(c=>[c.key,c]));
    for(const row of plan){
      const li=elem('li');li.append(elem('strong',row.label),elem('p',row.detail));
      const matched=bounded(row.checkKeys,8).map(k=>controls.get(k)).filter(Boolean);
      if(matched.length){const checks=elem('ul');checks.className='wisdomControl';for(const c of matched){const item=elem('li',c.label+' · '+(c.passed?'локальная проверка прошла':'локальная проверка не прошла'));if(!c.passed)item.classList.add('ledgerWarning');checks.append(item);}li.append(checks);}
      refs(li,row.sources);ordered.append(li);
    }
    if(ordered.childElementCount)planList.append(ordered);else planList.append(elem('small','Нет доказательных следующих шагов.'));
    const names=new Map([...skills,...gaps,...plan].map(row=>[row.key,row.label]));
    const edges=bounded(data.links,24).filter(r=>names.has(r?.from)&&names.has(r?.to)&&typeof r.label==='string'&&r.from!==r.to);
    if(edges.length){const links=elem('ul');links.className='wisdomLinks';for(const e of edges){const li=elem('li');li.append(elem('strong',names.get(e.from)),elem('span','→ '+names.get(e.to)),elem('small',e.label));links.append(li);}planList.append(elem('h4','Связи навыков и обучения'),links);}
    const compared=bounded(data.comparisons,8).filter(x=>typeof x?.label==='string'&&Object.hasOwn(metrics,x.metric)&&Object.hasOwn(states,x.state)&&countsOk(x.before)&&countsOk(x.after));
    if(compared.length){const comparisons=section('До и после · одинаковая задача');for(const row of compared){const card=growthCard(row.label,states[row.state],metrics[row.metric]);card.append(elem('p','До: '+countText(row.before,row.metric)),elem('p','После: '+countText(row.after,row.metric)));refs(card,Array.isArray(row.sources)?row.sources:[...bounded(row.sources?.before,4),...bounded(row.sources?.after,4)]);comparisons.append(card);}}
    const history=bounded(data.history,12).filter(x=>typeof x?.label==='string'&&typeof x.state==='string'&&Array.isArray(x.sources)&&x.sources.length);
    if(history.length){const timeline=section('Хроника наблюдений');timeline.classList.add('wisdomHistory');for(const row of history){const stamp=typeof row.when==='string'?new Date(row.when):null;const detail=(stamp&&Number.isFinite(stamp.valueOf())?stamp.toLocaleDateString('ru-RU'):Number.isSafeInteger(row.order)?'Ответ №'+row.order:'');const card=growthCard(row.label,states[row.state]||'Сохранённое наблюдение',[detail,row.model].filter(v=>typeof v==='string'&&v).join(' · '));refs(card,row.sources);timeline.append(card);}}
    if(data.limited===true)folded.append(elem('small','Показана ограниченная выборка локального опыта.'));
    target.append(folded);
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
  // Compare only two actual snapshots in the same open conversation. No timer
  // increments a count, and unchanged observations never animate on refresh.
  let previousBranchCounts=null,previousBranchScope=null;
  function rememberGrowthFocus(){
    const active=document.activeElement;
    if(!evolutionList.contains(active))return;
    if(active.matches('.growthPlot'))restoreGrowthFocus='.growthPlot';
    else if(active.matches('.growthPlotControls select,.growthPlotBox select'))restoreGrowthFocus='select[aria-label="'+active.getAttribute('aria-label')+'"]';
  }
  function drawEvolution(data){
    rememberGrowthFocus();
    for(const old of evolutionList.querySelectorAll('details[data-growth]')){if(old.open)evolutionOpen.add(old.dataset.growth);else evolutionOpen.delete(old.dataset.growth);}
    evolutionList.replaceChildren();
    if(!data || !Array.isArray(data.patterns) || !Array.isArray(data.trials))return;
    const title=elem('strong','Дерево развития');title.className='evolutionHeading';
    const core=elem('div','Тэнмиюка');core.className='evolutionCore';
    const tree=elem('div');tree.className='evolutionTree';tree.setAttribute('aria-label','Четыре направления развития по локальным источникам');
    const branchLabels={character:['Характер','подтверждённые черты'],wisdom:['Мудрость','отзывы о результате совета'],understanding:['Понимание','типы повторных поправок'],humor:['Юмор','подтверждённые предпочтения и шутки']};
    const branchCounts=Object.keys(branchLabels).map(k=>data.branches?.[k]?.count??data.branches?.[k]).filter(validCount);
    const scale=Math.max(1,...branchCounts),nextCounts=new Map();
    for(const [key,[name,label]] of Object.entries(branchLabels)){
      const branch=elem('div');branch.className='evolutionBranch';
      const raw=data.branches?.[key],count=Number.isSafeInteger(raw)?raw:raw?.count;
      branch.append(elem('span',name));
      if(Number.isSafeInteger(count) && count>=0)branch.append(elem('strong',String(count)),growthBar(count,0,scale),elem('small',label));
      else branch.append(elem('small','Нет сводки'));
      if(validCount(count)){
        nextCounts.set(key,count);
        if(previousBranchScope===(current||'')&&previousBranchCounts?.has(key)&&previousBranchCounts.get(key)!==count)
          branch.classList.add('growthCountChanged');
      }
      tree.append(branch);
    }
    previousBranchScope=current||'';previousBranchCounts=nextCounts;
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
      const folded=preserveGrowth(elem('details'),'trials');folded.className='growthDetails';folded.append(elem('summary','Сравнение до и после'),elem('p','Сводные наблюдения по версии и модели могут относиться к разным задачам. Сопоставимые задания вынесены в отдельную проверку опыта.'));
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
    if(data.profile || data.timeline || data.localChecks || data.lessonLab || data.modelComparison || data.mindJournal || data.memoryHealth || data.wisdom){
      const expanded=growthSection('expanded','Подробнее о развитии');
      drawGrowthProfile(data.profile,expanded);drawBiography(data.profile,expanded);drawMind(data.mindJournal,data.memoryHealth,data.lessonLab?.transfer,expanded);drawWisdom(data.wisdom,expanded);drawGrowthTimeline(data.timeline,expanded,data.assessment);drawLessonLab(data.lessonLab,expanded);drawModelComparison(data.modelComparison,expanded);drawGrowthChecks(data.localChecks,expanded);
      evolutionList.append(expanded);
    }
    if(data.limited===true)evolutionList.append(elem('small','Показана ограниченная выборка локальных наблюдений.'));
    if(restoreGrowthFocus){if(document.activeElement===document.body)evolutionList.querySelector(restoreGrowthFocus)?.focus({preventScroll:true});restoreGrowthFocus='';}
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
  async function refresh(append=false) {
    const ticket = ++generation;
    if (!panel.open || !state) return;
    if(append && !Number.isSafeInteger(nextOffset))return;
    const query=filter.value,offset=append?nextOffset:0;
    const body=offset?{query,offset}:{query};
    form.hidden = Boolean(state.safe); updateSource();
    semanticInfo.textContent=state.semantic?.label || '';semanticInfo.hidden=!semanticInfo.textContent;
    moreMemory.disabled=true;
    try {
      const data = await request('memory-search', body);
      if (ticket !== generation || !panel.open || query!==filter.value) return;
      if(!append){
        // A selected row can disappear due to an edit/revocation in another tab.
        // A fresh page must never preserve a hidden attachment.
        const valid=new Map(data.entries.map(e=>[e.memoryId,e.version]));
        const previous=picked.size;
        for(const [id,e] of picked)if(valid.get(id)!==e.version)picked.delete(id);
        if(picked.size<previous)notice.textContent='Изменённые или недоступные записи сняты с выбора.';
        items.replaceChildren(...data.entries.map(record));
      }else{
        const existing=new Set([...items.querySelectorAll('.memoryRecord')].map(e=>e.dataset.memoryId));
        items.append(...data.entries.filter(e=>!existing.has(e.memoryId)).map(record));
      }
      count();nextOffset=Number.isSafeInteger(data.nextOffset)&&data.nextOffset>offset?data.nextOffset:null;
      moreMemory.hidden=nextOffset===null;
      if (!append&&!data.entries.length) items.append(elem('p',filter.value.trim() ? 'Совпадений нет.' : 'Записей пока нет.'));
      if (data.more&&nextOffset===null) items.append(elem('p','Есть ещё записи. Уточните поиск.'));
    } catch(e) { if (ticket === generation) notice.textContent = e.message; }
    finally{if(ticket===generation)moreMemory.disabled=false;}
  }
  panel.addEventListener('toggle', refreshAll);
  filter.oninput = () => {
    generation++; clearTimeout(timer);
    // When the search changes, hidden results should never remain selected.
    picked.clear(); count(); items.replaceChildren();nextOffset=null;moreMemory.hidden=true;
    timer = setTimeout(refresh, 150);
  };
  window.TenMemory = {
    payload: () => picked.size ? {memory:[...picked.values()].map(({memoryId,version})=>({memoryId,version})),memoryConfirmed:true} : {},
    preview: () => picked.size ? 'Выбранная локальная память (данные пользователя):\n' +
      [...picked.values()].map(e => title(e.kind)+(typeof e.freshness?.label==='string'?' ('+e.freshness.label+')':'')+': '+e.text).join('\n\n') : '',
    reset: () => {
      picked.clear(); count(); resetForm(); filter.value = ''; notice.textContent = '';nextOffset=null;moreMemory.hidden=true;
      rememberGrowthFocus();lastDismissed=null; undo.hidden=true; proposalNotice.textContent=''; proposalItems.replaceChildren();
      shelfNotice.textContent=''; openItems.replaceChildren(); closedItems.replaceChildren();graphSelected=null;graphCanvas.replaceChildren();graphDetail.replaceChildren();graphEvidence.replaceChildren();checkpointText.textContent='';sceneLines.textContent='';ledgerList.replaceChildren();trialsList.replaceChildren();evolutionList.replaceChildren();ledgerNotice.textContent='';
      items.querySelectorAll('input:checked').forEach(el => {el.checked=false;}); void refreshAll();
    }, refresh:refreshAll, openTree:()=>{panel.open=true;ledgerBox.open=true;void refreshLedger();ledgerCaption.scrollIntoView({block:'start'});ledgerCaption.focus({preventScroll:true});}
  };
})();
