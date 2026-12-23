"""Explicit fictional correspondence. Only references/reading state, never a second copy of prose."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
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
# Historical letters are not reinterpreted or linked. Deleting/editing a
# source erases only its edges; an independently committed reply survives.
CORRESPONDENCE_MIGRATION=(
    """CREATE TABLE queen_letter_replies(
        answer_id INTEGER PRIMARY KEY REFERENCES queen_letters(answer_id) ON DELETE CASCADE,
        source_id INTEGER NOT NULL REFERENCES queen_letters(answer_id) ON DELETE CASCADE,
        CHECK(source_id<answer_id))""",
    "CREATE INDEX queen_letter_reply_source ON queen_letter_replies(source_id)",
)
# A separate local mailbox, *not* fabricated chat messages. The combined
# archive uses a monotonic cursor: same timestamps or backward clocks cannot
# cause missing/repeated rows across pages. Old model-only cursors still work.
POST_MIGRATION=(
    """CREATE TABLE queen_post_schedule(id INTEGER PRIMARY KEY CHECK(id=1),
        morning INTEGER NOT NULL DEFAULT 1 CHECK(morning IN (0,1)),
        evening INTEGER NOT NULL DEFAULT 1 CHECK(evening IN (0,1)),slot_watermark INTEGER)""",
    "INSERT INTO queen_post_schedule(id) VALUES(1)",
    """CREATE TABLE queen_post(id INTEGER PRIMARY KEY AUTOINCREMENT,local_day TEXT NOT NULL,
        slot TEXT NOT NULL CHECK(slot IN ('morning','evening')),created_utc TEXT NOT NULL,
        subject TEXT NOT NULL,body TEXT NOT NULL,seen INTEGER NOT NULL DEFAULT 0 CHECK(seen IN (0,1)),
        favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)),UNIQUE(local_day,slot))""",
    "CREATE INDEX queen_post_unread ON queen_post(seen,id)",
    """CREATE TABLE queen_mail_order(seq INTEGER PRIMARY KEY AUTOINCREMENT,
        answer_id INTEGER UNIQUE REFERENCES queen_letters(answer_id) ON DELETE CASCADE,
        post_id INTEGER UNIQUE REFERENCES queen_post(id) ON DELETE CASCADE,
        CHECK((answer_id IS NULL) != (post_id IS NULL)))""",
    "INSERT INTO queen_mail_order(answer_id) SELECT answer_id FROM queen_letters ORDER BY answer_id",
    """CREATE TRIGGER queen_post_order AFTER INSERT ON queen_post
       BEGIN INSERT INTO queen_mail_order(post_id) VALUES(NEW.id); END""",
    """CREATE TRIGGER queen_letter_order AFTER INSERT ON queen_letters
       BEGIN INSERT INTO queen_mail_order(answer_id) VALUES(NEW.answer_id); END""",
)
# Widen the existing mailbox slot constraint without changing any published
# local IDs, archive cursors or AUTOINCREMENT watermarks. Existing notes never
# backfill anniversary letters. All migration steps share one SQLite transaction.
SPECIAL_POST_MIGRATION=(
    "ALTER TABLE queen_post_schedule ADD COLUMN special INTEGER NOT NULL DEFAULT 1 CHECK(special IN (0,1))",
    "CREATE TEMP TABLE saved_post_order AS SELECT seq,post_id FROM queen_mail_order WHERE post_id IS NOT NULL",
    "CREATE TEMP TABLE saved_post_high AS SELECT seq FROM sqlite_sequence WHERE name='queen_post'",
    """CREATE TABLE queen_post_new(id INTEGER PRIMARY KEY AUTOINCREMENT,local_day TEXT NOT NULL,
        slot TEXT NOT NULL CHECK(slot IN ('morning','evening','special')),created_utc TEXT NOT NULL,
        subject TEXT NOT NULL,body TEXT NOT NULL,seen INTEGER NOT NULL DEFAULT 0 CHECK(seen IN (0,1)),
        favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)),UNIQUE(local_day,slot))""",
    "INSERT INTO queen_post_new SELECT * FROM queen_post",
    "DROP TABLE queen_post",
    "ALTER TABLE queen_post_new RENAME TO queen_post",
    "UPDATE sqlite_sequence SET seq=max(seq,coalesce((SELECT seq FROM saved_post_high),0)) WHERE name='queen_post'",
    "INSERT INTO queen_mail_order(seq,post_id) SELECT seq,post_id FROM saved_post_order",
    "DROP TABLE saved_post_order","DROP TABLE saved_post_high",
    "CREATE INDEX queen_post_unread ON queen_post(seen,id)",
    """CREATE TRIGGER queen_post_order AFTER INSERT ON queen_post
       BEGIN INSERT INTO queen_mail_order(post_id) VALUES(NEW.id); END""",
    """CREATE TABLE queen_special_receipts(local_day TEXT PRIMARY KEY NOT NULL,
        event_message_id INTEGER UNIQUE REFERENCES messages(id) ON DELETE SET NULL,
        mark_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
        note_id TEXT REFERENCES memory_notes(id) ON DELETE SET NULL,
        candidate_id TEXT REFERENCES experience_candidates(id) ON DELETE SET NULL,
        post_id INTEGER UNIQUE REFERENCES queen_post(id) ON DELETE SET NULL)""",
    "CREATE INDEX special_mark ON queen_special_receipts(mark_message_id)",
    "CREATE INDEX special_note ON queen_special_receipts(note_id)",
    "CREATE INDEX special_candidate ON queen_special_receipts(candidate_id)",
    """CREATE TRIGGER special_changed_message AFTER UPDATE OF content,role,conversation_id,model ON messages
       WHEN OLD.content IS NOT NEW.content OR OLD.role IS NOT NEW.role OR OLD.conversation_id IS NOT NEW.conversation_id OR OLD.model IS NOT NEW.model
       BEGIN DELETE FROM queen_post WHERE id IN (SELECT post_id FROM queen_special_receipts WHERE event_message_id=OLD.id OR mark_message_id=OLD.id); END""",
    """CREATE TRIGGER special_changed_note AFTER UPDATE OF version,text,kind,source_id ON memory_notes
       BEGIN DELETE FROM queen_post WHERE id IN (SELECT post_id FROM queen_special_receipts WHERE note_id=OLD.id); END""",
    """CREATE TRIGGER special_changed_experience AFTER UPDATE OF status,memory_id,note_version,superseded,closed ON experience_candidates
       BEGIN DELETE FROM queen_post WHERE id IN (SELECT post_id FROM queen_special_receipts WHERE candidate_id=OLD.id); END""",
    """CREATE TRIGGER special_missing_source AFTER DELETE ON experience_sources
       WHEN OLD.message_id IN (SELECT mark_message_id FROM queen_special_receipts WHERE candidate_id=OLD.candidate_id)
       BEGIN DELETE FROM queen_post WHERE id IN (SELECT post_id FROM queen_special_receipts WHERE candidate_id=OLD.candidate_id); END""",
    """CREATE TRIGGER special_source_lost AFTER UPDATE OF candidate_id,note_id,event_message_id,mark_message_id ON queen_special_receipts
       WHEN NEW.candidate_id IS NULL OR NEW.note_id IS NULL OR NEW.event_message_id IS NULL OR NEW.mark_message_id IS NULL
       BEGIN DELETE FROM queen_post WHERE id=NEW.post_id; END""",
)

_REPLY_PREFIX=re.compile(r"Ответь на письмо Тэнмиюки №([1-9][0-9]{0,18}):(?:\r?\n|$)")
_POSITIVE=lambda v:type(v) is int and 1<=v<=2**63-1

def reply_id(text):
    """Only our specific reserved first line establishes an attachment request."""
    if not isinstance(text,str) or not text.startswith("Ответь на письмо Тэнмиюки №"):return None
    m=_REPLY_PREFIX.match(text)
    if not m:
        # Ordinary text mentioning a numbered letter is not an attachment.
        # Reject a malformed generated-looking header instead of silently sending it.
        if re.match(r"Ответь на письмо Тэнмиюки №[^:\n]{1,128}:(?:\r?\n|$)",text):
            raise ChatError("Проверьте первую строку ответа на письмо.")
        return None
    if not _POSITIVE(int(m[1])):raise ChatError("Проверьте первую строку ответа на письмо.")
    if not text[m.end():].strip():raise ChatError("После номера письма напишите свой ответ.")
    return int(m[1])

_STORY=r'(?: (?:по|для) истории «[а-яa-z0-9][а-яa-z0-9 ,:–—-]{0,69}»)?'
_FRAME=r'(?:в нашей (?:сцене|истории)[:,]? )'
_WRITE=r'(?:напиши|пришли|составь) (?:мне )?(?:(личное|официальное) )?письмо'
_SENDER=r'(?:(?: от)? тэнмиюки| от королевы(?: тэнмиюки)?)'
_REPLY=re.compile(r'ответь на мое письмо в нашей истории\s*:\s*(\S[\s\S]{1,5999})',re.I)
_DIRECT=re.compile(_WRITE+_SENDER+_STORY+r'[.!]?',re.I)
_FICTION=re.compile(_FRAME+_WRITE+r'(?:'+_SENDER+r')?'+_STORY+r'[.!]?',re.I)

def letter_request(text):
    """Return a closed kind/reply pair; quoted examples and ordinary letters do not opt in."""
    if not isinstance(text,str):return None
    try:
        if reply_id(text):return ('personal',True)
    except ChatError:
        return None  # arbitrary indexed transcript is not an API command
    if len(text)>6400:return None
    s=text.strip().casefold().replace('ё','е')
    if _REPLY.fullmatch(s):return ('personal',True)
    if '\n' in s or '\r' in s:return None
    s=' '.join(s.split())
    m=_DIRECT.fullmatch(s) or _FICTION.fullmatch(s)
    if m:return ('official' if m[1]=='официальное' else 'personal',False)
    return None

def letter_hint(text,source_kind=None):
    req=letter_request(text)
    if not req:return ''
    form=('Личное письмо: камерный голос, конкретная деталь и прямое обращение без обязательной романтики.'
        if (source_kind or req[0])=='personal' else 'Официальное письмо: уместный для двора титул, ясная цель, сдержанный голос; не подменяй письмо сценой.')
    source=('Ответь по существу именно на приведённое письмо. Не подменяй его вымышленным прошлым.' if req[1]
        else 'Если автор назвал историю, используй её название и только уже приведённые события; не заявляй о прочтении недоступных глав.')
    voice=(' Спокойная гордость Тэнмиюки слышна в её выборе слов, а не в перечне титулов. '
           'Одна уместная ироничная деталь лучше обязательной шутки; не повторяй одно и то же начало или обращение. '
           'Если общее событие не дано автором, не выдавай его за ваше воспоминание.')
    return ('Художественная переписка, не реальное послание. '+form+' '+source+voice+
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

def record(con,cid,uid,aid,text,answer,*,secret=None,reply=None):
    req=letter_request(text)
    if not req or not is_letter(answer):return
    from local_retrieval import _private
    if _private(text,secret) or _private(answer,secret):return
    parent=reply_id(text)
    if parent and (not reply or reply.get('conversationId')!=cid or reply.get('messageId')!=parent):return
    con.execute('INSERT INTO queen_letters(answer_id,user_id,cid,kind) VALUES(?,?,?,?)',(aid,uid,cid,reply['kind'] if parent else req[0]))
    if parent:
        # A local edit after provider invocation can invalidate the original.
        # Keep the new letter without an orphan or a link to a different source.
        con.execute("""INSERT INTO queen_letter_replies(answer_id,source_id)
                       SELECT ?,answer_id FROM queen_letters WHERE answer_id=? AND cid=?""",(aid,parent,cid))

# Columns are invalidated immediately on any source edit or request removal. An
# exact currently configured secret also suppresses old sources on every view.
_FROM=""" FROM queen_letters l JOIN messages a ON a.id=l.answer_id JOIN messages u ON u.id=l.user_id """
def _where(secret):
    return (' WHERE instr(a.content,?)=0 AND instr(u.content,?)=0 ',[secret,secret]) if secret else (' WHERE 1=1 ',[])
def unread(con,secret=None,*,scheduled=False):
    where,args=_where(secret)
    return (con.execute("SELECT COUNT(*)"+_FROM+where+" AND l.seen=0",args).fetchone()[0]
            + (con.execute("SELECT count(*) FROM queen_post WHERE seen=0").fetchone()[0] if scheduled else 0))
def _meta(kind,seen,fav):return dict(kind=kind,read=bool(seen),favorite=bool(fav))
def _subject(prose,kind):
    """First body sentence, shortened locally. Never infer a topic from other letters."""
    lines=[x.strip() for x in prose.splitlines() if x.strip()]
    fallback='Письмо совета' if kind=='official' else 'Личное письмо'
    for line in lines[1:-1]:
        line=re.sub(r'^тема\s*:\s*','',line,flags=re.I)
        line=' '.join(line.split()).strip('*_# ')
        if len(line)<9:continue
        sentence=re.split(r'(?<=[.!?…])\s+',line,maxsplit=1)[0].rstrip('.')
        if len(sentence)<=72:return sentence
        cut=sentence[:71]
        if ' ' in cut[35:]:cut=cut.rsplit(' ',1)[0]
        return cut.rstrip(' ,:;–—-')+'…'
    return fallback

def _parents(con,ids,cid,secret):
    if not ids:return {}
    where,args=_where(secret)
    # Both letters are valid; changing the active key also hides old parents.
    sql='SELECT e.answer_id,e.source_id'+_FROM+' JOIN queen_letter_replies e ON e.source_id=l.answer_id '+where
    if cid:sql+=' AND l.cid=?';args.append(cid)
    sql+=' AND e.answer_id IN ('+','.join('?'*len(ids))+')'
    return dict(con.execute(sql,(*args,*ids)))

def _digest(cid,mid,kind,model,prose):
    h=hashlib.sha256()
    for part in (cid,str(mid),kind,model,prose):
        value=part.encode('utf-8')
        h.update(len(value).to_bytes(8,'big'));h.update(value)
    return h.hexdigest()

def preview(database,cid,mid,secret,model=None):
    if not isinstance(cid,str) or not re.fullmatch('[a-f0-9]{32}',cid) or not _POSITIVE(mid):
        raise ChatError('Укажите диалог и номер письма.')
    where,args=_where(secret)
    with database._connect() as con:
        row=con.execute('SELECT l.kind,a.content,a.model,a.created_utc'+_FROM+where+
                        ' AND l.cid=? AND l.answer_id=?',(*args,cid,mid)).fetchone()
    if not row:raise ChatError('Исходное письмо удалено, изменено или недоступно в этом диалоге.',404)
    kind,prose,source_model,date=row
    if model is not None and model!=source_model:raise ChatError('Для ответа выберите ту же модель, которая написала это письмо.',409)
    return dict(source=dict(conversationId=cid,messageId=mid,digest=_digest(cid,mid,kind,source_model,prose),
                            kind=kind,subject=_subject(prose,kind),createdAt=date),text=prose)

def attached(database,cid,text,body,model,secret):
    mid=reply_id(text)
    if not mid:
        if 'letterReply' in body or 'letterReplyConfirmed' in body:raise ChatError('Ссылка на письмо не соответствует первой строке ответа.',409)
        return None
    if not body.get('requestId') or body.get('letterReplyConfirmed') is not True:
        raise ChatError('Сначала подтвердите отправку точного текста исходного письма.',403)
    ref=body.get('letterReply')
    if not isinstance(ref,dict) or not _POSITIVE(ref.get('messageId')) or ref['messageId']!=mid or ref.get('conversationId')!=cid:
        raise ChatError('Ссылка на письмо не соответствует диалогу и номеру.',409)
    selected=preview(database,cid,mid,secret,model)
    if ref.get('digest')!=selected['source']['digest']:
        raise ChatError('Текст письма изменился. Откройте предварительный просмотр снова.',409)
    return selected

def flags(con,cid,entries,secret):
    ids=[m['messageId'] for m in entries if m.get('role')=='assistant' and 'messageId' in m]
    if not ids:return
    where,args=_where(secret)
    sql='SELECT l.answer_id,l.kind,l.seen,l.favorite,a.created_utc,a.content'+_FROM+where+'AND l.cid=? AND l.answer_id IN ('+','.join('?'*len(ids))+')'
    parents=_parents(con,ids,cid,secret)
    by_id={i:dict(**_meta(k,s,f),subject=_subject(prose,k),createdAt=dt,**({'replyTo':parents[i]} if i in parents else {}))
           for i,k,s,f,dt,prose in con.execute(sql,(*args,cid,*ids))}
    for m in entries:
        if m.get('messageId') in by_id:m['queenLetter']=by_id[m['messageId']]

def route(database,route,body,safe,secret):
    cid=body.get('id','')
    positive=lambda x:type(x) is int and 1<=x<=2**63-1
    if not isinstance(cid,str) or (cid and not re.fullmatch('[a-f0-9]{32}',cid)):raise ChatError('Некорректный диалог.')
    if route in {'queen-post-settings','queen-post-open','queen-schedule-status'} or route=='queen-letter' and 'localLetterId' in body:
        return _post_route(database,route,body,safe,secret)
    if 'includeScheduled' in body and type(body['includeScheduled']) is not bool:raise ChatError('Некорректный выбор архива.')
    where,args=_where(secret)
    if route=='queen-letter-preview':
        if ('text' in body)==('messageId' in body):raise ChatError('Укажите либо черновик ответа, либо номер письма.')
        if 'text' in body and (not isinstance(body['text'],str) or len(body['text'])>12000):raise ChatError('Некорректный черновик ответа.')
        mid=reply_id(body['text']) if 'text' in body else body['messageId']
        if mid is None and 'text' in body:return {'source':None,'text':''}
        return preview(database,cid,mid,secret,body.get('model'))
    if route=='queen-letters':
        limit,before,favorites=body.get('limit',24),body.get('beforeId'),body.get('favorites',False)
        if type(limit) is not int or not 1<=limit<=50 or ('beforeId' in body and not positive(before)) or type(favorites) is not bool:
            raise ChatError('Некорректная страница писем.')
        unread_only=body.get('unread',False)
        if type(unread_only) is not bool:raise ChatError('Некорректный фильтр непрочитанных писем.')
        if body.get('includeScheduled') is True:
            return _combined(database,cid,limit,before,favorites,unread_only,secret)
        if unread_only:where+=' AND l.seen=0'
        if cid:where+=' AND l.cid=?';args.append(cid)
        if favorites:where+=' AND l.favorite=1'
        if before:where+=' AND l.answer_id<?';args.append(before)
        with database._connect() as con:
            con.execute('BEGIN')
            rows=con.execute('SELECT l.answer_id,l.cid,l.kind,l.seen,l.favorite,a.created_utc,a.content'+_FROM+where+' ORDER BY l.answer_id DESC LIMIT ?',(*args,limit+1)).fetchall()
            parents=_parents(con,[r[0] for r in rows[:limit]],cid,secret)
            count=unread(con,secret)
        entries=[dict(conversationId=c,messageId=i,title=('Личное письмо Тэнмиюки' if k=='personal' else 'Официальное письмо Тэнмиюки'),createdAt=created,subject=_subject(prose,k),**_meta(k,s,f),**({'replyTo':parents[i]} if i in parents else {})) for i,c,k,s,f,created,prose in rows[:limit]]
        return dict(entries=entries,more=len(rows)>limit,nextBeforeId=rows[limit-1][0] if len(rows)>limit else None,unreadCount=count)
    if safe:raise ChatError('Резервный режим доступен только для чтения.',403)
    mid=body.get('messageId');updates=[(col,body[k]) for k,col in [('read','seen'),('favorite','favorite')] if k in body]
    if not cid or not positive(mid) or not updates or any(type(v) is not bool for _,v in updates):raise ChatError('Укажите письмо и изменение.')
    with database._write() as con:
        where+=' AND l.answer_id=? AND l.cid=?'
        if not con.execute('SELECT 1'+_FROM+where,(*args,mid,cid)).fetchone():raise ChatError('Письмо недоступно.',404)
        con.execute('UPDATE queen_letters SET '+','.join(k+'=?' for k,_ in updates)+' WHERE answer_id=? AND cid=?',(*[v for _,v in updates],mid,cid))
        kind,seen,favorite,created,prose=con.execute('SELECT l.kind,l.seen,l.favorite,a.created_utc,a.content'+_FROM+where,(*args,mid,cid)).fetchone()
        parents=_parents(con,[mid],cid,secret)
        return dict(conversationId=cid,messageId=mid,**_meta(kind,seen,favorite),subject=_subject(prose,kind),
                    createdAt=created,**({'replyTo':parents[mid]} if mid in parents else {}),unreadCount=unread(con,secret,scheduled=body.get("includeScheduled") is True))

# These author-written texts stand on their own. Never read a chat, a draft,
# a user's habits or keys to compose them; no model attribution.
_TEMPLATES={
    'morning':(
        ('Свет на краю карты','С утра на моей карте светится только край северной дороги. При дворе уже спорят, куда она ведёт, а я сначала разверну карту целиком. Если у тебя сегодня есть своё большое дело, с какого края начнёшь?'),
        ('Над полями рукописи','На полях рукописи хорошо видны места, где мысль ещё выбирает дорогу. Мне нравится это короткое время до окончательного решения. Пусть в сегодняшнем дне найдётся место и для черновика.'),
        ('Королевская мера','Совет требует список важных дел. Я оставила в нём одну пустую строку: вдруг важное обнаружится уже по дороге? Дворцовый писарь считает это беспорядком. Я называю это здравым смыслом.'),
        ('Письмо у окна','У окна есть одно достоинство, которого не найти у трона: возле него можно просто постоять. Прежде чем открывать длинный список дел, я открыла ставни. Дня тебе с добрым началом.'),
        ('Первый глоток','Королевский чай остывает с той же скоростью, что и любой другой. Поэтому сегодняшний указ короток: сперва выпить его горячим. Остальное может немного подождать.'),
        ('Маленький замысел','Для хорошего замысла иногда довольно одной точной строчки. У меня она сегодня такая: начать с того, что можно действительно закончить. А печать я поставлю потом.'),
        ('Одна записка','На моём столе лежат свиток в пол-локтя и маленькая записка. Первой я открыла записку: порой главное помещается в две строки. Пусть сегодня нужное не затеряется за торжественным.'),
    ),
    'evening':(
        ('Цена паузы','В летописи остаются указы, но не пауза перед подписью. А ведь порой всё решает именно она. Как ты отличаешь осторожность, которая помогает, от сомнения, которое только задерживает?'),
        ('О незаметном выборе','Самые тихие решения редко похожи на повороты судьбы: не перебить, перечитать одну строку, оставить дверь открытой. Мне по душе истории, в которых такой выбор что-то меняет.'),
        ('Свет в одном окне','Рисовать ночной дворец я начала бы не с башен, а с одного освещённого окна. Сразу возникает вопрос: кто ещё не спит и почему? Одной детали хватает, чтобы началась история.'),
        ('Слово вместо печати','Для приказа достаточно печати. Для разговора она бесполезна. Вот и думаю: хорошая реплика не та, которая закрывает спор, а та, после которой другой вправе ответить иначе.'),
        ('Главы и закладки','Мне нравится закладка посреди главы: она не требует немедленно придумать конец. Иногда и мысль можно оставить на полуслове, не считая это поражением.'),
        ('Два взгляда на карту','На одной карте писарь видит границы, а путник — места для ночлега. Никто из них не ошибается, просто вопросы разные. Вот о чём я предложила бы подумать в тихий вечер.'),
        ('Одна честная фраза','С парадного письма легко снять целый абзац титулов. Труднее оставить одну фразу, ради которой оно было написано. Сегодня оставлю эту: возможность передумать не делает первое решение пустым.'),
    ),
}
def local_now():
    return datetime.now().astimezone()

def _period(now):
    n=2 if now.hour>=17 else 1 if now.hour>=9 else 0
    return now.date().toordinal()*3+n, ('','morning','evening')[n]

def _step(con,now,disabled=()):
    watermark,m,e=con.execute('SELECT slot_watermark,morning,evening FROM queen_post_schedule WHERE id=1').fetchone()
    key,slot=_period(now)
    if watermark is not None and key<=watermark:return
    if watermark is not None and slot and slot not in disabled and (m if slot=='morning' else e):
        title,body=_TEMPLATES[slot][now.date().toordinal()%len(_TEMPLATES[slot])]
        prose=('Доброе утро, хозяин!' if slot=='morning' else 'Добрый вечер, хозяин.')+'\n\n'+body+'\n\nТэнмиюка'
        con.execute("""INSERT OR IGNORE INTO queen_post(local_day,slot,created_utc,subject,body)
                       VALUES(?,?,?,?,?)""",(now.date().isoformat(),slot,now.astimezone(timezone.utc).isoformat(timespec='milliseconds'),title,prose))
    con.execute('UPDATE queen_post_schedule SET slot_watermark=? WHERE id=1',(key,))

def tick(database,now=None):
    """Call only from the normal server. No packets, provider/auth or user records."""
    moment=now or local_now()
    with database._connect() as con:
        old=con.execute('SELECT slot_watermark FROM queen_post_schedule WHERE id=1').fetchone()[0]
    if old is not None and _period(moment)[0]<=old:return
    with database._write() as con:_step(con,moment)

# The writer only receives a freshly accepted, explicit user nomination. No
# sweep over old chats, no interpretation of applause or assistant claims.
# Use a closed completed-achievement subset of the existing event recognizer;
# walking the dog, testing an app, a plan or failure are not a milestone.
_MILESTONE=re.compile(r"(?:(?:сегодня|вчера|наконец) )?(?:(?:я|мы) )?(?:(?:сегодня|вчера|наконец) )?"
    r"(?:(?:закончил[аи]?|завершил[аи]?|дописал[аи]?|написал[аи]?) "
    r"(?:(?:первую|вторую|новую|последнюю) )?(?:главу|сцену|книгу|отчет|проект|черновик)|"
    r"сдал[аи]? (?:экзамен(?: по вождению)?|отчет|проект))")
_SPECIAL_TEXT=(
    "На полях летописи есть знак для таких дней. Не корона и не печать: просто точка там, где длинное дело наконец можно считать законченным. Ты сам отметил этот момент. Пусть у него будет своя строка.",
    "Сегодня придворный писарь вполне обойдётся без длинной речи. Ты отметил важный итог; я оставлю для него чистую страницу. Не для следующего поручения. Для того, что уже сделано.",
    "У королевских поздравлений дурная привычка: они длиннее самого повода. Моё будет коротким. Ты дошёл до результата и назвал его важным. С этим я тебя и поздравляю.",
)
def mark_achievement(con,e,secret=None,now=None):
    """Same transaction as active-source acceptance; a day/source tombstone prevents reissues on undo."""
    if e["detail"]!="moment" or e["kind"]!="event" or e["status"]!="pending" or not e["sourceValid"]:return
    from experience import _MOMENT,_norm
    from local_retrieval import _private
    literal=_MOMENT.fullmatch(_norm(e["quote"]))
    source=literal[1] if literal else _norm(e["priorQuote"] or "")
    event=e["messageId"] if literal else e["priorMessageId"]
    if not event or not _MILESTONE.fullmatch(source):return
    # Deliberately keep mail body and subject free of chat text and titles.
    row=con.execute("""SELECT n.id,c.title FROM experience_candidates x JOIN memory_notes n ON n.id=x.memory_id
        AND n.version=x.note_version AND n.text=x.text AND n.source_id=x.cid JOIN conversations c ON c.id=x.cid
        JOIN queen_post_schedule p ON p.id=1 AND p.special=1
        WHERE x.id=? AND x.status='accepted' AND x.superseded=0 AND x.closed=0""",(e["experienceId"],)).fetchone()
    if not row or any(_private(v,secret) for v in (row[1],e["quote"],source)):return
    now=now or local_now()
    day=now.date().isoformat()
    created=con.execute("""INSERT OR IGNORE INTO queen_special_receipts(local_day,event_message_id,mark_message_id,note_id,candidate_id)
        VALUES(?,?,?,?,?)""",(day,event,e["messageId"],row[0],e["experienceId"])).rowcount
    if not created:return
    prose="Хозяин,\n\n"+_SPECIAL_TEXT[now.date().toordinal()%len(_SPECIAL_TEXT)]+"\n\nТэнмиюка"
    i=con.execute("""INSERT INTO queen_post(local_day,slot,created_utc,subject,body) VALUES(?,'special',?,?,?)""",
        (day,now.astimezone(timezone.utc).isoformat(timespec='milliseconds'),"Печать на полях",prose)).lastrowid
    con.execute("UPDATE queen_special_receipts SET post_id=? WHERE local_day=?",(i,day))

def _pref(con):
    m,e,s=con.execute('SELECT morning,evening,special FROM queen_post_schedule WHERE id=1').fetchone()
    return dict(morning=bool(m),evening=bool(e),special=bool(s),timezone='local',enabledSlots=[k for k,v in [('morning',m),('evening',e)] if v])

_POST_COLS='id,slot,created_utc,subject,seen,favorite'
def _local(row):
    i,slot,date,subject,seen,fav=row
    kind,title={'morning':('personal','Утреннее письмо Тэнмиюки'),'evening':('reflection','Вечернее размышление Тэнмиюки'),
                'special':('special','Особое письмо Тэнмиюки')}[slot]
    return dict(origin='local-template',localLetterId=i,slot=slot,kind=kind,title=title,
                createdAt=date,subject=subject,read=bool(seen),favorite=bool(fav))

def _post_route(database,route,body,safe,secret):
    if route=='queen-post-settings':
        if set(body)-{'morning','evening','special'} or any(type(v) is not bool for v in body.values()):raise ChatError('Проверьте параметры расписания.')
        if body:
            if safe:raise ChatError('Резервный режим доступен только для чтения.',403)
            with database._write() as con:
                _step(con,local_now(),disabled={k for k,on in body.items() if not on}) # never deliver a just-disabled slot
                con.execute('UPDATE queen_post_schedule SET '+','.join(k+'=?' for k in body)+' WHERE id=1',list(body.values()))
                return _pref(con)
        with database._connect() as con:return _pref(con)
    if route=='queen-schedule-status':
        with database._connect() as con:
            con.execute('BEGIN')
            r=con.execute('SELECT '+_POST_COLS+' FROM queen_post ORDER BY id DESC LIMIT 1').fetchone()
            return dict(**_pref(con),unreadCount=unread(con,secret,scheduled=True),latest=_local(r) if r else None,latestLocalLetterId=r[0] if r else None)
    lid=body.get('localLetterId')
    allowed={'localLetterId'} if route=='queen-post-open' else {'localLetterId','read','favorite','includeScheduled'}
    if not _POSITIVE(lid) or set(body)-allowed or type(body.get('includeScheduled',False)) is not bool:raise ChatError('Укажите одно локальное письмо.')
    if route=='queen-post-open':
        with database._connect() as con:r=con.execute('SELECT '+_POST_COLS+',body FROM queen_post WHERE id=?',(lid,)).fetchone()
        if not r:raise ChatError('Письмо не найдено.',404)
        return dict(entry=_local(r[:-1]),text=r[-1])
    if safe:raise ChatError('Резервный режим доступен только для чтения.',403)
    updates=[(col,body[k]) for k,col in [('read','seen'),('favorite','favorite')] if k in body]
    if not updates or any(type(v) is not bool for _,v in updates):raise ChatError('Укажите изменение отметки письма.')
    with database._write() as con:
        if not con.execute('UPDATE queen_post SET '+','.join(k+'=?' for k,v in updates)+' WHERE id=?',
                           (*[v for k,v in updates],lid)).rowcount:raise ChatError('Письмо не найдено.',404)
        return dict(**_local(con.execute('SELECT '+_POST_COLS+' FROM queen_post WHERE id=?',(lid,)).fetchone()),
                    unreadCount=unread(con,secret,scheduled=True))

def _combined(database,cid,limit,before,favorites,unread_only,secret):
    """Mailbox cursor is opaque to clients. Only merge rows that pass both
    source checks and filters; don't paginate separately and then concatenate."""
    where,args=_where(secret)
    if cid:where+=' AND l.cid=?';args.append(cid)
    if favorites:where+=' AND l.favorite=1'
    if unread_only:where+=' AND l.seen=0'
    if before:where+=' AND o.seq<?';args.append(before)
    sql='SELECT o.seq,l.answer_id,l.cid,l.kind,l.seen,l.favorite,a.created_utc,a.content'+_FROM+' JOIN queen_mail_order o ON o.answer_id=l.answer_id '+where
    with database._connect() as con:
        con.execute('BEGIN')
        fetched=con.execute(sql+' ORDER BY o.seq DESC LIMIT ?',(*args,limit+1)).fetchall()
        parents=_parents(con,[r[1] for r in fetched],cid,secret)
        entries=[(seq,dict(conversationId=c,messageId=i,title=('Личное письмо Тэнмиюки' if k=='personal' else 'Официальное письмо Тэнмиюки'),
                     createdAt=date,subject=_subject(prose,k),**_meta(k,s,f),**({'replyTo':parents[i]} if i in parents else {}))) for seq,i,c,k,s,f,date,prose in fetched]
        if not cid:
            postq='SELECT o.seq,p.id,p.slot,p.created_utc,p.subject,p.seen,p.favorite FROM queen_post p JOIN queen_mail_order o ON o.post_id=p.id WHERE 1=1'
            postargs=[]
            if favorites:postq+=' AND p.favorite=1'
            if unread_only:postq+=' AND p.seen=0'
            if before:postq+=' AND o.seq<?';postargs.append(before)
            entries.extend((r[0],_local(r[1:])) for r in con.execute(postq+' ORDER BY o.seq DESC LIMIT ?',(*postargs,limit+1)))
        entries.sort(key=lambda i:i[0],reverse=True)
        return dict(entries=[r for _,r in entries[:limit]],more=len(entries)>limit,
                    nextBeforeId=entries[limit-1][0] if len(entries)>limit else None,unreadCount=unread(con,secret,scheduled=True))
