"""Local public search history; exact opt-in monitoring, never a chat/model call."""
from __future__ import annotations
from datetime import datetime, timezone
import json
import re
import secrets
import sqlite3

import world_research as wr
from cloudru import ChatError
from local_retrieval import _private

KEEP=80
MAX_TOPICS=5
DAILY_QUOTA=3
_SPACING=8*3600
_DUR={'off':0,'daily':86400,'weekly':7*86400}
_LANG={'wiki-ru':'ru','wiki-en':'en','wiki-zh':'zh-CN','searxng':''}
MONITOR_MIGRATION=(
    """CREATE TABLE world_history(id INTEGER PRIMARY KEY AUTOINCREMENT,query TEXT NOT NULL,provider TEXT NOT NULL,
       destination TEXT NOT NULL,language TEXT NOT NULL,scope TEXT NOT NULL,checked_at TEXT NOT NULL,origin TEXT NOT NULL,
       sources_json TEXT NOT NULL,public_plan TEXT NOT NULL,complete INTEGER NOT NULL,prior_id INTEGER REFERENCES world_history(id) ON DELETE SET NULL,monitorable INTEGER NOT NULL)""",
    "CREATE INDEX world_history_scope ON world_history(scope,id)",
    """CREATE TABLE world_topics(id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL UNIQUE,
       query TEXT NOT NULL,provider TEXT NOT NULL,destination TEXT NOT NULL,language TEXT NOT NULL,
       schedule TEXT NOT NULL CHECK(schedule IN ('off','daily','weekly')),paused INTEGER NOT NULL DEFAULT 0,
       due REAL,checked_at TEXT,last_result TEXT NOT NULL DEFAULT 'new',receipt INTEGER REFERENCES world_history(id) ON DELETE SET NULL,
       reservation TEXT,change_receipt INTEGER REFERENCES world_history(id) ON DELETE SET NULL)""",
    "CREATE INDEX world_topics_due ON world_topics(paused,due)",
    """CREATE TABLE world_quota(day TEXT PRIMARY KEY NOT NULL,attempts INTEGER NOT NULL,last_at REAL NOT NULL)""",
)

def _clock():return datetime.now().astimezone()
def _iso(ts):return datetime.fromtimestamp(ts,timezone.utc).isoformat(timespec='seconds') if ts is not None else None
def _id(x):return type(x) is int and 0<x<=2**63-1
def _scoped(query,p,d,l,extra=None):
    return wr._hash(query,p,d,l,extra)
def _dump(v):return json.dumps(v,separators=(',',':'),ensure_ascii=False)
_COLUMNS='id,query,provider,destination,language,scope,checked_at,origin,sources_json,prior_id,monitorable,public_plan,complete'
_TOPIC='id,query,provider,destination,language,schedule,paused,due,checked_at,last_result,receipt,change_receipt'
def _topic(r):
    i,q,p,d,l,s,paused,due,checked,result,receipt,change=r
    return dict(topicId=i,query=q,provider=p,destination=d,language=l,schedule=s,
        status='paused' if paused else ('favorite' if s=='off' else 'active'),nextCheckAt=_iso(due) if not paused else None,
        lastCheckedAt=checked,lastStatus=result,lastHistoryId=receipt,lastChangeHistoryId=change)
def _safe_scope(q,d,secret):
    return not _private(q,secret) and not _private(d,secret)
def _sources(rows,secret):
    output=[];seen=set()
    for r in rows[:15]:
        if not isinstance(r,dict):continue
        url=wr._safe_url(r.get('url'),secret)
        if not url or url in seen:continue
        record={}
        for k,lim in [('title',180),('excerpt',4000),('publisher',260),('sourceDate',64),('dateKind',48),('kind',48)]:
            v=r.get(k)
            if k=='sourceDate' and v is None:record[k]=None;continue
            if not isinstance(v,str) or _private(v,secret):break
            record[k]=v[:lim]
        else:
            record['url']=url;seen.add(url);output.append(record)
    return output
def _norm(s):return ' '.join(s.split()) if isinstance(s,str) else s
def _changes(prior,current):
    diff=[]
    if prior is not None:
        old={x['url']:x for x in prior};new={x['url']:x for x in current}
        for u in sorted(set(old)|set(new)):
            a,b=old.get(u),new.get(u)
            if a and b and all(_norm(a.get(k))==_norm(b.get(k)) for k in ('title','excerpt','kind','sourceDate','dateKind')):continue
            diff.append(dict(type='added' if not a else 'removed' if not b else 'changed',url=u,before=a,after=b))
    return dict(baseline=prior is None,**{k:sum(item['type']==k for item in diff) for k in ('added','removed','changed')}),diff

def _entry(con,row,secret,details):
    i,q,p,d,l,_,at,o,raw,prior,can,public_plan,complete=row
    if not _safe_scope(q,d,secret):return None
    src=_sources(json.loads(raw),secret)
    before=con.execute('SELECT sources_json FROM world_history WHERE id=?',(prior,)).fetchone() if prior else None
    counts,diff=_changes(_sources(json.loads(before[0]),secret) if before else None,src)
    return dict(historyId=i,query=q,provider=p,destination=d,language=l,checkedAt=at,origin=o,sourceCount=len(src),
                monitorable=bool(can),complete=bool(complete),changes=counts,**({'sources':src,'diff':diff,'plan':json.loads(public_plan)} if details else {}))

def _insert(con,scope,q,p,d,l,checked,origin,src,can,*,plan=None,complete=True):
    prev=con.execute('SELECT id FROM world_history WHERE scope=? AND complete=1 ORDER BY id DESC LIMIT 1',(scope,)).fetchone() if complete else None
    hid=con.execute("""INSERT INTO world_history(query,provider,destination,language,scope,checked_at,origin,sources_json,prior_id,monitorable,public_plan,complete)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(q,p,d,l,scope,checked,origin,_dump(src),prev[0] if prev else None,can,_dump(plan),complete)).lastrowid
    con.execute('DELETE FROM world_history WHERE id<coalesce((SELECT id FROM world_history ORDER BY id DESC LIMIT 1 OFFSET ?),0)',(KEEP-1,))
    return hid

def record_search(db,result,secret=None,*,planned=False):
    """Only allowlisted *outbound* terms and public results. No request body,
    private prompt, model IDs, selected files, chat ID or consent tokens."""
    p=result['provider'];d=result['destination']
    l=result.get('language') or _LANG.get(p,'')
    spec=None;complete=True;single=p in _LANG
    if planned:
        original=result.get('plan',{})
        # Only terms actually approved for the provider. The plan's 'query'
        # can be raw user prose DIFFERENT from the outbound 'queries' array.
        queries=[wr._query(x,secret) for x in original['queries']]
        if not 1<=len(queries)<=3:raise ChatError("Некорректный публичный план.")
        spec={k:original[k] for k in ('language','timeRange','domain','intent')}
        spec['queries']=queries
        q=' / '.join(queries)
        attempted=result.get('attempts',[])
        complete=len(attempted)==len(queries) and all(a.get('status')=='ok' for a in attempted)
        single=single and complete and len(queries)==1 and not spec['timeRange'] and not spec['domain'] and spec['intent']=='general'
    else:q=wr._query(result.get('query'),secret)
    if not _safe_scope(q,d,secret):raise ChatError("Публичная история недоступна для закрытых данных.",403)
    src=_sources(result['results'],secret)
    with db._write() as con:
        hid=_insert(con,_scoped(q,p,d,l,None if single else spec),q,p,d,l,result['checkedAt'],'manual',src,single,plan=spec,complete=complete)
    return hid

def record_auto(db,result,secret=None):
    """Store only the explicitly shown public steps actually attempted; never schedule a multi-provider plan."""
    plan=result['plan'];attempts=result['attempts'];steps=plan['steps']
    if len(steps)!=len(attempts) or not 1<=len(steps)<=6:raise ChatError('Некорректный публичный план.')
    public=[];complete=True
    for step,attempt in zip(steps,attempts):
        if any(step[k]!=attempt[k] for k in ('provider','query','destination')):raise ChatError('Некорректная попытка поиска.')
        if attempt['status']=='skipped':continue
        q=wr._query(step['query'],secret);d=step['destination']
        if not _safe_scope(q,d,secret):raise ChatError('Закрытые данные.')
        public.append(dict(query=q,provider=step['provider'],destination=d,language=step['language'],category=step['category'],domain=step['domain'],timeRange=step['timeRange'],status=attempt['status'],**({'city':step['city']} if step.get('city') else {})))
        complete=complete and attempt['status']=='ok'
    if not public:raise ChatError('Нет выполненных запросов.')
    q=' / '.join(dict.fromkeys(x['query'] for x in public));spec=dict(category=plan['category'],steps=public)
    # Scope is the planned set, not status; a failed check must not replace the previous complete baseline.
    scope=wr._hash('multi',plan['language'],plan['category'],[dict({k:st[k] for k in ('query','provider','destination','language','category','domain','timeRange')},**({'city':st['city']} if st.get('city') else {})) for st in steps])
    with db._write() as con:
        return _insert(con,scope,q,'multi','multiple',plan['language'],result['checkedAt'],'manual',_sources(result['results'],secret),False,plan=spec,complete=complete)

def record_read(db,result,source_id,secret=None):
    """Only the one article actually read; don't re-label other search
    snippets or send its address to a provider. Shallow/deep are separate."""
    selected=next((r for r in result['results'] if r['id']==source_id and r['kind'] in ('page-extract','pdf-extract')),None)
    if not selected:raise ChatError("Нет подтверждённого отрывка страницы.")
    rows=_sources([selected],secret)
    if not rows:raise ChatError("В отрывке закрытые данные.")
    row=rows[0];page=row['url'];p=result['provider'];l=result.get('language') or _LANG.get(p,'')
    # A direct page fetch transmitted its public URL, not a possibly private
    # original question. Use the already public page title as display label.
    q=row['title'];depth=selected.get('deep') is True
    scope=wr._hash('read',page,depth)
    with db._write() as con:
        return _insert(con,scope,q,p,page,l,result['checkedAt'],'read',rows,False,plan={'readURL':page,'deep':depth})

def pause_changed(db,world):
    """Changing the configured SearXNG endpoint is not consent for the new host."""
    dest=world._config()['endpoint']
    with db._write() as con:
        con.execute("""UPDATE world_topics SET paused=1,last_result='paused',reservation=NULL
            WHERE provider='searxng' AND schedule!='off' AND destination!=?""",(dest,))

def handle(db,world,route,body,*,safe,offline,secret=None,now=None):
    moment=now or _clock(); day=moment.date().isoformat()
    if route=='world-history':
        single=body.get('historyId'); limit=body.get('limit',20); before=body.get('beforeId')
        if ('historyId'in body and not _id(single) or 'beforeId'in body and not _id(before) or type(limit) is not int or not 1<=limit<=30):
            raise ChatError("Проверьте страницу истории.")
        with db._connect() as con:
            con.execute('BEGIN')
            if single:
                r=con.execute('SELECT '+_COLUMNS+' FROM world_history WHERE id=?',(single,)).fetchone()
                v=_entry(con,r,secret,True) if r else None
                if not v:raise ChatError("История поиска недоступна.",404)
                return {'entry':v}
            q='SELECT '+_COLUMNS+' FROM world_history'+(' WHERE id<?' if before else '')+' ORDER BY id DESC LIMIT ?'
            rows=con.execute(q,([before] if before else [])+[limit+1]).fetchall()
            return dict(entries=[x for r in rows[:limit] if (x:=_entry(con,r,secret,False))],retention=KEEP,
                        more=len(rows)>limit,nextBeforeId=rows[limit-1][0] if len(rows)>limit else None)
    if route=='world-topics':
        with db._connect() as con:
            con.execute('BEGIN')
            today=con.execute('SELECT attempts FROM world_quota WHERE day=?',(day,)).fetchone()
            rows=con.execute('SELECT '+_TOPIC+' FROM world_topics ORDER BY id').fetchall()
            return dict(topics=[_topic(r) for r in rows if _safe_scope(r[1],r[3],secret)],maxTopics=MAX_TOPICS,
                        maxChecksPerDay=DAILY_QUOTA,checksToday=today[0] if today else 0)
    if safe:raise ChatError("Резервный режим доступен только для чтения.",403)
    if body.get('confirmed') is not True:raise ChatError('Нужно явно подтвердить локальное изменение.',403)
    if route in {'world-history-delete','world-topic-remove'}:
        k,t=('historyId','world_history') if route=='world-history-delete' else ('topicId','world_topics')
        i=body.get(k)
        if not _id(i):raise ChatError('Укажите сохранённую запись.')
        with db._write() as con:
            if not con.execute('DELETE FROM '+t+' WHERE id=?',(i,)).rowcount:raise ChatError('Запись не найдена.',404)
        return {'removed':True}
    if route!='world-topic-save':raise ChatError('Неизвестный маршрут.',404)
    s=body.get('schedule')
    if not isinstance(s,str) or s not in _DUR or ('topicId' in body)==('historyId' in body):raise ChatError('Укажите тему, источник и расписание.')
    if offline and s!='off':raise ChatError('В автономном режиме можно сохранить тему без наблюдения.',403)
    with db._write() as con:
        key=body.get('topicId',body.get('historyId'))
        if not _id(key):raise ChatError('Укажите источник согласия.')
        if 'topicId' in body:r=con.execute('SELECT scope,query,provider,destination,language,1 FROM world_topics WHERE id=?',(key,)).fetchone()
        else:r=con.execute('SELECT scope,query,provider,destination,language,monitorable FROM world_history WHERE id=?',(key,)).fetchone()
        if not r:raise ChatError('Исходная запись удалена.',404)
        scope,q,p,d,l,can=r
        if not can or not _safe_scope(q,d,secret) or any(body.get(k)!=v for k,v in [('query',q),('provider',p),('destination',d),('language',l)]):
            raise ChatError('Настройки не совпадают с показанным одиночным поиском.',409)
        if s!='off' and world._destination(p)!=d:raise ChatError('Адрес изменился. Сначала выполните новый подтверждённый поиск.',409)
        if not con.execute('SELECT 1 FROM world_topics WHERE scope=?',(scope,)).fetchone() and con.execute('SELECT count(*) FROM world_topics').fetchone()[0]>=MAX_TOPICS:
            raise ChatError('Можно сохранить не больше пяти тем.',409)
        con.execute("""INSERT INTO world_topics(scope,query,provider,destination,language,schedule,due,receipt)
               VALUES(?,?,?,?,?,?,?,(SELECT max(id) FROM world_history WHERE scope=?))
               ON CONFLICT(scope) DO UPDATE SET schedule=excluded.schedule,paused=0,due=excluded.due,
                   reservation=NULL,last_result='new' WHERE world_topics.schedule!=excluded.schedule OR world_topics.paused=1""",
            (scope,q,p,d,l,s,moment.timestamp()+_DUR[s] if s!='off' else None,scope))
        return dict(topic=_topic(con.execute('SELECT '+_TOPIC+' FROM world_topics WHERE scope=?',(scope,)).fetchone()))

def tick(db,world,*,secret_get=lambda:None,offline=False,safe=False,now=None):
    """One bounded GET at most. Reserve quota *and next due* before I/O, so
    a failure, lost response or process restart never retries that occurrence."""
    if offline or safe:return
    moment=now or _clock();ts=moment.timestamp();day=moment.date().isoformat()
    due=" FROM world_topics WHERE paused=0 AND schedule!='off' AND due<=? ORDER BY due,id LIMIT 1"
    with db._connect() as con:
        if not con.execute('SELECT 1'+due,(ts,)).fetchone():return
    secret=secret_get()
    with db._write() as con:
        row=con.execute('SELECT id,scope,query,provider,destination,language,schedule'+due,(ts,)).fetchone()
        if not row:return
        i,scope,q,p,d,l,s=row
        try:
            if not _safe_scope(q,d,secret) or world._destination(p)!=d:raise ChatError('scope',403)
            wr._query(q,secret)
        except (ValueError,ChatError):
            con.execute("UPDATE world_topics SET paused=1,last_result='paused',reservation=NULL WHERE id=?",(i,))
            return
        quota=con.execute('SELECT attempts FROM world_quota WHERE day=?',(day,)).fetchone()
        previous=con.execute('SELECT max(last_at) FROM world_quota').fetchone()[0]
        if (quota and quota[0]>=DAILY_QUOTA) or (previous is not None and ts-previous<_SPACING):return
        con.execute("""INSERT INTO world_quota VALUES(?,1,?) ON CONFLICT(day) DO UPDATE SET
                    attempts=attempts+1,last_at=excluded.last_at""",(day,ts))
        con.execute('DELETE FROM world_quota WHERE day<(SELECT min(day) FROM (SELECT day FROM world_quota ORDER BY day DESC LIMIT 35))')
        token=secrets.token_hex(16)
        con.execute("UPDATE world_topics SET reservation=?,due=?,checked_at=?,last_result='attempted' WHERE id=?",
                    (token,ts+_DUR[s],_iso(ts),i))
    try:
        # Revocation before dispatch: do not contact the removed/changed topic.
        with db._connect() as con:
            if not con.execute('SELECT 1 FROM world_topics WHERE id=? AND reservation=?',(i,token)).fetchone():return
        if world._destination(p)!=d:
            pause_changed(db,world);return
        result=world.monitor_search(q,p,d,l or None,secret=secret)
        src=_sources(result['results'],secret)
        with db._write() as con:
            if not con.execute('SELECT 1 FROM world_topics WHERE id=? AND reservation=?',(i,token)).fetchone():return
            hid=_insert(con,scope,q,p,d,l,_iso(ts),'monitor',src,True)
            h=con.execute('SELECT '+_COLUMNS+' FROM world_history WHERE id=?',(hid,)).fetchone()
            details=_entry(con,h,secret,False)['changes']
            result='changed' if any(details[k] for k in ('added','removed','changed')) else 'checked'
            con.execute("UPDATE world_topics SET last_result=?,receipt=?,reservation=NULL,change_receipt=CASE WHEN ?='changed' THEN ? ELSE change_receipt END WHERE id=?",(result,hid,result,hid,i))
    except (ChatError,OSError,ValueError,KeyError,TypeError):
        with db._write() as con:con.execute("UPDATE world_topics SET last_result='failed',reservation=NULL WHERE id=? AND reservation=?",(i,token))
