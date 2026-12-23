"""Explicit fictional correspondence. Only references/reading state, never a second copy of prose."""
from __future__ import annotations

import re
from cloudru import ChatError

LETTER_MIGRATION=(
    """CREATE TABLE queen_letters(
        answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        user_id INTEGER UNIQUE NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('personal','official')),
        seen INTEGER NOT NULL DEFAULT 0 CHECK(seen IN (0,1)),
        favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)))""",
    "CREATE INDEX queen_letters_unread ON queen_letters(seen,answer_id)",
    "CREATE INDEX queen_letters_chat ON queen_letters(cid,answer_id)",
    """CREATE TRIGGER queen_letter_source AFTER UPDATE OF content,role,conversation_id,model ON messages
       WHEN NEW.content IS NOT OLD.content OR NEW.role IS NOT OLD.role OR NEW.conversation_id IS NOT OLD.conversation_id OR NEW.model IS NOT OLD.model
       BEGIN DELETE FROM queen_letters WHERE answer_id=OLD.id OR user_id=OLD.id; END""",
    """CREATE TRIGGER queen_letter_receipt AFTER UPDATE OF answer_id,status ON chat_requests
       WHEN OLD.status='complete' AND (NEW.answer_id IS NOT OLD.answer_id OR NEW.status IS NOT OLD.status)
       BEGIN DELETE FROM queen_letters WHERE answer_id=OLD.answer_id; END""",
    """CREATE TRIGGER queen_letter_receipt_removed AFTER DELETE ON chat_requests WHEN OLD.status='complete'
       BEGIN DELETE FROM queen_letters WHERE answer_id=OLD.answer_id; END""",
)
_STORY=r'(?: (?:по|для) истории «[а-яa-z0-9][а-яa-z0-9 ,:–—-]{0,69}»)?'
_FRAME=r'(?:в нашей (?:сцене|истории)[:,]? )'
_WRITE=r'(?:напиши|пришли|составь) (?:мне )?(?:(личное|официальное) )?письмо'
_SENDER=r'(?:(?: от)? тэнмиюки| от королевы(?: тэнмиюки)?)'
_REPLY=re.compile(r'ответь на мое письмо в нашей истории\s*:\s*(\S[\s\S]{1,5999})',re.I)
_DIRECT=re.compile(_WRITE+_SENDER+_STORY+r'[.!]?',re.I)
_FICTION=re.compile(_FRAME+_WRITE+r'(?:'+_SENDER+r')?'+_STORY+r'[.!]?',re.I)

def letter_request(text):
    """Return a closed kind/reply pair; quoted examples and ordinary letters do not opt in."""
    if not isinstance(text,str) or len(text)>6400:return None
    s=text.strip().casefold().replace('ё','е')
    if _REPLY.fullmatch(s):return ('personal',True)
    if '\n' in s or '\r' in s:return None
    s=' '.join(s.split())
    m=_DIRECT.fullmatch(s) or _FICTION.fullmatch(s)
    if m:return ('official' if m[1]=='официальное' else 'personal',False)
    return None

def letter_hint(text):
    req=letter_request(text)
    if not req:return ''
    form=('Личное письмо: камерный голос, конкретная деталь и прямое обращение без обязательной романтики.'
        if req[0]=='personal' else 'Официальное письмо: уместный для двора титул, ясная цель, сдержанный голос; не подменяй письмо сценой.')
    source=('Ответь по существу именно на приведённое письмо. Не подменяй его вымышленным прошлым.' if req[1]
        else 'Если автор назвал историю, используй её название и только уже приведённые события; не заявляй о прочтении недоступных глав.')
    return ('Художественная переписка, не реальное послание. '+form+' '+source+
            ' Дай только само письмо: отдельное обращение, содержательный текст, в конце отдельная строка подписи «Тэнмиюка». '
            'Не обещай писать в фоне, не приписывай читателю чувства или обязанности.')

_GREETING=re.compile(r'^(?:дорог(?:ой|ая|ие|ие мои)|милый|милая|здравствуй(?:те)?|привет(?:ствую)?|добрый (?:день|вечер)|доброе утро|уважаем(?:ый|ая|ые)|достопочтенн(?:ый|ая|ые)|ваш[ае] (?:величество|светлость)|мой (?:друг|хозяин)|хозяин|друг мой|совету|членам совета|господ(?:а|ин|жа))\b',re.I)
_SIGN=re.compile(r'(?:[—–-]\s*)?(?:(?:твоя|ваша|королева|с уважением[,]?)\s+)?тэнмиюка[.!]?',re.I)

def is_letter(answer):
    if not isinstance(answer,str) or not 30<=len(answer)<=48000:return False
    lines=[x.strip() for x in answer.splitlines() if x.strip()]
    return (3<=len(lines) and len(lines[0])<=120 and bool(_GREETING.match(lines[0])) and
        bool(_SIGN.fullmatch(lines[-1])) and any(len(x)>=14 and sum(c.isalpha() for c in x)>=9 for x in lines[1:-1])
        and '```' not in answer and 'ключ скрыт' not in answer.casefold())

def record(con,cid,uid,aid,text,answer,*,secret=None):
    req=letter_request(text)
    if not req or not is_letter(answer):return
    from local_retrieval import _private
    if _private(text,secret) or _private(answer,secret):return
    con.execute('INSERT INTO queen_letters(answer_id,user_id,cid,kind) VALUES(?,?,?,?)',(aid,uid,cid,req[0]))

# Columns are invalidated immediately on any source edit or request removal. An
# exact currently configured secret also suppresses old sources on every view.
_FROM=""" FROM queen_letters l JOIN messages a ON a.id=l.answer_id JOIN messages u ON u.id=l.user_id """
def _where(secret):
    return (' WHERE instr(a.content,?)=0 AND instr(u.content,?)=0 ',[secret,secret]) if secret else (' WHERE 1=1 ',[])
def unread(con,secret=None):
    where,args=_where(secret)
    return con.execute("SELECT COUNT(*)"+_FROM+where+" AND l.seen=0",args).fetchone()[0]
def _meta(kind,seen,fav):return dict(kind=kind,read=bool(seen),favorite=bool(fav))
def flags(con,cid,entries,secret):
    ids=[m['messageId'] for m in entries if m.get('role')=='assistant' and 'messageId' in m]
    if not ids:return
    where,args=_where(secret)
    sql='SELECT l.answer_id,l.kind,l.seen,l.favorite'+_FROM+where+'AND l.cid=? AND l.answer_id IN ('+','.join('?'*len(ids))+')'
    by_id={i:_meta(k,s,f) for i,k,s,f in con.execute(sql,(*args,cid,*ids))}
    for m in entries:
        if m.get('messageId') in by_id:m['queenLetter']=by_id[m['messageId']]

def route(database,route,body,safe,secret):
    cid=body.get('id','')
    positive=lambda x:type(x) is int and 1<=x<=2**63-1
    if not isinstance(cid,str) or (cid and not re.fullmatch('[a-f0-9]{32}',cid)):raise ChatError('Некорректный диалог.')
    where,args=_where(secret)
    if route=='queen-letters':
        limit,before,favorites=body.get('limit',24),body.get('beforeId'),body.get('favorites',False)
        if type(limit) is not int or not 1<=limit<=50 or ('beforeId' in body and not positive(before)) or type(favorites) is not bool:
            raise ChatError('Некорректная страница писем.')
        if cid:where+=' AND l.cid=?';args.append(cid)
        if favorites:where+=' AND l.favorite=1'
        if before:where+=' AND l.answer_id<?';args.append(before)
        with database._connect() as con:
            con.execute('BEGIN')
            rows=con.execute('SELECT l.answer_id,l.cid,l.kind,l.seen,l.favorite,a.created_utc'+_FROM+where+' ORDER BY l.answer_id DESC LIMIT ?',(*args,limit+1)).fetchall()
            count=unread(con,secret)
        entries=[dict(conversationId=c,messageId=i,title=('Личное письмо Тэнмиюки' if k=='personal' else 'Официальное письмо Тэнмиюки'),createdAt=created,**_meta(k,s,f)) for i,c,k,s,f,created in rows[:limit]]
        return dict(entries=entries,more=len(rows)>limit,nextBeforeId=rows[limit-1][0] if len(rows)>limit else None,unreadCount=count)
    if safe:raise ChatError('Резервный режим доступен только для чтения.',403)
    mid=body.get('messageId');updates=[(col,body[k]) for k,col in [('read','seen'),('favorite','favorite')] if k in body]
    if not cid or not positive(mid) or not updates or any(type(v) is not bool for _,v in updates):raise ChatError('Укажите письмо и изменение.')
    with database._write() as con:
        where+=' AND l.answer_id=? AND l.cid=?'
        if not con.execute('SELECT 1'+_FROM+where,(*args,mid,cid)).fetchone():raise ChatError('Письмо недоступно.',404)
        con.execute('UPDATE queen_letters SET '+','.join(k+'=?' for k,_ in updates)+' WHERE answer_id=? AND cid=?',(*[v for _,v in updates],mid,cid))
        row=con.execute('SELECT kind,seen,favorite FROM queen_letters WHERE answer_id=? AND cid=?',(mid,cid)).fetchone()
        return dict(conversationId=cid,messageId=mid,**_meta(*row),unreadCount=unread(con,secret))
