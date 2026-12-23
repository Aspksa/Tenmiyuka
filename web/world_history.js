/* The public-search ledger is local. Expanding it, opening a receipt or
 * starring a search never runs another search and never contacts a model. */
(() => {
  'use strict';
  let api, stateNow, box, watch, runs, topics, topMeta, status, next, more, pager;
  let gen=0, topicsGen=0, awaiting=false;
  const by=id=>document.getElementById(id);
  const el=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e;};
  const action=(txt,fn)=>{const b=el('button',txt);b.type='button';b.onclick=fn;return b;};
  const field=(k,v)=>{const div=el('div',undefined,'worldHistoryField');div.append(el('dt',k),el('dd',v||'Не указано'));return div;};
  const available=()=>stateNow?.()?.worldHistory===true;
  const safe=()=>stateNow?.()?.safe===true;
  const offline=()=>stateNow?.()?.offline===true;
  const stamp=v=>{if(typeof v!=='string'||!v)return '';const d=new Date(v);return Number.isNaN(+d)?'':d.toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});};
  const error=e=>e?.message||'Не удалось прочитать локальные данные.';
  const provider=k=>({'wiki-ru':'Wikipedia · русский','wiki-en':'Wikipedia · английский','wiki-zh':'Wikipedia · китайский','searxng':'SearXNG'}[k]||String(k||''));
  const language=k=>({ru:'Русский',en:'Английский','zh-CN':'Китайский',zh:'Китайский',auto:'Авто',all:'Все языки'}[k]||String(k||'Не указан'));
  const freq={off:'Без проверок',daily:'Раз в день',weekly:'Раз в неделю'};
  const last={new:'Проверка по этому расписанию ещё не завершена',attempted:'Попытка начата; результат пока неизвестен',checking:'Идёт проверка',checked:'Проверено',changed:'Есть изменения',failed:'Проверка не удалась',paused:'Проверки приостановлены'};
  function sourceURL(value){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password?u.href:'';}catch{return '';}}
  function flags(r){
    const c=r.changes;if(!c||c.baseline)return 'Нет предыдущего снимка для сравнения';
    const pieces=[['added','новых'],['changed','изменено'],['removed','исчезло']].filter(([k])=>Number.isSafeInteger(c[k])&&c[k]>0).map(([k,t])=>t+': '+c[k]);
    return pieces.join(' · ')||'Без изменений в сохранённой выдаче';
  }
  function showSource(s,link=true){
    const d=el('div',undefined,'worldHistorySource');if(!s||typeof s!=='object')return d;
    if(s.title)d.append(el('strong',s.title));
    if(s.excerpt)d.append(el('p',s.excerpt));
    const meta=[s.publisher,s.sourceDate?'Дата источника: '+s.sourceDate:null].filter(Boolean).join(' · ');
    if(meta)d.append(el('small',meta));
    const url=sourceURL(s.url);
    if(link&&url){const a=el('a','Открыть источник ↗');a.href=url;a.title=s.url;a.target='_blank';a.rel='noopener noreferrer';d.append(a);}
    return d;
  }
  function changeList(holder,r){
    if(!Array.isArray(r.diff)||!r.diff.length)return;
    const dl=el('details',undefined,'worldHistoryChanges');
    dl.append(el('summary','Что изменилось · '+r.diff.length));
    for(const change of r.diff){
      const label={added:'Новый источник',changed:'Изменился источник',removed:'Источник исчез из выдачи'}[change?.type];
      if(!label)continue;
      const d=el('div',undefined,'worldHistoryDiff');d.append(el('strong',label));
      if(change.before){d.append(el('small','Было'),showSource(change.before));}
      if(change.after){d.append(el('small','Стало'),showSource(change.after));}
      dl.append(d);
    }
    holder.append(dl);
  }
  async function mutate(btn,route,body,message,network=false){
    if(awaiting||!available()||safe()||(network&&offline()))return;
    awaiting=true;btn.disabled=true;status.textContent='';
    try{
      await api(route,body);
      status.textContent=message;
      await refresh();
    }catch(e){status.textContent=error(e);}
    finally{awaiting=false;if(btn.isConnected)btn.disabled=safe()||(network&&offline());}
  }
  function settings(r,isTopic){
    const setting=el('details',undefined,'worldHistorySettings');
    setting.append(el('summary',isTopic?'Настроить тему':'В избранное или наблюдать'));
    const spec=el('dl');
    spec.append(field('Публичный запрос',r.query),field('Поисковик',provider(r.provider)),field('Куда',r.destination),field('Язык',language(r.language)));
    const label=el('label','Как часто проверять'), sel=el('select');
    for(const [k,v] of Object.entries(freq)){const o=el('option',v);o.value=k;o.disabled=k!=='off'&&offline();sel.append(o);}
    sel.value=isTopic&&Object.hasOwn(freq,r.schedule)?r.schedule:'off';label.append(sel);
    const info=el('p',undefined,'worldHistoryHint'), btn=action('',async()=>{
      const f=sel.value,network=f!=='off';
      if(awaiting||safe()||!available()||(network&&offline())||!Object.hasOwn(freq,f))return;
      const warning=network?'Разрешить повторную отправку этого публичного запроса по расписанию?':'Сохранить тему без автоматических запросов?';
      if(!confirm([warning,r.query,'Поисковик: '+provider(r.provider),'Куда: '+r.destination,'Язык: '+language(r.language),'Режим: '+freq[f]].join('\n')))return;
      await mutate(btn,'world-topic-save',{...(isTopic?{topicId:r.topicId}:{historyId:r.historyId}),
        query:r.query,provider:r.provider,destination:r.destination,language:r.language,schedule:f,confirmed:true},
        network?'Расписание сохранено. Проверки идут только при работающем приложении.':'Тема в избранном. Автоматические запросы выключены.',network);
    });
    function update(){
      const net=sel.value!=='off';
      info.textContent=net?'При запущенном приложении поисковик получит этот запрос повторно. В Cloud.ru ничего не отправится.'
        :'Только закладка на этом компьютере. Сетевых проверок не будет.';
      btn.textContent=net?'Разрешить проверки':isTopic&&r.schedule!=='off'?'Приостановить проверки':'Сохранить без проверок';
      btn.disabled=safe()||(net&&offline());sel.disabled=safe();
    }
    sel.onchange=update;update();
    setting.append(spec,label,info,btn);return setting;
  }
  async function runDetail(record,area,fold,{manage=true}={}){
    const view=Symbol();area._view=view;area.textContent='Загрузка локального снимка…';
    try{
      const data=await api('world-history',{historyId:record.historyId});
      if(area._view!==view||!area.isConnected||!fold.open)return;
      const r=data.entry;if(!r||r.historyId!==record.historyId)throw Error('Снимок недоступен.');
      area.replaceChildren();
      area.append(el('p',flags(r),'worldHistoryHint'));
      changeList(area,r);
      if(Array.isArray(r.sources)&&r.sources.length){
        const src=el('details',undefined,'worldHistorySources');src.append(el('summary','Сохранённые источники · '+r.sources.length));
        for(const s of r.sources)src.append(showSource(s));
        area.append(src);
      }
      if(!manage)return;
      if(r.monitorable===true){area.append(settings(r,false));}
      else area.append(el('p','Эту выдачу можно читать в истории. Для наблюдения нужен отдельный поиск по одному поддерживаемому источнику.','worldHistoryHint'));
      const del=action('Удалить снимок',()=>{
        if(!safe()&&confirm('Удалить этот снимок из локальной истории?\n'+r.query))void mutate(del,'world-history-delete',{historyId:r.historyId,confirmed:true},'Снимок удалён.');
      });del.disabled=safe();area.append(del);
    }catch(e){if(area._view===view)area.textContent=error(e);}
  }
  function historyRow(r){
    const row=el('details',undefined,'worldHistoryRow'),label=el('summary');
    label.append(el('strong',r.query),el('small',[stamp(r.checkedAt),r.origin==='monitor'?'По расписанию':r.origin==='read'?'Чтение страницы':'Ручной поиск',flags(r)].filter(Boolean).join(' · ')));
    const panel=el('div',undefined,'worldHistoryBody');row.append(label,panel);
    row.ontoggle=()=>{if(row.open)void runDetail(r,panel,row);else panel._view=null;};
    return row;
  }
  function topicRow(r){
    const d=el('div',undefined,'worldHistoryTopic');
    const active=r.status==='active'&&r.schedule!=='off';
    d.append(el('strong',r.query),el('small',[active?freq[r.schedule]:r.status==='paused'?'На паузе':'Без проверок',last[r.lastStatus],r.lastCheckedAt?'Последняя попытка: '+stamp(r.lastCheckedAt):'',
        active&&r.nextCheckAt?'Следующая: '+stamp(r.nextCheckAt):''].filter(Boolean).join(' · ')));
    const snapshots=[[r.lastHistoryId,'Последний снимок']];
    if(r.lastChangeHistoryId!==r.lastHistoryId)snapshots.push([r.lastChangeHistoryId,'Последнее изменение']);
    for(const [id,title] of snapshots){
      if(!Number.isSafeInteger(id))continue;
      const detail=el('details'),panel=el('div',undefined,'worldHistoryBody');
      detail.append(el('summary',title),panel);
      detail.ontoggle=()=>{if(detail.open)void runDetail({historyId:id},panel,detail,{manage:false});else panel._view=null;};
      d.append(detail);
    }
    d.append(settings(r,true));
    const del=action('Убрать из избранного',()=>{if(!safe()&&confirm('Убрать тему из избранного и прекратить её проверки?\n'+r.query))void mutate(del,'world-topic-remove',{topicId:r.topicId,confirmed:true},'Тема удалена из избранного.');});
    del.disabled=safe();d.append(del);return d;
  }
  let paging=false;
  async function loadRuns(append=false){
    if(!available()||!box.open||!by('worldDialog').open)return;
    if(append&&(!more||!next||paging))return;
    const version=++gen;paging=true;pager.disabled=true;
    if(!append){next=null;more=false;runs.replaceChildren(el('p','Загрузка…'));pager.hidden=true;}
    try{
      const res=await api('world-history',{limit:8,...(append?{beforeId:next}:{})});
      if(version!==gen||!box.open||!by('worldDialog').open)return;
      if(!Array.isArray(res.entries))throw Error('Не удалось прочитать историю.');
      if(!append)runs.replaceChildren();
      for(const r of res.entries){if(typeof r?.query==='string'&&Number.isSafeInteger(r.historyId))runs.append(historyRow(r));}
      if(!runs.childElementCount)runs.append(el('p','Здесь появятся завершённые публичные поиски. Черновики вопросов сюда не попадают.','worldHistoryHint'));
      next=res.nextBeforeId;more=res.more===true&&Number.isSafeInteger(next);pager.hidden=!more;
    }catch(e){if(version===gen){if(append)status.textContent=error(e);else runs.textContent=error(e);}}
    finally{if(version===gen){paging=false;pager.disabled=false;}}
  }
  async function loadTopics(){
    if(!available()||!box.open||!watch.open||!by('worldDialog').open)return;
    const version=++topicsGen;topics.replaceChildren(el('p','Загрузка…'));
    try{
      const res=await api('world-topics',{});
      if(version!==topicsGen||!box.open||!watch.open||!by('worldDialog').open)return;
      if(!Array.isArray(res.topics))throw Error('Не удалось прочитать избранное.');
      topics.replaceChildren();topMeta.textContent='Проверки по местному времени компьютера. '+(Number.isSafeInteger(res.checksToday)&&Number.isSafeInteger(res.maxChecksPerDay)?'Сегодня использовано: '+res.checksToday+' из '+res.maxChecksPerDay+'.':'');
      for(const r of res.topics)if(typeof r?.query==='string')topics.append(topicRow(r));
      if(!topics.childElementCount)topics.append(el('p','Открой снимок поиска и выбери «В избранное или наблюдать». Без твоего разрешения проверки не запускаются.','worldHistoryHint'));
    }catch(e){if(version===topicsGen)topics.textContent=error(e);}
  }
  async function refresh(){if(available()&&box?.open)await Promise.all([loadRuns(),loadTopics()]);}
  function init(opts={}){
    api=opts.request||api||(typeof request==='function'&&request);
    stateNow=opts.getState||stateNow||(()=>typeof state==='object'?state:null);
    const dialog=by('worldDialog');if(!dialog||typeof api!=='function')return;
    if(box){box.hidden=!available();return;}
    if(!available())return;
    box=el('details');box.id='worldHistory';box.append(el('summary','История поиска и избранное'));
    status=el('p');status.id='worldHistoryStatus';status.setAttribute('role','status');
    watch=el('details');watch.id='worldWatch';topMeta=el('p',undefined,'worldHistoryHint');topics=el('div');topics.id='worldWatchList';
    watch.append(el('summary','Избранные темы и проверки'),topMeta,topics);
    const h=el('h3','Последние поиски');runs=el('div');runs.id='worldHistoryList';
    pager=action('Показать ещё',()=>void loadRuns(true));pager.hidden=true;
    box.append(status,watch,h,runs,pager);dialog.insertBefore(box,by('worldKnowledge')||null);
    box.ontoggle=()=>{if(box.open)void refresh();else{gen++;topicsGen++;paging=false;status.textContent='';}};
    watch.ontoggle=()=>{if(watch.open)void loadTopics();else topicsGen++;};
    dialog.addEventListener('close',()=>{gen++;topicsGen++;paging=false;});
  }
  let polling=false;
  async function poll(){
    if(!available()||polling||document.visibilityState==='hidden'||!by('worldButton'))return;
    polling=true;try{
      const data=await api('world-topics',{});
      const changed=Array.isArray(data.topics)&&data.topics.some(t=>t.status==='active'&&t.lastStatus==='changed');
      const globe=by('worldButton');globe.classList.toggle('worldHasChange',changed);
      globe.title=changed?'Познание мира · есть изменения последней проверки':'Поиск и знания';
      globe.setAttribute('aria-label',changed?'Познание мира · есть изменения последней проверки':'Познание мира');
    }catch{}finally{polling=false;}
  }
  const notify=()=>{init();return refresh();};
  window.TenWorldHistory=Object.freeze({init,onOpen:notify,onSearch:notify,refresh,poll});
})();
