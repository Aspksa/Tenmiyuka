// Real Chromium with local-only fixtures. Tests exact version revocation without a model call.
const {chromium}=require('playwright');const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const site='http://127.0.0.1:62146',web=path.join(__dirname,'..','web'),cid='a'.repeat(32),trait='b'.repeat(32),lesson='c'.repeat(32);
const history=[{version:2,when:'2026-12-23T04:00:00Z',current:true,sourceAvailable:true,quote:'Тэнмиюка ценит точность.',sourceTitle:'Дневник'},
{version:1,when:'2026-12-20T04:00:00Z',current:false,sourceAvailable:true,quote:'Это подходило характеру.',priorQuote:'Как персонаж, я ценю <img src=bad> ясность.'}];
const row={memoryId:trait,version:2,action:'changed',when:'2026-12-23T04:00:00Z',category:'character',characterFacet:'value',importance:'ordinary',evidence:'confirmed_fiction',current:true,text:'Художественная черта Тэнмиюки',sourceTitle:'Дневник',characterHistory:history};
const decision={memoryId:'e'.repeat(32),version:1,action:'created',when:'2026-12-23T04:05:00Z',category:'event',evidence:'confirmed_fiction',current:true,text:'Художественная сценическая запись',decisionKind:'scene-decision',decision:{choice:'Проверить карту',reason:'Дорога была незнакомой',outcome:'Нашли правильный путь',revision:null}};
const habit={experienceId:'f'.repeat(32),status:'pending',detail:'observed-habit',kind:'preference',sourceId:cid,messageId:21,sourceValid:true,quote:'Вторая поправка',text:'Задавай один вопрос за раз.',habitSources:[{messageId:17,priorMessageId:16,quote:'Первая поправка <img src=bad>',model:'fake/model'},{messageId:21,priorMessageId:20,quote:'Вторая поправка',model:'fake/model'}]};
const evolution={scanned:24,branches:{character:2,wisdom:1,understanding:1,humor:0},patterns:[{kind:'questions',label:'Повтор вопросов <img src=bad>',count:2,suggestion:'Задавай один вопрос за раз.',sources:[{messageId:17},{messageId:21}],state:'candidate',proposalId:habit.experienceId}],trials:[{memoryId:lesson,version:3,model:'fake/model',label:'Один вопрос за ответ',before:{checked:2,met:0,exceeded:2},after:{checked:2,met:1,exceeded:1},review:true,reason:'Проверить привычку',reviewAdvice:{kind:'format',action:'Попробовать один вопрос',evidence:[{answerId:24,feedbackId:25}]}}],limited:true};
const source={conversationId:cid,messageId:17,experienceId:habit.experienceId,status:'pending',skill:'question-count',skillLabel:'Форма ответа'};
evolution.profile={facets:[{key:'communication',label:'Речь и общение',confirmed:1,pending:1,confidence:'confirmed',sources:[source],note:'Основания без домыслов <img src=bad>'}],conflicts:[{slot:'length',label:'Длина ответа',current:{...source,value:'Коротко'},proposed:{...source,messageId:21,value:'Подробно'},reason:'Сравнить явные пожелания'}],links:[{from:'one',to:'two',fromLabel:'Общение',toLabel:'Опыт',reason:'Одно основание',sources:[source]}],canon:{protected:true,name:'Тэнмиюка',tails:30,note:'Тридцать хвостов, основной канон защищён'}};
const confirmedBio={facet:'childhood',label:'Детство',text:'В детстве Тэнмиюка читала у окна <img src=bad>',status:'confirmed',conversationId:cid,messageId:13,memoryId:trait,version:2,observedAt:'2026-12-23T04:00:00Z',lifeStage:'childhood'};
evolution.profile.compass=[{label:'Честность',text:'Сохраняет правду даже в споре.'}];
const mystery={...confirmedBio,facet:'past-mystery',text:'Кто оставил письмо в башне?',messageId:14,mystery:{thread:'Письмо в башне',stage:'question'}};
const symbolic={...confirmedBio,facet:'tail-symbolism',text:'Тридцать хвостов — символ долга.',messageId:15};
const diaryPage={...confirmedBio,facet:'story-writing',messageId:16,text:'По замыслу Тэнмиюка записала в дневнике: До рассвета в саду горел фонарь.',writing:{kind:'diary',body:'До рассвета в саду горел фонарь. <img src=bad>'}};
const relationship={...confirmedBio,facet:'trust-episode',messageId:17,text:'В нашей истории Тэнмиюка доверила подруге свою карту.',episode:{subject:'подруга',kind:'доверие',previousSource:{conversationId:cid,messageId:13,memoryId:trait,version:1}}};
evolution.profile.biography={entries:[confirmedBio,mystery,symbolic,diaryPage,relationship,{...confirmedBio,facet:'dream',text:'Непринятая мечта',status:'pending'}],limited:false};
const changeSource={...source,status:'confirmed',memoryId:trait,version:2};
const secondSource={...changeSource,messageId:21};
evolution.profile.development={
 diary:[{label:'Переосмысление совета',detail:'Автор подтвердил перемену.',before:'Сначала решала сама',after:'Теперь выслушивает совет <img src=bad>',reason:'Выслушала две подтверждённые поправки.',sources:[changeSource,secondSource]}],
 habits:[{label:'Привычка из опыта',detail:'Два источника',sources:[changeSource]}],
 comparisons:[],
 arcs:[{label:'Путь к мудрости',detail:'Этапы по авторскому порядку',stages:[{label:'Начало',text:'Первый совет',source:changeSource},{label:'Перемена',text:'Выслушала возражение',source:secondSource}],sources:[changeSource,secondSource]}],
 traditions:[{label:'Личный ритуал',detail:'Зажигает фонарь в саду',sources:[secondSource]}],
 paths:[{kind:'decision-reflection',label:'Решение и его следствие',detail:'Подтверждённая цепочка',steps:[{label:'Решение',text:'Проверила карту <img src=bad>',source:changeSource},{label:'Последствие',text:'Нашли путь',source:secondSource}],sources:[changeSource,secondSource]}],
 canonWarnings:[{label:'Постоянный канон',detail:'Предложено изменить число хвостов. Канон не изменён: 30.',sources:[source]}],
 limited:false};

confirmedBio.characterPractice={kind:'opinion',before:'Спешила решить спор',after:'Выслушивает возражения',because:'На совете решение приняли поспешно'};
evolution.profile.biography.entries.push(
  {...confirmedBio,characterPractice:undefined,facet:'value',label:'Ценности',text:'Исходная формулировка ценностей',messageId:18,
    worldview:{context:'При трудном выборе',priorities:['Справедливость','Правда <img src=bad>','Придворный обычай']}},
  {...confirmedBio,characterPractice:undefined,facet:'inner-conflict',label:'Внутреннее противоречие',text:'Исходный выбор',messageId:19,
    dilemma:{situation:'На совете',alternatives:['Признать ошибку','Сохранить лицо'],choice:'Признала ошибку',cost:'Нарушила обычай'}},
  {...confirmedBio,characterPractice:undefined,facet:'aspiration',label:'Стремление',text:'Исходная мечта',messageId:20,
    aspirationProgress:{goal:'Собрать атлас',stage:'started',label:'Начала собирать'}},
  {...confirmedBio,characterPractice:undefined,facet:'interest',label:'Интерес',text:'Изучает историю книг',messageId:22,interestState:{subject:'историей книг',status:'current'}}
);
evolution.profile.development.soulJournal={
  practiceChecks:[
    {label:'Как менялся выбор',status:'reviewed',state:'Автор назвал результат',detail:'Вывод не равен доказательству истинности.',
      steps:[{label:'Принятое изменение',text:'Выслушивает возражения',source:changeSource},{label:'Следующая сцена',text:'Дала слово советнику',source:secondSource},
      {label:'Поддельная точка',text:'Без источника',source:{conversationId:cid,messageId:999}}],
      sources:[changeSource,secondSource]},
    {label:'Новый подход',status:'pending',state:'Ожидает подтверждённого примера',detail:'Результат неизвестен.',
      steps:[{label:'Принятое изменение',text:'Проверяет карту',source:changeSource}],sources:[changeSource]},
    {label:'Недействительная запись',status:'reviewed',state:'Автор назвал результат',detail:'Не показывать',steps:[],sources:[]}
  ],
  canon:{state:'conflict',label:'Тридцать хвостов',detail:'Исправление не принято',sources:[source]},
  chronicle:[{kind:'revision',label:'Исправленный совет',text:'Источник <img src=bad>',when:null,sources:[changeSource,changeSource]},
    {label:'Без подтверждения',text:'Придуманное событие',sources:[]}],
  milestones:[{kind:'decision-reflection',label:'Проверка карты',state:'Вывод назван',detail:'Сверила дорогу',sources:[secondSource]}]};
const totals={turns:6,applications:4,success:3,failure:2,liked:1,disliked:0};
evolution.timeline={periods:[{model:'fake/model',days:7,current:totals,previous:{...totals,turns:0},currentFrom:'2026-12-17',through:'2026-12-23'}],pendingOutcomes:[{...source,label:'Один вопрос за ответ',answerId:24,when:'2026-12-23'}],durability:[{label:'Пробная привычка',state:'insufficient',reason:'Нужен подтверждённый результат',distinctDays:1,sources:[source]}],history:[{...source,label:'Пробная привычка',kind:'applied',when:'2026-12-23',model:'fake/model'}],nextSteps:[{...source,kind:'await',model:'fake/model',label:'Уточнить итог совета'}]};
const point={day:'2026-12-23',turns:2,applications:1,success:1,failure:1,liked:1,disliked:0,moreSources:false,sources:[
  {metric:'success',conversationId:cid,messageId:41,answerId:40},{metric:'failure',conversationId:cid,messageId:47,answerId:46},
  {metric:'turns',conversationId:cid,messageId:40,answerId:40}]};
evolution.timeline.periods[0].series=[
  {...point,day:'2026-12-17',turns:2,applications:1,success:1,failure:0,liked:0,sources:[]},
  {...point,day:'2026-12-19',turns:1,applications:1,success:0,failure:1,liked:0,sources:[]},
  {...point,day:'2026-12-21',turns:1,applications:1,success:1,failure:0,liked:0,sources:[]},point];
evolution.timeline.periods.push({...evolution.timeline.periods[0],days:30,currentFrom:'2026-11-24'},
  {...evolution.timeline.periods[0],model:'other/model',series:[{...point,sources:[{metric:'success',conversationId:cid,messageId:87,answerId:86}]}]});
evolution.assessment={nextSteps:[{kind:'review',model:'fake/model',label:'Сверить правило с двумя применениями',reason:'Есть два раздельных сообщения о неудаче.',sources:[{messageId:43},{messageId:47}]}]};
evolution.lessonLab={comparisons:[{memoryId:lesson,version:3,model:'fake/model',conversationId:cid,label:'Один точный вопрос',metric:'question_limit',status:'positive_shift',before:{positive:0,negative:2,unknown:0},after:{positive:2,negative:0,unknown:1},unknownAfter:1,issues:[{kind:'unknown',label:'Один результат не проверен <img src=bad>',sources:[{conversationId:cid,messageId:25}]}],sources:{before:[{conversationId:cid,messageId:20}],after:[{conversationId:cid,messageId:24}]} }],controls:[{key:'exact',label:'Не смешивать задания',passed:true,detail:'Одинаковый вопрос'}],limited:false};
evolution.modelComparison={scope:'local_observations',groups:[{sameTask:true,status:'mixed',models:[{model:'fake/model',success:1,failure:0,unknown:0,liked:1,disliked:0,sources:[{conversationId:cid,messageId:41}]},{model:'other/model',success:0,failure:1,unknown:0,liked:0,disliked:1,sources:[{conversationId:cid,messageId:42}]}]}],retries:[{label:'Повторная попытка <img src=bad>',model:'fake/model',from:{conversationId:cid,messageId:41},to:{conversationId:cid,messageId:43},changedAnswer:true,status:'reported_success'}],controls:[{key:'clean',label:'Одинаковая исходная подготовка',passed:true,detail:'Условия сопоставлены.'}],limited:false};
evolution.mindJournal={
  categories:[{kind:'compare',label:'Сравнение вариантов',observed:2,reported:1},{kind:'uncertain',label:'Недостаточно данных или противоречие',observed:0,reported:0}],
  history:[{kind:'compare',label:'Сравнение вариантов',model:'fake/model',when:'2026-12-23T12:00:00Z',outcome:'unknown',sources:[{conversationId:cid,messageId:41,label:'Вопрос'},{conversationId:cid,messageId:42,label:'Ответ'}]}],
  limited:false
};
evolution.memoryHealth={asOf:'2026-12-24',counts:{sourceAvailable:1,manual:2,sourceUnavailable:0,sourceLinked:0,revised:1,expired:1,validUntil:0,dated:0,invalidDate:0,undated:2,conflictGroups:0},limited:false};
evolution.lessonLab.transfer={groups:[{label:'Проверяемая привычка <img src=bad>',model:'fake/model',version:3,metric:'question_limit',status:'mixed',contexts:[
  {kind:'condition',label:'Условие 1',positive:1,negative:0,unknown:0,sources:[{conversationId:cid,messageId:43}]},
  {kind:'condition',label:'Условие 2',positive:0,negative:1,unknown:0,sources:[{conversationId:cid,messageId:45}]}],
  review:{kind:'format',label:'Проверить, почему превышен выбранный лимит вопросов.',sources:[{conversationId:cid,messageId:45}]}}],
  controls:[{key:'test',label:'Не смешивать оценки и результаты',passed:true,detail:'Явный отзыв'}],limited:false};
evolution.localChecks={checks:[{key:'canon',label:'Неизменность канона',passed:true,detail:'Фиксированный тест'},{key:'scope',label:'Отделение сцены и работы',passed:false,detail:'Контрольный сбой'}]};
evolution.wisdom={scope:'local_observations',modelEvaluated:false,limited:true,
 skills:[{key:'skill:1',label:'Подход: <img src=bad> сверить данные',model:'fake/model',metric:'reported_outcome',state:'supported_contexts',positive:2,negative:0,unknown:0,contextsCount:2,contextDetails:[{label:'Проверка сметы',positive:1,negative:0,unknown:0,sources:[source]}],sources:[source]}],
 gaps:[{key:'gap:1',label:'Условия не проверены',detail:'Нужен новый результат',sources:[source]}],
 plan:[{key:'plan:1',label:'Проверить другое условие',detail:'Сравнить до и после',sources:[secondSource],priority:1,checkKeys:['wisdom-strategy']}],
 comparisons:[{key:'comparison:1',label:'Сопоставимое задание',model:'fake/model',metric:'reported_outcome',state:'positive_shift',before:{positive:0,negative:1,unknown:0},after:{positive:1,negative:0,unknown:0},sources:{before:[source],after:[secondSource]}}],
 history:[{key:'history:1',label:'Отзыв со слов автора',model:'fake/model',metric:'reported_outcome',state:'positive',order:21,sources:[secondSource]}],
 controls:[{key:'wisdom-strategy',label:'Стратегия и изменение риска',passed:true,detail:'Фиксированная проверка'}],
 links:[{from:'gap:1',to:'plan:1',label:'Следующая проверка'},{from:'missing',to:'plan:1',label:'Невидимая связь'}]};
const trial={memoryId:lesson,version:3,answerId:24,promptId:23,model:'fake/model',text:'Один вопрос за ответ',formatCheck:'one_question_limit_exceeded',rating:'dislike',outcome:'unknown'};
async function test(browser,width){
 evolution.branches.character=2;
 const context=await browser.newContext({viewport:{width,height:820}});const calls=[];let revoked=false,accepted=false;
 try{
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url());assert.equal(u.origin,site);const k=u.pathname;
  if(['/','/chat.js','/memory.js','/style.css'].includes(k)){const file=k==='/'?'index.html':k.slice(1);return r.fulfill({contentType:file.endsWith('html')?'text/html':file.endsWith('css')?'text/css':'text/javascript',body:await fs.readFile(path.join(web,file))});}
  if(k==='/favicon.ico')return r.fulfill({status:204});const body=r.request().postDataJSON();calls.push(k);let result;
  switch(k){
   case '/health':result={database:{status:'ready'},instance:'growth-fixture'};break;
   case '/api/state':result={safe:false,offline:false,key:'session',windows:true,ledger:true,files:[],chats:[{id:cid,title:'Дневник'}]};break;
   case '/api/models':result={key:'session',selected:'fake/model',models:[{id:'fake/model',billable:false}]};break;
   case '/api/history':result={messages:[{role:'user',content:'Привет'},{role:'assistant',content:'Здравствуй.'}]};break;
   case '/api/draft-get':result={draft:{id:cid,rev:0,text:'',requestId:'',sentText:''}};break;
   case '/api/memory-search':result={entries:[],more:false};break;
   case '/api/experience-list':result={entries:body.status==='pending'&&!accepted?[habit]:[],more:false};break;
   case '/api/experience-accept':assert.deepEqual(body,{experienceId:habit.experienceId});accepted=true;evolution.branches.character=3;result={entry:{...habit,status:'accepted'}};break;
   case '/api/memory-ledger':result={entries:[row,decision],more:false,evolution,lessonTrials:{entries:revoked?[]:[trial],more:false}};break;
   case '/api/memory-revoke':assert.deepEqual(body,{memoryId:lesson,version:3});revoked=true;result={removed:true};break;
   default:throw Error(k);
  }return r.fulfill({json:result});
 });
 await page.goto(site);await page.locator('article.assistant').waitFor();if(width<=780)await page.locator('#panel').click();
 await page.locator('#memoryPanel > summary').click();assert(!calls.includes('/api/memory-ledger'));
 await page.locator('#memoryLedger > summary').click();await page.getByText('Дерево развития',{exact:true}).waitFor();assert.equal(await page.locator('.evolutionBranch').count(),4);await page.getByText('Повторяющиеся наблюдения',{exact:true}).click();await page.getByText(evolution.patterns[0].label,{exact:true}).waitFor();await page.getByText(evolution.patterns[0].suggestion,{exact:true}).waitFor();await page.getByText(decision.decision.outcome,{exact:true}).waitFor();await page.getByText('Сравнение до и после',{exact:true}).click();await page.getByText('До: проверено 2 · выполнено 0 · превышено 2',{exact:true}).waitFor();await page.getByText('Стоит пересмотреть: Проверить привычку',{exact:true}).waitFor();await page.getByText('Попробовать один вопрос',{exact:true}).waitFor();await page.getByText('Локальных наблюдений об обменах: 24',{exact:true}).waitFor();
 await page.getByText('Подробнее о развитии',{exact:true}).click();
 for(const [heading,expected] of [['Характер, понимание и связи','Основания без домыслов <img src=bad>'],['Душа · внутренний мир',confirmedBio.text],['Рост за неделю и месяц','Сейчас: обменов 6 · применений 4 · помогло 3 · не помогло 2 · нравится 1 · не нравится 0'],['Устойчивость и незавершённый опыт','Результат не подтверждён'],['Хронология развития и следующий шаг','Сверить правило с двумя применениями'],['Сопоставимый опыт · до и после','Один точный вопрос'],['Сравнение моделей · одинаковые задачи','Одинаковое задание 1'],['Контрольные диалоги','Контрольный сбой']]){await page.getByText(heading,{exact:true}).click();await page.getByText(expected,{exact:true}).first().waitFor();}
 const lab=page.locator('[data-growth=lesson-lab]');assert(await lab.getByText('Наблюдается улучшение · Ограничение числа вопросов',{exact:true}).isVisible());assert(await lab.getByText('выполнено 2 · нарушено 0 · неизвестно 1',{exact:true}).isVisible());assert.equal(await lab.locator('.labComparison button').count(),2);assert.equal(await lab.locator('img').count(),0);await lab.getByText('Дополнительные контрольные диалоги',{exact:true}).click();assert(await lab.getByText('Не смешивать задания',{exact:true}).isVisible());
 const models=page.locator('[data-growth=model-comparison]');assert(await models.getByText('Наблюдались разные результаты',{exact:true}).isVisible());assert.equal(await models.locator('.modelComparisonRow').count(),2);assert(await models.getByText('Со слов автора: помогло 1 · не помогло 0 · неизвестно 0',{exact:true}).isVisible());assert(await models.getByText('Повторная попытка <img src=bad>',{exact:true}).isVisible());assert.equal(await models.locator('img').count(),0);assert.equal(await models.locator('.modelComparisonRow button').count(),2);await models.getByText('Проверки сопоставимости',{exact:true}).click();assert(await models.getByText('Одинаковая исходная подготовка',{exact:true}).isVisible());
 // The chart never calls history/search/send. Empty dates remain gaps rather than zero quality.
 const wisdom=page.locator('[data-growth=wisdom-4]');
 assert(!(await wisdom.evaluate(e=>e.open)));await wisdom.locator(':scope > summary').click();
 assert.equal(await wisdom.locator('.wisdomFork').count(),3);
 assert(await wisdom.getByText('Подход: <img src=bad> сверить данные',{exact:true}).isVisible());
 assert(await wisdom.getByText('Помогло 2 · не помогло 0 · неизвестно 0',{exact:true}).isVisible());
 assert(await wisdom.getByText('Нужен новый результат',{exact:true}).isVisible());
 assert(await wisdom.getByText('Следующая проверка',{exact:true}).isVisible());
 assert(await wisdom.getByText('Стратегия и изменение риска · локальная проверка прошла',{exact:true}).isVisible());
 assert.equal(await wisdom.getByText('Невидимая связь',{exact:true}).count(),0);
 assert(await wisdom.getByText('После: Помогло 1 · не помогло 0 · неизвестно 0',{exact:true}).isVisible());
 assert.equal(await wisdom.locator('img').count(),0);assert(await wisdom.locator('.soulSources button').count()>0);
 assert(await wisdom.evaluate(e=>e.scrollWidth<=e.clientWidth));
 await wisdom.locator(':scope > summary').click();
 const mind=page.locator('[data-growth=mind]');
 assert(!(await mind.evaluate(e=>e.open)));await mind.locator(':scope > summary').focus();await page.keyboard.press('Enter');
 assert.equal(await mind.locator('.mindBranch').count(),2);
 assert(await mind.getByText('Итог ответа не подтверждён',{exact:true}).isVisible());
 assert(await mind.getByText('Срок уже истёк',{exact:true}).isVisible());
 assert(await mind.getByText('Лимит соблюдён: 0 · нарушен: 1 · неизвестно: 0',{exact:true}).isVisible());
 assert(await mind.getByText('Проверить, почему превышен выбранный лимит вопросов.',{exact:true}).isVisible());
 assert(await mind.getByText('Проверяемая привычка <img src=bad>',{exact:true}).isVisible());
 assert.equal(await mind.locator('img').count(),0);
 assert(await mind.evaluate(e=>e.scrollWidth<=e.clientWidth));
 await mind.locator(':scope > summary').click();
 const soul=page.locator('[data-growth=soul]');
 const journal=soul.locator('[data-growth=soul-journal]');
 assert(!(await journal.evaluate(e=>e.open)));
 await journal.locator('summary').focus();await page.keyboard.press('Enter');
 assert(await journal.getByText('Источник <img src=bad>',{exact:true}).isVisible());
 assert(await journal.getByText('Вывод назван',{exact:true}).isVisible());
 assert(await journal.getByText('Предложение не принято',{exact:true}).isVisible());
 assert.equal(await journal.getByText('Придуманное событие',{exact:true}).count(),0);
 assert.equal(await journal.locator('img').count(),0);
 assert.equal(await journal.locator('.soulSources button').count(),3);
 assert.equal(await journal.locator('.soulPath').count(),2);
 assert.equal(await journal.locator('.soulPathTrail li').count(),3);
 assert(await journal.getByText('Автор назвал результат',{exact:true}).isVisible());
 assert(await journal.getByText('Ожидает подтверждённого примера',{exact:true}).isVisible());
 assert.equal(await journal.getByText('Поддельная точка',{exact:true}).count(),0);
 assert.equal(await journal.getByText('Недействительная запись',{exact:true}).count(),0);
 assert(await journal.evaluate(e=>e.scrollWidth<=e.clientWidth));
 await journal.locator('summary').click();
 assert(await soul.getByText('На совете решение приняли поспешно',{exact:true}).isVisible());
 assert(await soul.getByText('Кодекс и внутренний мир',{exact:true}).isVisible());
 assert.deepEqual(await soul.locator('.soulValueOrder li').allTextContents(),['Справедливость','Правда <img src=bad>','Придворный обычай']);
 assert(await soul.getByText('Цена решения',{exact:true}).isVisible());
 assert(await soul.getByText('Нарушила обычай',{exact:true}).isVisible());
 assert(await soul.getByText('Собрать атлас',{exact:true}).isVisible());
 assert(await soul.getByText('историей книг',{exact:true}).isVisible());
 assert(await soul.getByText('Текущий интерес',{exact:true}).isVisible());
 assert(await soul.getByText('Письма, дневники и вещи',{exact:true}).isVisible());
 assert.equal(await soul.locator('.soulWriting').textContent(),diaryPage.writing.body);
 assert(await soul.getByText('Отношения в художественной истории',{exact:true}).isVisible());
 assert(await soul.getByText('Ранее подтверждённый эпизод · №13',{exact:true}).isVisible());

 assert(await soul.getByText('Письмо в башне · Вопрос открыт',{exact:true}).isVisible());
 assert(await soul.getByText(symbolic.text,{exact:true}).isVisible());
 assert(await soul.getByText('Летопись перемен',{exact:true}).isVisible());
 assert(await soul.getByText('Теперь выслушивает совет <img src=bad>',{exact:true}).isVisible());
 assert.equal(await soul.locator('[data-development=diary] .soulSources button').count(),2);
 assert(await soul.getByText('Выслушала две подтверждённые поправки.',{exact:true}).isVisible());
 const pathCard=soul.locator('[data-development=paths]');assert(await pathCard.getByText('Опыт, который меняет характер',{exact:true}).isVisible());assert(await pathCard.getByText('Проверила карту <img src=bad>',{exact:true}).isVisible());assert.equal(await pathCard.locator('.soulArcStages button').count(),2);assert.equal(await pathCard.locator('img').count(),0);
 assert.deepEqual(await soul.locator('[data-development=arcs] .soulArcStages li strong').allTextContents(),['Начало','Перемена']);
 assert.equal(await soul.locator('[data-development=comparisons]').count(),0);
 assert(await soul.getByText('Зажигает фонарь в саду',{exact:true}).isVisible());
 assert(await soul.locator('.ledgerWarning').getByText('Предложение не принято',{exact:true}).isVisible());
 assert(await page.getByText('Опора характера',{exact:true}).isVisible());assert(await page.getByText('Жизнь и становление',{exact:true}).isVisible());assert.equal(await page.getByText('Непринятая мечта',{exact:true}).count(),0);assert.equal(await page.locator('[data-growth=soul] img').count(),0);
 const localCalls=calls.length;const section=page.locator('[data-growth=periods]'),plot=section.getByRole('slider');
 assert.equal(await page.locator('.evolutionBranch .growthBar').count(),4);
 assert.equal(await page.locator('.growthFacet .growthPending').count(),1);
 assert.equal(await plot.locator('.growthSeriesA').count(),3);assert.equal(await plot.locator('.growthSeriesB').count(),2);
 const rect=await plot.boundingBox();await plot.click({position:{x:rect.width-2,y:rect.height/2}});
 await section.getByText('Помогло: сообщение №41 · ответ №40',{exact:true}).waitFor();
 await section.getByText('Не помогло: сообщение №47 · ответ №46',{exact:true}).waitFor();
 assert(!(await section.locator('.growthPoint').innerText()).includes('сообщение №40'));
 if(process.env.TEN_TEST_SCREENSHOT_DIR&&[390,1440].includes(width)){
   await plot.evaluate(e=>e.scrollIntoView({block:'center',behavior:'instant'}));
   await page.screenshot({path:path.join(process.env.TEN_TEST_SCREENSHOT_DIR,'ten-growth-chart-'+width+'.png')});
 }
 await plot.press('Home');await plot.press('ArrowRight');await section.getByText('Нет записей в выборке',{exact:true}).waitFor();
 await section.getByLabel('Период графика').selectOption('30');assert.equal(await plot.getAttribute('aria-valuemax'),'30');
 await plot.press('End');await section.getByText('Помогло: сообщение №41 · ответ №40',{exact:true}).waitFor();
 await section.getByLabel('Модель графика').selectOption('other/model');await plot.press('End');
 await section.getByText('Помогло: сообщение №87 · ответ №86',{exact:true}).waitFor();
 assert(!(await section.locator('.growthPoint').innerText()).includes('№41'));
 await section.getByLabel('Модель графика').selectOption('fake/model');
 await section.getByLabel('Показатель графика').selectOption('turns');await plot.press('End');
 await section.getByText('Обмены: сообщение №40',{exact:true}).waitFor();
 await page.emulateMedia({reducedMotion:'reduce'});assert.equal(await plot.evaluate(e=>getComputedStyle(e).animationName),'none');
 assert.equal(calls.length,localCalls);
 assert.equal(await page.locator('#memoryLedger img').count(),0);assert(await page.getByText('Не пройдена',{exact:true}).isVisible());assert(await page.getByText('Неизменный канон',{exact:true}).isVisible());
 await page.evaluate(()=>{window.growthChangeSamples=[];new MutationObserver(()=>{
   for(const node of document.querySelectorAll('.growthCountChanged strong'))
      window.growthChangeSamples.push([node.textContent,getComputedStyle(node).animationName]);
 }).observe(document.querySelector('.evolutionList'),{childList:true,subtree:true});});
 await page.locator('#experienceReview > summary').click();await page.getByText('Новая привычка из опыта',{exact:true}).waitFor();await page.getByText(habit.habitSources[0].quote,{exact:true}).waitFor();assert.equal(await page.locator('#experienceReview img').count(),0);await page.locator('#experienceReview').getByRole('button',{name:'В память: '+habit.text}).click();await page.waitForFunction(()=>!document.querySelector('#experienceReview'));assert(accepted);await page.getByText('Попробовать один вопрос',{exact:true}).waitFor();for(const key of ['trials','expanded','profile','soul','periods','stability','timeline','local-checks'])assert(await page.locator('details[data-growth='+key+']').evaluate(e=>e.open));await page.waitForFunction(()=>window.growthChangeSamples.some(([count,motion])=>count==='3'&&motion==='none'));await page.getByText('Хроника характера',{exact:true}).waitFor();
 assert(!await page.getByText(history[1].priorQuote,{exact:true}).isVisible());await page.getByText('Хроника характера',{exact:true}).click();
 await page.getByText(history[1].priorQuote,{exact:true}).waitFor();assert.equal(await page.locator('#memoryLedger img').count(),0);
 await page.getByText('Проверка формы: больше одного вопроса',{exact:true}).waitFor();await page.getByText('Отозвать урок',{exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('.lessonTrialCard'));assert(revoked);assert(!calls.includes('/api/send'));
 assert.deepEqual(await page.evaluate(()=>window.TenMemory.payload()),{});assert(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));assert.deepEqual(errors,[]);
 }finally{await context.close();}
}
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']});
try{for(const width of [320,390,1440])await test(browser,width);console.log('PASS 320/390/1440: keyboard and touch charts, verified date/metric/source, local-only refresh, accessible counts, reduced motion and exact-version revoke.');}finally{await browser.close();}})().catch(err=>{console.error(err);process.exitCode=1;});
