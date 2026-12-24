"""Conservative local suggestions from completed turns. No model or network dependency.

Recognises a small set of explicit Russian phrases, not the user's identity or
intent. Unknown, fictional or ambiguous statements are better left unclassified.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from uuid import uuid4

from cloudru import ChatError, valid_model_id
from scene_continuity import has_active_scene
from dialogue_context import scene_intent
from memory import _terms
from queen_biography import descriptor as _biography_facet

EXPERIENCE_MIGRATION = (
    """CREATE TABLE experience_candidates (
        id TEXT PRIMARY KEY NOT NULL,
        cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        prior_id INTEGER REFERENCES messages(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('preference','event','promise','feedback')),
        text TEXT NOT NULL,
        quote TEXT NOT NULL,
        prior_quote TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','dismissed')),
        memory_id TEXT REFERENCES memory_notes(id) ON DELETE SET NULL,
        dedup TEXT NOT NULL,
        UNIQUE (cid,kind,dedup),
        UNIQUE (message_id,kind)
    )""",
    "CREATE INDEX experience_recent ON experience_candidates(status,message_id DESC)",
    """CREATE TRIGGER experience_note_removed AFTER UPDATE OF memory_id ON experience_candidates
       WHEN OLD.memory_id IS NOT NULL AND NEW.memory_id IS NULL
       BEGIN UPDATE experience_candidates SET status='dismissed' WHERE id=NEW.id; END""",
)

# Keep v6 rows and existing foreign-key cascades; extra attributes are metadata
# on statements, never scheduled jobs or autonomous edits to confirmed memory.
GROWTH_MIGRATION = (
    "ALTER TABLE experience_candidates ADD COLUMN detail TEXT",
    "ALTER TABLE experience_candidates ADD COLUMN closed INTEGER NOT NULL DEFAULT 0 CHECK(closed IN (0,1))",
    "ALTER TABLE experience_candidates ADD COLUMN superseded INTEGER NOT NULL DEFAULT 0 CHECK(superseded IN (0,1))",
    "ALTER TABLE experience_candidates ADD COLUMN note_version INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE experience_candidates ADD COLUMN target_id TEXT",
    "ALTER TABLE experience_candidates ADD COLUMN target_version INTEGER",
    "DROP TRIGGER experience_note_removed",
    """CREATE TRIGGER experience_note_removed AFTER UPDATE OF memory_id ON experience_candidates
       WHEN OLD.memory_id IS NOT NULL AND NEW.memory_id IS NULL AND NEW.superseded=0
       BEGIN UPDATE experience_candidates SET status='dismissed' WHERE id=NEW.id; END""",
    "CREATE INDEX experience_open ON experience_candidates(status,closed,kind,detail)",
)

_POSITIVE = re.compile(r"(?:да[,!]? )?(?:(?:это|так|все|твой совет) )?(?:сработало|сработал|помогло|помог)"
                       r"(?:[,!]? спасибо)?")
_DELAYED = re.compile(
    r"(?:(?:вчера|сегодня) )?(?:я )?(?:(?:по твоему совету|последовал[а]? твоему совету[: —-]*) )?(?:попробовал[а]? )?"
    r"(?P<verb>перезапустил[а]?|перезапустить|открыл[а]?|открыть|обновил[а]?|обновить|"
    r"проверил[а]?|проверить|сократил[а]?|сократить) "
    r"(?P<object>программу|приложение|проект|браузер|журнал|настройки|список|абзац|главу)"
    r"(?:[,.:;!]? (?:и |это |и это |теперь (?:все )?|все |но (?:все еще )?)?|[ —–-]+)"
    r"(?P<result>не помогло|не сработало|не запускается|не работает|помогло|сработало|заработало|запускается|работает)")
_ACTIONS = {
    "перезапус":r"(?:перезапусти(?:те)?|попробуй(?:те)? перезапустить)",
    "откр":r"(?:открой(?:те)?|попробуй(?:те)? открыть)",
    "обнов":r"(?:обнови(?:те)?|попробуй(?:те)? обновить)",
    "провер":r"(?:проверь(?:те)?|попробуй(?:те)? проверить)",
    "сокра":r"(?:сократи(?:те)?|попробуй(?:те)? сократить)",
}
_IMPERATIVE = re.compile(r"^(?:(?:сначала|лучше|пожалуйста|просто)[, ]+)?"
                         r"(?:попробуй|открой|закрой|верни|перезапусти|запусти|обнови|сократи|проверь|"
                         r"нажми|сделай|сохрани|добавь|перенеси|выбери|измени|найди)(?:те)?\b")
_JOKE_WORDS = set("чай чаю чая чайник кофе кофеек кофейный кружка кружку корона короны короной "
                  "государственный государственная королевский королевская коронованный тронный "
                  "протокол заседание совета без для в на с и это наш наша нашему по поехал "
                  "дракон дракона дракончик завтрак бутерброд пирожок секретарь пряник печенька "
                  "запас запасной хвост хвосты хвостов дежурный волшебный лисий чайный сахар "
                  "повышенной крепости пятница понедельник кофеин кольца бублик бублики".split())
_TOPIC = re.compile(r"(?:давай )?(?:вернемся (?:позже |завтра )?к "
                    r"(?:главе|проекту|книге|отчету|шрифтам|оформлению|чату|дизайну)(?: позже| завтра)?|"
                    r"(?:позже|завтра|потом) (?:обсудим|продолжим) (?:проект|главу|книгу|отчет|шрифты|оформление|чат|дизайн)|"
                    r"(?:обсудим|продолжим) (?:проект|главу|книгу|отчет|шрифты|оформление|чат|дизайн) (?:позже|завтра)|"
                    r"оставим (?:проект|главу|книгу|отчет|шрифты|оформление|чат|дизайн) на (?:потом|завтра)|"
                    r"мы (?:пока|еще) не (?:выбрали название (?:книги|главы)|решили,? как (?:назвать книгу|закончить главу))|"
                    r"вопрос (?:о названии книги|о концовке главы|об оформлении) (?:пока |еще )?открыт)")
_MOMENT = re.compile(r"(?:это (?:наш |мой )?важный момент|для меня (?:это )?важно|важный момент)[:, —-]+(.+)")
_JOKE_LABEL = re.compile(r"(?:это наша (?:общая )?шутка|наша (?:общая )?шутка)[:, —-]+(.+)")
# Exit must be explicit; never strip an ambiguous qualifier or turn a
# question about reality into an asserted fact.
_EXIT_CUE = re.compile(r"^(?:вне (?:сцены|роли|игры)|в реальной жизни|в реальности|без отыгрыша)[:, —-]+")
_PREF_CUE = re.compile(r"^(?:(?:поправка на будущее|на будущее|с этого момента)[:, —-]+|теперь |отныне |впредь )")


# Direct conversational feedback, not a change to the persona or permissions.
# Only complete, persistent formulations qualify; no raw trailing instructions.
_CONVERSATION_STYLE = (
    (re.compile(r"не (?:называй меня хозяином|обращайся ко мне) (?:в каждом (?:сообщении|ответе)|каждый раз)"),
     ("address-frequency","occasionally")),
    (re.compile(r"называй меня хозяином в каждом (?:сообщении|ответе)"),("address-frequency","each")),
    (re.compile(r"не (?:задавай постоянно вопросы|задавай вопросы (?:постоянно|в каждом ответе)|"
                r"заканчивай каждый ответ вопросом)"),("question-frequency","less")),
    (re.compile(r"не повторяй уже заданный вопрос"),("question-repeat","avoid")),
    (re.compile(r"обычно отвечай без официоза"),("register","plain")),
    (re.compile(r"не повторяй (?:постоянно )?одно и то же"),("repetition","less")),
    (re.compile(r"(?:обычно |всегда )отвечай не (?:коротко|кратко),? а подробно"),("length","long")),
    (re.compile(r"(?:обычно |всегда )отвечай не подробно,? а (?:коротко|кратко)"),("length","short")),
    (re.compile(r"задавай (?:только )?один вопрос за раз"),("question-count","one")),
    (re.compile(r"если (?:ты )?не согласна,? (?:спокойно )?(?:скажи|объясни)(?: мне)?,? почему"),("disagreement","explain")),
    (re.compile(r"мне нравится,? когда ты шутишь"),("humor","welcome")),
    (re.compile(r"мне не нравится,? когда ты шутишь"),("humor","avoid")),
)
_EXPRESSION = re.compile(r"(?:это )?наше (?:общее |особое )?выражение[: —-]+(.+)")
_EXPRESSION_WORDS = _JOKE_WORDS | set("""
первым делом потом главное есть будет все хорошо спокойно тише едешь дальше будешь
пять минут тишины пора домой сначала после дела дел дело пауза перерыв утренний сигнал
золотая минута мы на связи без суеты слов по делу доброе утро маленькими шагами
держим хвост трубой пьем чашка прежде всего паники совет сначала кофе потом подвиги
""".split())


def _style(n):
    return next((value for pattern,value in _CONVERSATION_STYLE if pattern.fullmatch(n)),None)


def _shared_expression(n):
    match=_EXPRESSION.fullmatch(n)
    if not match:
        return False
    words=match[1].split()
    return 2 <= len(words) <= 8 and set(words) <= _EXPRESSION_WORDS


def _preference_words(n):
    now = _PREF_CUE.sub("",n)
    return ("обычно "+now) if now != n and now.startswith("отвечай не ") else now


def _pref(n):
    n = _preference_words(n)
    # A bare imperative to answer in a different way may concern this answer
    # only. Contrast becomes persistent only with a full long-term marker.
    return _style(n) or _PREFERENCE.fullmatch(n)


# Editable fictional tastes, deliberately separate from fixed identity or actual
# events. An actor making a choice in one scene is not evidence of a stable taste.
_CHARACTER_PREFIX = "Художественный вкус Тэнмиюки (не факт о хозяине): "
_TASTES = {
    "чай": ("drink", "tea"), "кофе": ("drink", "coffee"),
    "прогулки в саду": ("leisure", "garden"), "вечера в библиотеке": ("leisure", "library"),
    "открытое обсуждение": ("council", "debate"), "короткое голосование": ("council", "vote"),
    "импровизацию": ("plan", "improv"), "четкий план": ("plan", "plan"),
}
_REASONS = (r"там тихо|там легко сосредоточиться|так проще сосредоточиться|ей нравится аромат|"
            r"мне нравится аромат|ей нравится вкус|мне нравится вкус|так легче начать разговор|"
            r"план помог не забыть детали|без плана мы пропустили деталь|это оставляет место для неожиданностей|"
            r"в прошлой сцене совет услышал обе стороны|в прошлой сцене обсуждение затянулось|"
            r"в прошлой сцене они пропустили деталь|"
            r"в прошлой сцене они не забыли детали")
_TASTE_END = (r"(?P<taste>"+"|".join(_TASTES)+r")(?:,? (?:потому что|так как) (?P<reason>"+_REASONS+r"))?")
_CHARACTER = re.compile(r"(?:пусть (?:моя )?(?:тэнмиюка|королева) (?:теперь )?предпочитает |"
                        r"(?:в нашей истории|по замыслу) (?:тэнмиюка|королева) (?:теперь )?предпочитает )"+_TASTE_END)
_SELF_TASTE = re.compile(r"(?:в образе королевы|как персонаж),? я (?:теперь )?предпочитаю "+_TASTE_END)
_ENDORSE = {"это подходит характеру тэнмиюки","пусть это будет вкусом тэнмиюки"}
# Hobbies are independent: astronomy is not the opposite of music. Only
# authored role descriptions count, never an imagined feeling in free text.
_HOBBIES={"астрономией":"astronomy","картографией":"maps","музыкой":"music","историей книг":"books"}
_HOBBY=re.compile(r"(?:по замыслу|в нашей истории) тэнмиюка (?P<no>больше не )?интересуется "
                  r"(?P<hobby>"+"|".join(_HOBBIES)+r")(?:,? потому что "
                  r"(?:ей интересно читать карты|ей нравятся старые карты|ей нравится звучание струн|"
                  r"она учится различать созвездия))?")
_SELF_HOBBY=re.compile(r"(?:в образе королевы|как персонаж),? я (?P<no>больше не )?интересуюсь "
                       r"(?P<hobby>"+"|".join(_HOBBIES)+r")(?:,? потому что "
                       r"(?:мне интересно читать карты|мне нравятся старые карты|мне нравится звучание струн|"
                       r"я учусь различать созвездия))?")
# Editable fictional facets, not immutable canon. Framing AND an explicit
# enduring phrase (обычно/привычка/ценность…) are required. No free-form
# instructions, emotional diagnosis, comparisons of real people or permissions.
# Each slot is deliberately narrow; changing a ritual never replaces a value.
_FACET_CLAUSES={
    "на совете обычно сначала выслушивает собеседника": ("trait","council-voice","listen"),
    "на совете обычно первой излагает свою позицию": ("trait","council-voice","speak"),
    "в споре обычно отвечает сухой шуткой о ситуации": ("trait","dispute-register","situational-wit"),
    "в споре обычно отвечает прямо и без подколов": ("trait","dispute-register","plain"),
    "в споре прежде всего ценит ясность": ("value","debate-priority","clarity"),
    "в споре прежде всего ценит такт": ("value","debate-priority","tact"),
    "перед советом по привычке записывает вопросы": ("habit","council-ritual","questions"),
    "перед советом по привычке перечитывает заметки": ("habit","council-ritual","reread"),
}
_SELF_CLAUSES={
    "на совете обычно сначала выслушиваю собеседника":"на совете обычно сначала выслушивает собеседника",
    "на совете обычно первой излагаю свою позицию":"на совете обычно первой излагает свою позицию",
    "в споре прежде всего ценю ясность":"в споре прежде всего ценит ясность",
    "в споре прежде всего ценю такт":"в споре прежде всего ценит такт",
    "перед советом по привычке записываю вопросы":"перед советом по привычке записывает вопросы",
    "перед советом по привычке перечитываю заметки":"перед советом по привычке перечитывает заметки",
}
_FACET_REASON=(r"(?:,? (?:потому что|так как) (?:так проще услышать возражения|так проще заметить ошибку|"
               r"это помогает не упустить детали|так проще договориться|это помогает понять собеседника))?")
_FACET_AUTHORED=re.compile(r"(?:(?:в нашей истории|по замыслу) (?:тэнмиюка|королева)|пусть тэнмиюка) "
                           r"(?:теперь )?(?P<clause>"+"|".join(_FACET_CLAUSES)+r")"+_FACET_REASON)
_FACET_PROPOSAL=re.compile(r"(?:как персонаж|в образе королевы),? я (?:теперь )?(?P<clause>"+
                           "|".join(_SELF_CLAUSES)+r")"+_FACET_REASON)
# These author-labelled states expire with that scene. They never enter a
# permanent facet slot, even if a similar scene is described many times.
_SCENE_ONLY=re.compile(r"(?:только )?в (?:этой|нашей) сцене (?:тэнмиюка|королева) (?:сейчас |пока )?"
                       r"(?:насторожена|весела|молчалива|сначала слушает|перечитывает заметки)")
_FACET_ENDORSE = _ENDORSE | {"пусть это станет чертой тэнмиюки","пусть это будет привычкой тэнмиюки",
                             "это подходит образу тэнмиюки"}


def _facet_descriptor(n,prior=None):
    if authored:=_biography_facet(n):return authored
    if (match:=_FACET_AUTHORED.fullmatch(n)):
        return _FACET_CLAUSES[match["clause"]]
    if n in _FACET_ENDORSE and prior and (match:=_FACET_PROPOSAL.fullmatch(_norm(prior))):
        return _FACET_CLAUSES[_SELF_CLAUSES[match["clause"]]]
    return None


def character_facet(quote,prior=None):
    n=_norm(quote)
    match=_facet_descriptor(n,prior)
    if match:
        return match[0]
    if _HOBBY.fullmatch(n) or (n in _ENDORSE and prior and _SELF_HOBBY.fullmatch(_norm(prior))):
        return "interest"
    return "preference" if _character(n,prior) else None


# Explicitly declared personal conversation interests, not the mere mention of
# a subject and not permission to bring it up regardless of the next message.
_SUBJECTS={"книги":"books","музыку":"music","оформление":"design","автомобили":"cars","астрономию":"astronomy"}
_SUBJECT_PATTERN="|".join(_SUBJECTS)
_SUBJECT_INTENT=re.compile(r"мне (?P<no>больше не |не )?интересно (?:обсуждать|говорить про) (?P<subject>"+_SUBJECT_PATTERN+r")")
_TONE_RATING=re.compile(r"(?:(?:в этот раз |сейчас )?мне (?P<negative>не )?понравил(?:ся|ась) "
    r"(?:спокойный тон твоего ответа|тон предыдущего ответа|твоя шутка в ответе)|"
    r"в этот раз (?:шутка была (?:не )?к месту|ты ответила (?:слишком сухо|слишком резко|очень тактично)))")
_SUBJECT_RATING=re.compile(r"мне (?P<no>не )?понравил(?:ся|ась) (?:наш (?:прошлый |последний )?разговор|"
                           r"наша (?:прошлая |последняя )?беседа) про (?P<subject>"+_SUBJECT_PATTERN+r")")
# Explicit past-tense appraisal tied to the *actual preceding* topic. This
# is about that interaction, not a diagnosis/current emotional profile.
_EPISODE_SUBJECTS={"книгу":"books","музыку":"music","оформление":"design","автомобили":"cars","астрономию":"astronomy"}
_EPISODE_REACTION=re.compile(r"мне было (?:приятно|весело|неловко|скучно) (?:обсуждать|говорить про) "
                             r"(?P<subject>"+"|".join(_EPISODE_SUBJECTS)+r")")
_NAMED_OPEN=re.compile(r"(?:давай )?(?:вернемся позже к (?:обсуждению книги|разговору о музыке|выбору оформления|"
                       r"названию главы)|мы еще не (?:договорили про (?:книгу|музыку|оформление)|решили,? как назвать главу))")
_WORDS_FOR_SUBJECT={
    "books":r"книг[а-я]*|рукопис[а-я]*|роман[а-я]*","music":r"музык[а-я]*|мелоди[а-я]*",
    "design":r"оформлени[а-я]*|дизайн[а-я]*","cars":r"автомобил[а-я]*|машин[а-я]*","astronomy":r"астроном[а-я]*|созвезди[а-я]*",
}
_IMPORTANT = re.compile(r"^(?:для меня (?:это )?важно|важно для меня|важный момент|это (?:наш |мой )?важный момент)[:, —-]+")
def note_importance(quote, detail=None):
    """Importance reflects explicit wording only. Ordinary does not mean untrue."""
    return "important" if detail=="moment" or _IMPORTANT.match(_norm(quote)) else "ordinary"


def classify(kind, detail, *, pending=False):
    """Classify evidence, not the person. A confirmed promise is still only a statement."""
    category=("character" if detail=="character" else "lesson" if kind in {"lesson","feedback"}
              else "knowledge" if detail=="knowledge" else "event" if kind in {"event","promise"} else "knowledge")
    evidence=("model_statement" if kind=="promise" else "unconfirmed" if pending else
              "confirmed_fiction" if detail in {"scene","scene-tradition","character","scene-decision","scene-outcome"} else
              "author_report" if kind in {"feedback","event","preference"} else "author_confirmed")
    return category,evidence


# An asserted project property (not a command to run a file). Named project
# and complete bounded basename are required; do not infer facts from code.
_PROJECT_FACT=re.compile(r"(?:теперь )?в проекте (?P<project>тэнмиюка|tenmiyuka|музуёри|мизуйори|mizuyori) "
                         r"(?:файл запуска|запускной файл)\s*[:—-]\s*(?P<value>[a-z][a-z0-9_-]{0,20}\.bat)")
_PROJECTS={"тэнмиюка":"tenmiyuka","мизуйори":"mizuyori","музуёри":"mizuyori"}
_STYLE_ERROR=re.compile(r"(?:в (?:прошлом|предыдущем) ответе |ты )"
                        r"(?:снова |опять )?(?:повторила вопрос|повторила одну и ту же фразу|слишком часто повторяла обращение|"
                        r"задала сразу несколько вопросов|ответила слишком официально)")
_CORRECTIONS={
    "задала сразу несколько вопросов":("one-question","Несколько вопросов сразу","Задавай один вопрос за раз."),
    "повторила вопрос":("fresh-question","Повтор вопроса","Не повторяй уже заданный вопрос."),
    "повторила одну и ту же фразу":("fresh-phrase","Повтор фразы","Не повторяй одно и то же."),
    "ответила слишком официально":("less-formal","Слишком официальная речь","Обычно отвечай без официоза."),
    "слишком часто повторяла обращение":("less-address","Повтор обращения","Не называй меня хозяином в каждом сообщении."),
}


def _correction(quote):
    n=_norm(quote)
    if _STYLE_ERROR.fullmatch(n):
        return next((v for suffix,v in _CORRECTIONS.items() if n.endswith(suffix)),None)


def _style_feedback_source(con,cid,uid,previous,n,secret):
    if not previous or not any(p.fullmatch(n) for p in (_STYLE_ERROR,_TONE_RATING,_SUBJECT_RATING,_EPISODE_REACTION)):
        return None
    pid,prior=previous
    if len(prior)>240 or _unsafe(prior,secret) or not _real_advice(con,cid,pid):
        return None
    # Link, but do not replicate arbitrary source prose into confirmed memory.
    # No diagnosis of quality, no extrapolated lifelong user preference.
    row=con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant'
                       AND id<? ORDER BY id DESC LIMIT 1""",(cid,uid)).fetchone()
    if row!=(pid,prior):
        return None
    context_source=None
    subject=_SUBJECT_RATING.fullmatch(n) or _EPISODE_REACTION.fullmatch(n)
    if subject:
        # Don't link “our discussion about books” to an arbitrary intervening
        # reply. Both sides of the actual prior turn must mention that subject.
        topic=_SUBJECTS.get(subject["subject"]) or _EPISODE_SUBJECTS[subject["subject"]]
        rx=r"\b(?:"+_WORDS_FOR_SUBJECT[topic]+r")\b"
        user=con.execute("""SELECT content,id FROM messages WHERE conversation_id=? AND role='user'
                            AND id<? ORDER BY id DESC LIMIT 1""",(cid,pid)).fetchone()
        if (not user or _unsafe(user[0],secret) or not re.search(rx,_norm(user[0])) or not re.search(rx,_norm(prior))
                or re.search(r"\b(?:не (?:хочу|можем|будем|станем|готов|готова) (?:пока )?(?:обсуждать|говорить)|"
                             r"без обсуждения|не про|не о|другая тема)\b",_norm(user[0])+" "+_norm(prior))):
            return None
        context_source=user[1]
    return pid,context_source


def _character(n, prior=None):
    return _CHARACTER.fullmatch(n) or (n in _ENDORSE and prior and _SELF_TASTE.fullmatch(_norm(prior)))


def _slot(n,prior=None):
    """Only explicit values of a named slot; disliking X does not imply liking Y."""
    if prior and (correction:=_correction(n)) and _correction(prior)==correction:
        return _style(_norm(correction[2]))
    n = _preference_words(_EXIT_CUE.sub("",_norm(n),count=1))
    n = _IMPORTANT.sub("",n,count=1)
    fact=_PROJECT_FACT.fullmatch(n)
    if fact:
        return "project-launcher:"+_PROJECTS.get(fact["project"],fact["project"]),fact["value"]
    subject=_SUBJECT_INTENT.fullmatch(n)
    if subject:
        return "discussion-subject:"+_SUBJECTS[subject["subject"]],("avoid" if subject["no"] else "welcome")
    facet=_facet_descriptor(n,prior)
    if facet:
        return "fictional-"+facet[0]+":"+facet[1],facet[2]
    hobby=_HOBBY.fullmatch(n) or (n in _ENDORSE and prior and _SELF_HOBBY.fullmatch(_norm(prior)))
    if hobby:
        return "fictional-hobby:"+_HOBBIES[hobby["hobby"]],("past" if hobby["no"] else "current")
    taste=_character(n,prior)
    if taste:
        topic,value=_TASTES[taste["taste"]]
        return "fictional-taste:"+topic,value
    direct = _style(n)
    if direct:
        return direct
    attitude=re.fullmatch(r"(?:я )?(люблю|не люблю) (чай|кофе|примеры|списки|читать книги)",n)
    if attitude:
        return "personal-attitude:"+attitude[2],("like" if attitude[1]=="люблю" else "dislike")
    if not _pref(n) or " не " in " "+n+" " or "раздраж" in n:
        return None
    for slot, vals in (
        ("length", (("short", ("короткие ответы","краткие ответы","кратко","коротко")),
                    ("long", ("подробные ответы","длинные ответы","подробно")))),
        ("theme", (("dark", ("темную тему",)), ("light", ("светлую тему",)))),
    ):
        for value, endings in vals:
            if n.endswith(endings):
                return slot,value
    return None


def _slot_matches(con,quote,prior=None):
    new = _slot(quote,prior)
    if not new:
        return []
    from persistent_vectors import _ACTIVE
    rows = con.execute("""SELECT e.quote,n.id,n.version,e.prior_quote FROM experience_candidates e
        JOIN memory_notes n ON n.id=e.memory_id AND n.text=e.text AND n.source_id=e.cid
                          AND n.kind='fact' AND n.version=e.note_version
        WHERE (e.kind='preference' OR e.detail='knowledge') AND e.status='accepted' AND e.superseded=0"""
        + " AND "+_ACTIVE)
    return [(s,r[1],r[2]) for r in rows if (s:=_slot(r[0],r[3])) and s[0]==new[0]]


def _target(con,quote,prior=None):
    new=_slot(quote,prior)
    matches=_slot_matches(con,quote,prior)
    if len(matches)==1 and matches[0][0][1]!=new[1]:
        return matches[0][1:]


def _joke(n):
    m = _JOKE_LABEL.fullmatch(n)
    return bool(m and 2 <= len(m[1].split()) <= 8 and set(m[1].split()) <= _JOKE_WORDS)


def _real_advice(con,cid,message_id):
    # A literal instruction uttered by a fictional character isn't a real
    # recommendation just because the user subsequently leaves the scene.
    rows=con.execute("""SELECT role,content,id FROM messages WHERE conversation_id=? AND id<=?
                        ORDER BY id DESC LIMIT 10""",(cid,message_id)).fetchall()
    if len(rows)<2 or rows[0][0]!="assistant" or rows[1][0]!="user":
        return False
    prompt = _norm(rows[1][1])
    exit_cue = _EXIT_CUE.match(prompt)
    body = prompt[exit_cue.end():] if exit_cue else prompt
    from soul_development import authored_stage,authored_tradition
    from queen_letters import letter_request
    if not exit_cue and (letter_request(rows[1][1]) or authored_stage(body) or authored_tradition(body) or _biography_facet(body)):
        return False
    if _FICTION.search(body) or re.search(r"\b(?:повтори фразу|процитируй|скажи фразу|от лица)\b",body):
        return False
    if exit_cue:
        return True
    from scene_checkpoints import locally_fictional
    if locally_fictional(con,cid,rows[1][2],rows[0][2],rows[1][1]):
        return False
    return not has_active_scene([{"role":r,"content":v} for r,v,_ in reversed(rows)])


def _delayed_reply(con,cid,uid,m,secret):
    # Count ALL matching advice in this thread (including ambiguous unsafe or
    # multi-action messages), but copy only one bounded, complete, safe source.
    action = next((rx for prefix,rx in _ACTIONS.items() if m["verb"].startswith(prefix)), None)
    if not action:
        return None
    pattern = re.compile(r"\b"+action+r" "+m["object"]+r"\b")
    rows = con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant'
                           AND id<? ORDER BY id DESC LIMIT 6""",(cid,uid))
    matches = [(i,v) for i,v in rows if pattern.search(_norm(v))]
    if len(matches)==1:
        pid,prior=matches[0]
        if (len(prior)<=300 and not _unsafe(prior,secret) and _plain_advice(prior)
                and _IMPERATIVE.match(_norm(prior)) and not re.search(r"\b(?:не|если|или)\b",_norm(prior))
                and _real_advice(con,cid,pid)
                and not any(_IMPERATIVE.match(piece.strip()) for piece in
                            re.split(r"[,;.!?]|\b(?:и|затем|потом)\b",_norm(prior))[1:])):
            return pid,prior


_MAX_ROWS = 512
_PAGE = 40
_ID = re.compile(r"[0-9a-f]{32}")
_FIELDS = ("experienceId", "kind", "text", "quote", "sourceId", "messageId", "priorMessageId",
           "priorQuote", "status", "memoryId","detail","closed","superseded","target_id","target_version")
_SELECT = "SELECT id,kind,text,quote,cid,message_id,prior_id,prior_quote,status,memory_id,detail,closed,superseded,target_id,target_version FROM experience_candidates"
# A blacklist alone cannot recognise private topics in unrestricted prose. Thus
# factual candidates additionally require a full allowlisted phrase, below.
_GUARD = re.compile(
    r'''[«»“”"'„`<>@*]|https?://|\b(?:bearer|password|token|key|api|secret|iban|pin)\b|'''
    r'''[a-z0-9_=-]{14,}|(?:\d[ \-()]*){5,}|'''
    r'''\b(?:парол|секрет|токен|ключ|телефон|адрес|почт|паспорт|снилс|зарплат|сч[её]т\s+в\s+банк|'''
    r'''диагноз|болезн|беремен|инвалид|лечени|врач|психиатр|психолог|религи|вероисповед|'''
    r'''ориентаци|национальн|политик|голосовал|интим|секс|иммиграц)''', re.I)
_FICTION = re.compile(r"\b(?:сцен[ауеы]|сценари\w*|ролева\w*|отыгра\w*|персонаж\w*|героин\w*|"
                      r"геро[йяю]|королев\w*|магическ\w*|притвор\w*|представь\w*|цитат\w*)\b", re.I)


def _norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().replace("ё", "е").split()).rstrip(".!")


def _unsafe(s, secret, *, check_fiction=True):
    return (not isinstance(s, str) or not s or len(s) > 12000 or (secret and secret in s)
            or _GUARD.search(s) or (check_fiction and _FICTION.search(s))
            or any(unicodedata.category(c) in {"Cf", "Cs"} or (ord(c) < 32 and c not in "\r\n\t") for c in s))


_PREFERENCE = re.compile(
    r"(?:(?:я )?(?:предпочитаю|люблю|не люблю)|мне (?:нравятся|нравится|не нравятся|не нравится|удобнее)|меня (?:раздражает|раздражают)) "
    r"(?:короткие ответы|краткие ответы|длинные ответы|подробные ответы|ответы по делу|когда отвечают по делу|шаблонные фразы|постоянные вопросы|лишние пояснения|формальные обращения|обращение на вы|списки|примеры|"
    r"ответы с примерами|темную тему|светлую тему|(?:читать|писать)(?: книги| вечером| утром)?|"
    r"кофе(?: без сахара)?|чай(?: без сахара)?|(?:коротко|кратко|подробно)|"
    r"(?:когда (?:ты )?отвечаешь (?:коротко|кратко|по делу|подробно)))")
_EVENT = re.compile(
    r"(?:(?:сегодня|вчера|наконец) )?(?:(?:я|мы) )?(?:(?:сегодня|вчера|наконец) )?"
    r"(?:(?:закончил[аи]?|завершил[аи]?|дописал[аи]?|написал[аи]?) "
    r"(?:(?:первую|вторую|новую|последнюю) )?(?:главу|сцену|книгу|отчет|проект|черновик)|"
    r"сдал[аи]? (?:экзамен(?: по вождению)?|отчет|проект)|"
    r"гулял[аи]? с собакой|сходил[аи]? на (?:автодром|прогулку)|"
    r"(?:обновил[аи]?|запустил[аи]?|проверил[аи]?) (?:проект|программу|приложение|тесты))")
# Only an author-declared, completed scene beat (or an explicitly ordered pair).
# This is not a timeline of what happened to the author in the real world.
_WE_BEAT = (r"(?:обнялись|поцеловались|танцевали(?: на площади)?|станцевали|гуляли в саду|пили чай|"
            r"взялись за руки|зажгли фонарь|вышли на балкон|вернулись во дворец|помирились после спора|"
            r"договорились сначала спрашивать разрешения|договорились не торопить события|пожали друг другу руки)")
_BEAT = (r"(?:мы "+_WE_BEAT+r"|королева (?:открыла (?:портал|тоннель)|вернулась во дворец|"
           r"попросила время подумать|поблагодарила меня за помощь|отказалась от танца))")
# Author-narrated episodes, not choices inferred from assistant banter. A
# one-off decision is never a durable preference. All clauses are closed;
# preserve the author's spelling in the fields shown on the local ledger.
_DECISION_CHOICE=(r"сначала выслушать обе стороны|отложить голосование|проверить карту|"
                  r"дать советнику слово|составить план|действовать без плана|"
                  r"выслушать возражения|быстро завершить спор|сверить дорогу по карте|положиться на догадку|"
                  r"сразу дать совет|(?:сначала )?спросить,? нужна ли помощь")
_DECISION_REASON=(r"не хватало сведений|свидетели расходились в показаниях|дорога была незнакомой|"
                  r"она не хотела торопиться|в прошлый раз они упустили деталь")
_DECISION_OUTCOME=(r"совет наш[её]л ошибку|совет не приш[её]л к согласию|совет услышал обе стороны|"
                   r"путники нашли дорогу|обсуждение затянулось|они не забыли детали|они пропустили деталь|"
                   r"собеседник попросил совета|собеседник хотел выговориться|собеседник отверг совет")
_DECISION_REVISION=(r"она изменила мнение о плане|она решила пересмотреть свой подход|"
                    r"она по-прежнему считала свой выбор верным")
_DECISION_HEAD=r"в (?:нашей|этой) сцене (?:тэнмиюка|королева) (?:решила|выбрала) "
_RESULT_HEAD=r"в (?:нашей|этой) сцене после (?:е[её] )?решения "
_DECISION_RE=re.compile(_DECISION_HEAD+r"(?P<choice>"+_DECISION_CHOICE+r")"
    r"(?:,? (?:потому что|так как) (?P<reason>"+_DECISION_REASON+r"))?"
    r"(?:[.;,] (?:в итоге|в результате) (?P<outcome>"+_DECISION_OUTCOME+r")"
    r"(?:[.;,] (?:после этого|поэтому) (?P<revision>"+_DECISION_REVISION+r"))?)?", re.I)
_RESULT_RE=re.compile(_RESULT_HEAD+r"(?P<choice>"+_DECISION_CHOICE+r"),? "
    r"(?P<outcome>"+_DECISION_OUTCOME+r")(?:[.;,] (?:после этого|поэтому) "
    r"(?P<revision>"+_DECISION_REVISION+r"))?", re.I)
_SCENE_DECISION_PREFIX="Вымышленное событие (только внутри сцены): Решение героини. "
_SCENE_RESULT_PREFIX="Вымышленное событие (только внутри сцены): Последствие решения. "


def decision_fields(quote):
    """Literal author-supplied clauses; absent reason/result/revision stay null."""
    literal=quote.strip().rstrip(".!")
    m=_DECISION_RE.fullmatch(literal) or _RESULT_RE.fullmatch(literal)
    if m:
        return {key:m.groupdict().get(key) for key in ("choice","reason","outcome","revision")}
    return None


def _previous_decision(con,cid,uid,match):
    # The outcome names the choice itself. Link only an immediately preceding
    # author-reported choice in this conversation. Retain its message id ONLY,
    # never copy its reason or assistant narration into the independent report.
    row=con.execute("""SELECT m.id,m.content,e.quote FROM messages m
        JOIN experience_candidates e ON e.cid=m.conversation_id AND e.message_id=m.id
        JOIN experience_sources s ON s.candidate_id=e.id AND s.message_id=m.id
        WHERE m.id=(SELECT MAX(id) FROM messages WHERE conversation_id=? AND role='user' AND id<?)
          AND e.detail='scene-decision' AND e.status<>'dismissed' AND e.superseded=0""",(cid,uid)).fetchone()
    if row and row[1].strip()==row[2] and (old:=decision_fields(row[2])) and old["outcome"] is None:
        if _norm(old["choice"])==_norm(match["choice"]):
            return row[0]
    return None


# An explicit "now prefers... because in the last scene..." attribution must
# agree with the immediately preceding source, not a vaguely similar old scene.
# Validate the actual reported outcome and strategy, never diagnose a change.
_RESULT_TASTES={
    "в прошлой сцене совет услышал обе стороны":("открытое обсуждение","дать советнику слово","совет услышал обе стороны"),
    "в прошлой сцене обсуждение затянулось":("короткое голосование","отложить голосование","обсуждение затянулось"),
    "в прошлой сцене они пропустили деталь":("четкий план","действовать без плана","они пропустили деталь"),
    "в прошлой сцене они не забыли детали":("четкий план","составить план","они не забыли детали"),
}


def _result_basis(con,cid,uid,taste):
    row=con.execute("""SELECT m.id,m.content,e.quote,e.prior_id FROM messages m
        JOIN experience_candidates e ON e.cid=m.conversation_id AND e.message_id=m.id
        JOIN experience_sources s ON s.candidate_id=e.id AND s.message_id=m.id
        WHERE m.id=(SELECT MAX(id) FROM messages WHERE conversation_id=? AND role='user' AND id<?)
          AND e.status<>'dismissed' AND e.superseded=0 AND e.detail IN('scene-decision','scene-outcome')""",
        (cid,uid)).fetchone()
    if row and row[1].strip()==row[2] and (seen:=decision_fields(row[2])) and seen["outcome"]:
        actual=(taste["taste"],_norm(seen["choice"]),_norm(seen["outcome"]))
        if actual==_RESULT_TASTES[taste["reason"]]:
            return row[0], row[3]
    return None


_NEXT_BEAT = r",? (?:а )?(?:потом|затем) "
_SCENE_EVENT = re.compile(r"в нашей сцене (?:"+_BEAT+r"|сначала (?:"+_BEAT+_NEXT_BEAT+_BEAT+
                          r"|мы "+_WE_BEAT+_NEXT_BEAT+_WE_BEAT+r"))")


_PROMISE = re.compile(
    r"(?:(?:да|хорошо|договорились|хозяин)[,.!]? )?(?:я )?(?:(?:завтра|позже|вечером|утром) )?"
    r"(?:(?:(?:проверю|подготовлю|сравню|соберу|напишу)|"
    r"обещаю (?:проверить|подготовить|сравнить|собрать|написать)) "
    r"(?:отчет|проект|список|примеры|результаты|главу|черновик|варианты)|"
    r"(?:напомню|обещаю напомнить)(?: (?:тебе|вам))? (?:проверить|закончить|открыть|отправить) "
    r"(?:отчет|проект|главу|список)|(?:в следующий раз )?буду отвечать (?:короче|кратко|по делу|подробнее))"
    r"(?: (?:завтра|позже|вечером|утром))?")
_FEEDBACK = re.compile(
    r"(?:нет[,!.]? )?(?:(?:это|так|совет|твой совет) )?(?:не (?:сработало|сработал|помогло|помог)|"
    r"неверно|неправильно|ошибка|ты ошиблась|ты ошибся)"
    r"(?:[,.:;! —-]+(?:нужно (?:короче|подробнее|наоборот)|я просил[а]? (?:короче|подробнее|пример)|"
    r"(?:у меня )?(?:не открывается|не запускается)|попробовал[а]?))?")

# Feedback copies a previous *assistant* utterance. Do not copy arbitrary
# prose (which might name third parties). Accept only short technical/editorial
# instructions made of familiar words, rather than trying to blacklist PII.
_SAFE_ADVICE_WORDS = set("""
я ты вы у в на к по с из о от до во под для затем сначала потом еще раз и или но если то нужно надо можно
лучше просто попробуй попробуйте проверь проверьте проверьте-ка открыть открой откройте закрыть закрой закройте
перезапусти перезапустите перезапустить запусти запустите запустить нажми нажмите выбрать выбери выберите
верни вернуть обнови обновите обновить выключи отключи включи подключи добавь добавьте сделай сделайте
измени изменить замени заменить сохрани сохранить передвинь перенеси перенести перечитай сократи разбей убери
удали удалить найди найдиcь посмотри проверь поставь вставь вставьте напиши напишите показать покажи
окно окна вкладку вкладке настройки настройках настройку меню список списке раздел разделе кнопку кнопки
проект проекта проекте файл файлa файла папку папки папке программу приложение сервер компьютер браузер
страницу страницы журнал журнале программу программы версию сборку код тесты тест теста ошибку ошибки
лог логи результатов результат результаты ответ ответы текст текста главу главы сцену абзац пример
слева справа рядом сверху снизу новый новую старую текущую другую другой первый второй третий
должно работать заработать откроется откроются заработает сработает настройками отчета отчет вручную
команду строку пути путь перезапуск после перед этого это так эту этот тот снова заново
включен выключен запущен готова готово пожалуйста
""".split())


def _plain_advice(text):
    words = re.findall(r"[а-я]+", _norm(text))
    return (2 <= len(words) <= 35 and set(words) <= _SAFE_ADVICE_WORDS
            and re.fullmatch(r"[а-я ,;.!?:\r\n\t—–-]+", _norm(text)) is not None)



def _quote(s):
    # A complete, literal source, not a reconstruction; skip long/mixed turns.
    return s.strip()


# Only an author-reported style problem is evidence; subjective tone is
# never inferred by this code. Corrections from different models or chats do
# not vote together. Acceptance stores just the proposed rule, not old prose.
_HABIT_ROWS="""SELECT e.id,q.id,q.content,p.id,a.id,a.model,e.quote FROM experience_candidates e
    JOIN experience_sources receipt ON receipt.candidate_id=e.id AND receipt.message_id=e.message_id
    JOIN messages q ON q.id=e.message_id AND q.conversation_id=e.cid AND q.role='user'
    JOIN messages a ON a.id=e.prior_id AND a.conversation_id=e.cid AND a.role='assistant' AND a.model=q.model
    JOIN messages p ON p.id=(SELECT max(id) FROM messages WHERE conversation_id=e.cid AND id<a.id)
      AND p.role='user' AND p.model=a.model
    WHERE e.kind='feedback' AND e.detail='style-error' AND e.status<>'dismissed' AND e.superseded=0
"""


def _existing_habit(con,value):
    from persistent_vectors import _ACTIVE
    return bool(con.execute("SELECT 1 FROM memory_notes n WHERE n.text=? AND "+_ACTIVE+" LIMIT 1",(value,)).fetchone())


def _pending_opposite(con,value):
    slot=_style(_norm(value))
    if not slot:
        return True
    # When the author has an unresolved *different* value, review that direct
    # instruction first. Do not silently give this inferred proposal priority.
    return any(s[0]==slot[0] and s!=slot for quote,prior in con.execute("""
        SELECT e.quote,e.prior_quote FROM experience_candidates e
        JOIN experience_sources r ON r.candidate_id=e.id AND r.message_id=e.message_id
        WHERE e.status='pending' AND e.kind='preference' AND e.superseded=0""")
        if (s:=_slot(quote,prior)))


def _propose_habit(con,cid,uid,secret):
    # No retrospective mining on migration. A fresh explicit correction is
    # required and at most 64 earlier corrections in this conversation are read.
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='habit_basis'").fetchone():
        return  # older snapshot under migration, preserve its original observation
    rows=con.execute(_HABIT_ROWS+" AND e.cid=? AND q.id<=? ORDER BY q.id DESC LIMIT 64",(cid,uid)).fetchall()
    if not rows or rows[0][1]!=uid:
        return
    newest=rows[0]
    _,_,q,_,_,model,quoted=newest
    rule=_correction(q)
    from local_retrieval import _private
    if (not rule or q.strip()!=quoted or _unsafe(q,secret) or not isinstance(model,str)
            or not valid_model_id(model)
            or _private(model,secret)):
        return
    prefix=f"habit:{rule[0]}:{model}:"
    last=con.execute("""SELECT id,status,message_id FROM experience_candidates
        WHERE cid=? AND detail='observed-habit' AND substr(dedup,1,?)=? ORDER BY message_id DESC LIMIT 1""",
        (cid,len(prefix),prefix)).fetchone()
    floor=last[2] if last else 0
    if last and last[1]=="pending" and con.execute("SELECT COUNT(*) FROM habit_basis WHERE candidate_id=?",
            (last[0],)).fetchone()[0]==2:
        return
    for earlier in rows[1:]:
        eid,mid,old,pid,aid,original_model,quote=earlier
        if mid<=floor:
            return  # no re-proposal from dismissed/revoked/invalidated evidence
        if original_model!=model or old.strip()!=quote or aid==newest[4] or _unsafe(old,secret) or _correction(old)!=rule:
            continue
        if _slot_matches(con,q.strip(),quote):
            return  # no automatic duplicate or overwrite of an existing slot
        if _existing_habit(con,rule[2]) or _pending_opposite(con,rule[2]):
            return  # a manually authored exact rule already exists
        ident=uuid4().hex
        changed=con.execute("""INSERT OR IGNORE INTO experience_candidates
            (id,cid,message_id,prior_id,kind,text,quote,prior_quote,dedup,detail)
            VALUES(?,?,?,?,'preference',?,?,?,?,'observed-habit')""",
            (ident,cid,uid,mid,rule[2],q.strip(),quote,prefix+str(uid))).rowcount
        if not changed:
            return
        for obs,comment,_,prompt,reply,_,_ in (earlier,newest):
            con.execute("INSERT INTO habit_basis VALUES(?,?,?,?,?)",(ident,obs,prompt,reply,comment))
            con.execute("INSERT INTO experience_sources VALUES(?,?)",(ident,comment))
        return


def record_turn(con, cid, user_id, assistant_id, text, answer, previous_assistant, *, secret=None):
    """Call inside append_turn transaction, after both messages are inserted.

    previous_assistant must be None or (message_id, content) from the same
    conversation immediately before this turn. No history is mined or backfilled.
    """
    if _unsafe(text, secret, check_fiction=False):
        return
    from queen_letters import letter_request
    if letter_request(text):return  # Letter archive owns this fictional exchange, even when the reply is malformed.
    q = _quote(text)
    n = _norm(q)
    if not n or len(q) > 240:
        return
    # Carry an explicit fictional setup across the turn boundary, even when
    # the next, short line in character resembles a real preference.
    exit_cue = _EXIT_CUE.match(n)
    if exit_cue:
        n = n[exit_cue.end():]
    # Explicit author direction or a narrow, source-checked endorsement. Do not
    # infer a permanent attitude from improvised character dialogue.
    previous_taste=None
    authored=_CHARACTER.fullmatch(n) or _HOBBY.fullmatch(n) or _FACET_AUTHORED.fullmatch(n) or _biography_facet(n)
    if n in _FACET_ENDORSE and previous_assistant:
        pid,prior=previous_assistant
        if not _unsafe(prior,secret,check_fiction=False) and len(prior)<=240 and (
                _facet_descriptor(n,prior) or n in _ENDORSE and
                (_SELF_TASTE.fullmatch(_norm(prior)) or _SELF_HOBBY.fullmatch(_norm(prior)))):
            actual=con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant'
                                 AND id<? ORDER BY id DESC LIMIT 1""",(cid,user_id)).fetchone()
            if actual==(pid,prior):
                previous_taste=actual
    reviewed_basis=None
    reported_taste=_CHARACTER.fullmatch(n)
    if reported_taste and reported_taste["reason"] in _RESULT_TASTES:
        reviewed_basis=_result_basis(con,cid,user_id,reported_taste)
        if not reviewed_basis:
            return
    # Assistant-authored explanations are not authority about the outcome
    # of a previous scene, even when their fictional taste is later endorsed.
    if previous_taste and (proposal:=_SELF_TASTE.fullmatch(_norm(previous_taste[1]))) and proposal["reason"] in _RESULT_TASTES:
        return
    character=bool(authored or previous_taste)
    scene_text=_IMPORTANT.sub("",n,count=1)
    decision=None if exit_cue else _DECISION_RE.fullmatch(q.rstrip(".!"))
    consequence=None if exit_cue else _RESULT_RE.fullmatch(q.rstrip(".!"))
    decision_source=_previous_decision(con,cid,user_id,consequence) if consequence else None
    from soul_development import authored_stage,authored_tradition,tradition_basis
    stage=authored_stage(n) if not exit_cue else None
    custom=authored_tradition(n) if not exit_cue else None
    basis=tradition_basis(con,cid,user_id,custom,secret) if custom else None
    if custom and basis is None:return
    in_scene = not exit_cue and bool(stage or basis or decision or decision_source or _SCENE_EVENT.fullmatch(scene_text) or _SCENE_ONLY.fullmatch(scene_text))
    if not character and not in_scene and not exit_cue and scene_intent(q)=="start":
        return
    if not character and not in_scene and not exit_cue and previous_assistant:
        # Only a short suffix of this already-local thread, never another
        # conversation. This read only suppresses extraction, not prompt input.
        rows=con.execute("""SELECT role,content FROM messages WHERE conversation_id=? AND id<?
                            ORDER BY id DESC LIMIT 10""",(cid,user_id)).fetchall()
        history=[{"role":role,"content":body} for role,body in reversed(rows)]
        from scene_checkpoints import locally_fictional
        if locally_fictional(con,cid,user_id,assistant_id,text) or has_active_scene(history):
            return
    # A fictional cue can be in the preceding user message even if the
    # assistant's answer was just «Хорошо». Do not promote the next in-role
    # line to a personal style preference/shared expression.
    direct_style_or_expression = _style(_preference_words(n)) or _shared_expression(n)
    if not exit_cue and previous_assistant and direct_style_or_expression:
        before=con.execute("""SELECT content FROM messages WHERE conversation_id=? AND role='user'
                              AND id<? ORDER BY id DESC LIMIT 1""",(cid,previous_assistant[0])).fetchone()
        # A question about the queen's identity is not a role-play setup.
        if before and (_FICTION.search(before[0]) or letter_request(before[0])) and not re.fullmatch(
                r"(?:ты (?:ли )?королева(?:-лисица)?|какая ты королева|ты кто,? королева)[?.! ]*",
                _norm(before[0])):
            return
    prior_joke = (n in ("это наша шутка","это наша общая шутка","это теперь наша шутка")
                  and previous_assistant and len(previous_assistant[1]) <= 120
                  and not _unsafe(previous_assistant[1],secret,check_fiction=False)
                  and _joke("наша шутка: "+_norm(previous_assistant[1])))
    prior_role = previous_assistant and _FICTION.search(previous_assistant[1])
    if prior_role and direct_style_or_expression:
        # Simple self-introduction often contains «королева». Keep actual
        # narrative, action, quotations and explicit scene markers excluded.
        identity_words = set("я твоя ваша великая тридцатихвостая королева лисица тэнмиюка "
                             "привет здравствуй хозяин на связи это да мой хозяин здесь "
                             "с тридцатью хвостами 30 из тенмиюки".split())
        tokens = re.findall(r"[а-я0-9]+", _norm(previous_assistant[1]))
        if (len(tokens)<=30 and "королева" in tokens and ("я" in tokens or "тэнмиюка" in tokens)
                and set(tokens)<=identity_words and not _GUARD.search(previous_assistant[1])):
            prior_role = False
    moment = _MOMENT.fullmatch(n)
    # "Закончили сцену" can describe writing, not acting; require the explicit
    # milestone label and an entire bounded real-event phrase, never override
    # active role-play or fictional context from the previous turn.
    author_moment = moment and _EVENT.fullmatch(moment[1])
    if not character and not in_scene and not exit_cue and not prior_joke and not _joke(n) and (
            (_FICTION.search(text) and not author_moment) or prior_role):
        return
    candidates = []
    detail = None
    context_source=None
    delayed = _DELAYED.fullmatch(n)
    prior_moment = None
    if n in ("это был мой важный момент","это был наш важный момент","это был важный для меня момент") and previous_assistant:
        # Only the preceding *user-reported real event*. A refusal, fictional
        # event, arbitrary preceding chat or an invented assistant claim is not evidence.
        if _norm(previous_assistant[1]) in {"поняла","понял","хорошо","здорово","поздравляю"}:
            prior_moment=con.execute("""SELECT m.id,m.content FROM messages m JOIN experience_candidates e
                ON e.message_id=m.id AND e.cid=m.conversation_id WHERE m.conversation_id=?
                AND m.id=(SELECT MAX(id) FROM messages WHERE conversation_id=? AND role='user' AND id<?)
                AND e.kind='event' AND e.detail IS NULL AND e.status!='dismissed'""",(cid,cid,user_id)).fetchone()
            if prior_moment and not _EVENT.fullmatch(_norm(prior_moment[1])):
                prior_moment=None
    style_error=_style_feedback_source(con,cid,user_id,previous_assistant,n,secret)
    if style_error and not in_scene:
        pid,context_source=style_error
        # A reaction belongs to this exchange. Keep its explicit source ID,
        # not private prior prose or an inferred score/trust level.
        topical=bool(_SUBJECT_RATING.fullmatch(n))
        tone=bool(_TONE_RATING.fullmatch(n))
        detail="topic-reaction" if topical else "tone-reaction" if tone else "style-error"
        episodic=bool(_EPISODE_REACTION.fullmatch(n))
        if episodic:
            detail="emotion-context"
            content="Пользователь о впечатлении от конкретного разговора (тогда, не о текущем состоянии): "+q
        elif topical or tone:
            title="Оценка темы" if topical else "Оценка тона"
            content=title+" предыдущего обмена со слов пользователя (не постоянное правило): "+q
        else:
            content="Оценка стиля предыдущего ответа со слов пользователя: "+q
        candidates.append(("event" if episodic else "feedback",q,content,user_id,pid,None))
    elif character:
        detail="character"
        pid,prior=previous_taste or (None,None)
        if reviewed_basis:
            pid,context_source=reviewed_basis
        candidates.append(("preference",q,_CHARACTER_PREFIX+(prior+"\nОдобрение автора: " if prior else "")+q,
                           user_id,pid,prior))
    elif prior_moment:
        pid,prior=prior_moment
        detail="moment"
        candidates.append(("event",q,"Пользователь отметил свой рассказ как важный момент: "+prior,user_id,pid,prior))
    elif prior_joke:
        pid,prior=previous_assistant
        row=con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant'
                           AND id<? ORDER BY id DESC LIMIT 1""",(cid,user_id)).fetchone()
        if row==(pid,prior):
            detail="joke"
            candidates.append(("event",q,"Пользователь назвал реплику общей шуткой: "+prior,user_id,pid,prior))
    elif _shared_expression(n):
        detail = "expression"
        candidates.append(("event", q, "Пользователь назвал общим выражением: " + q,user_id,None,None))
    elif _joke(n):
        detail = "joke"
        candidates.append(("event", q, "Пользователь назвал общей шуткой: " + q, user_id,None,None))
    elif moment and _EVENT.fullmatch(moment[1]):
        detail = "moment"
        candidates.append(("event", q, "Важный момент со слов пользователя: " + q, user_id,None,None))
    elif _TOPIC.fullmatch(n) or _NAMED_OPEN.fullmatch(n):
        detail = "topic"
        candidates.append(("event", q, "Открытая тема разговора, не запланированное действие: " + q,user_id,None,None))
    elif decision or decision_source:
        detail="scene-decision" if decision else "scene-outcome"
        prefix=_SCENE_DECISION_PREFIX if decision else _SCENE_RESULT_PREFIX
        candidates.append(("event",q,prefix+q,user_id,decision_source,None))
    elif in_scene:
        detail = "scene-tradition" if basis else "scene"
        candidates.append(("event", q, "Вымышленное событие (только внутри сцены): " + q, user_id, basis["messageId"] if basis else None, None))
    elif _PROJECT_FACT.fullmatch(_IMPORTANT.sub("",n,count=1)):
        detail="knowledge"
        candidates.append(("event",q,"Сведения о названном проекте со слов пользователя: "+q,user_id,None,None))
    elif _SUBJECT_INTENT.fullmatch(_IMPORTANT.sub("",n,count=1)):
        detail="topic-interest"
        candidates.append(("preference", q, "Пользователь о теме для разговора: "+q, user_id,None,None))
    elif _pref(_IMPORTANT.sub("",n,count=1)):
        candidates.append(("preference", q, "Пользователь о предпочтении: " + q, user_id, None, None))
    elif _EVENT.fullmatch(n):
        candidates.append(("event", q, "Пользователь сообщил о событии: " + q, user_id, None, None))
    elif delayed:
        picked = _delayed_reply(con,cid,user_id,delayed,secret)
        if picked:
            pid, prior = picked
            detail = "failure" if delayed["result"].startswith("не ") else "success"
            verbs = {"перезапус":"перезапустить","откр":"открыть","обнов":"обновить","провер":"проверить","сокра":"сократить"}
            action = next(value for key,value in verbs.items() if delayed["verb"].startswith(key))+" "+delayed["object"]
            candidates.append(("feedback",q,"Пользователь сообщил о результате конкретного совета: "
                               + q + "\nДействие: "+action+".\nСовет из этого диалога: " + prior,user_id,pid,prior))
    elif (_FEEDBACK.fullmatch(n) or _POSITIVE.fullmatch(n)) and previous_assistant:
        pid, prior = previous_assistant
        if (not _unsafe(prior, secret) and len(prior) <= 300 and _plain_advice(prior)
                and _IMPERATIVE.match(_norm(prior)) and _real_advice(con,cid,pid)):
            row = con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant' AND id<?
                                 ORDER BY id DESC LIMIT 1""", (cid, user_id)).fetchone()
            if row == (pid, prior) and con.execute(
                    "SELECT 1 FROM messages a JOIN messages u ON u.model=a.model WHERE a.id=? AND u.id=?",
                    (pid,user_id)).fetchone():
                detail = "success" if _POSITIVE.fullmatch(n) else "failure"
                candidates.append(("feedback", q, "Отзыв на конкретный ответ: " + q
                                   + "\nПредыдущий ответ: " + prior, user_id, pid, prior))
    if (not character and not in_scene and not _unsafe(answer, secret) and len(answer) <= 240 and _PROMISE.fullmatch(_norm(answer))
            and not re.search(r"\b(?:если|пример|скажи|напиши фразу|повтори|от лица|играем)\b", n)):
        aq = _quote(answer)
        candidates.append(("promise", aq, "Тэнмиюка обещала в чате: " + aq
                           + " (Выполнение не подтверждено.)", assistant_id, None, None))
    for kind, quote, content, mid, pid, prior in candidates:
        key = _norm(quote)
        slotted=(kind=="preference" or kind=="event" and detail=="knowledge")
        if slotted:
            matches=_slot_matches(con,quote,prior)
            if matches and all(slot==_slot(quote,prior) for slot,_,_ in matches):
                # Repetition of the exact same source-qualified fact adds a receipt,
                # not another note, not a higher confidence score.
                for _,note,version in matches:
                    old=con.execute("""SELECT id,quote,prior_quote FROM experience_candidates WHERE memory_id=?
                        AND note_version=? AND cid=? AND kind=? AND status='accepted' AND superseded=0""",
                        (note,version,cid,kind)).fetchone()
                    if old and _norm(old[1])==_norm(quote) and old[2]==prior:
                        con.execute("INSERT OR IGNORE INTO experience_sources VALUES(?,?)",(old[0],mid))
                continue
        # A proposed tradition pins its particular reviewed source note, not
        # only a matching phrase. These target columns do NOT denote replacement.
        target = (basis["memoryId"],basis["version"]) if detail=="scene-tradition" and kind=="event" else (
            _target(con,quote,prior) if slotted else None)
        if target:
            key += "|" + target[0] + ":" + str(target[1])
        if kind in ("event", "promise") and detail!="knowledge":
            stamp = con.execute("SELECT created_utc FROM messages WHERE id=? AND conversation_id=?", (mid, cid)).fetchone()
            if stamp and re.match(r"^\d{4}-\d{2}-\d{2}T", stamp[0]):
                day = stamp[0][:10]
                content += "\nДата сообщения (UTC): " + day
                key += "|" + day
        if pid is not None:
            key += "|" + str(pid)
        if slotted:
            # An edited primary quote permanently invalidates the old candidate.
            # A fresh authored statement in this same chat deserves its own
            # review; never relink a new receipt to the invalidated old note.
            while (lost:=con.execute("""SELECT e.id FROM experience_candidates e
                WHERE e.cid=? AND e.kind=? AND e.dedup=? AND e.status<>'dismissed'
                  AND NOT EXISTS (SELECT 1 FROM experience_sources x JOIN messages m
                    ON m.id=x.message_id AND m.conversation_id=e.cid AND m.role='user'
                    WHERE x.candidate_id=e.id AND m.id=e.message_id
                    AND trim(m.content,char(9,10,13,32))=e.quote)""",(cid,kind,key)).fetchone()):
                key=_norm(quote)+"|reassert:"+lost[0]
        con.execute("""INSERT INTO experience_candidates(id,cid,message_id,prior_id,kind,text,quote,prior_quote,dedup,detail,target_id,target_version)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    (uuid4().hex, cid, mid, pid, kind, content, quote, prior, key,
                     detail if kind!="promise" else None, *(target or (None,None))))
        if context_source is not None and kind!="promise":
            con.execute("""INSERT OR IGNORE INTO reaction_context(candidate_id,source_id) SELECT id,?
                FROM experience_candidates WHERE cid=? AND kind=? AND message_id=? AND dedup=?""",(context_source,cid,kind,mid,key))
        con.execute("""INSERT OR IGNORE INTO experience_sources(candidate_id,message_id)
            SELECT id,? FROM experience_candidates WHERE cid=? AND kind=? AND dedup=?
            AND status<>'dismissed' AND superseded=0""",(mid,cid,kind,key))
    if candidates and detail=="style-error":
        _propose_habit(con,cid,user_id,secret)
    if candidates and con.execute("""SELECT 1 FROM experience_candidates WHERE status IN ('pending','dismissed')
            AND memory_id IS NULL LIMIT 1 OFFSET ?""",(_MAX_ROWS,)).fetchone():
        # Only the disposable review queue is bounded. Never charge retained
        # active notes, superseded evidence or a reviewed habit's witnesses to its quota.
        con.execute("""DELETE FROM experience_candidates WHERE rowid IN
                       (SELECT rowid FROM experience_candidates
                        WHERE status IN ('pending','dismissed') AND memory_id IS NULL AND NOT EXISTS (
                           SELECT 1 FROM habit_basis b JOIN experience_candidates h ON h.id=b.candidate_id
                           WHERE b.evidence_id=experience_candidates.id AND h.memory_id IS NOT NULL
                             AND h.status='accepted' AND h.superseded=0)
                        ORDER BY rowid DESC LIMIT -1 OFFSET ?)""", (_MAX_ROWS,))


_CLOSED = "Закрыто пользователем (это не подтверждение выполнения).\n"


def _note_value(entry, closed):
    return (_CLOSED if closed else "") + entry["text"]


def _index(con,note,value):
    con.execute("DELETE FROM memory_words WHERE note_id=?", (note,))
    con.executemany("INSERT INTO memory_words(word,note_id) VALUES(?,?)", ((w,note) for w in _terms(value)))


def _entry(con,row):
    e=dict(zip(_FIELDS,row))
    e["closed"],e["superseded"]=bool(e["closed"]),bool(e["superseded"])
    e["importance"]=note_importance(e["quote"],e["detail"])
    e["category"],e["evidence"]=classify(e["kind"],e["detail"],pending=e["status"]!="accepted")
    stamp=con.execute("SELECT created_utc,content,role FROM messages WHERE id=? AND conversation_id=?",(e["messageId"],e["sourceId"])).fetchone()
    e["observedAt"]=stamp[0] if stamp else None
    original=bool(stamp and stamp[1].strip()==e["quote"] and stamp[2]==("assistant" if e["kind"]=="promise" else "user"))
    if original and e["priorQuote"] is not None:
        former=con.execute("SELECT content FROM messages WHERE id=? AND conversation_id=?",
                           (e["priorMessageId"],e["sourceId"])).fetchone()
        original=bool(former and former[0]==e["priorQuote"])
    primary=con.execute("SELECT 1 FROM experience_sources WHERE candidate_id=? AND message_id=?",
                        (e["experienceId"],e["messageId"])).fetchone()
    original=original and bool(primary)
    if e["detail"]=="observed-habit":
        rows=con.execute("""SELECT m.id,b.answer_id,m.content,a.model,o.quote FROM habit_basis b
            JOIN experience_candidates o ON o.id=b.evidence_id AND o.status<>'dismissed' AND o.detail='style-error'
            JOIN experience_sources r ON r.candidate_id=o.id AND r.message_id=o.message_id
            JOIN messages m ON m.id=b.correction_id AND m.conversation_id=o.cid AND m.role='user'
            JOIN messages a ON a.id=b.answer_id AND a.conversation_id=o.cid AND a.role='assistant' AND a.model=m.model
            WHERE b.candidate_id=? ORDER BY m.id""",(e["experienceId"],)).fetchall()
        original=original and len(rows)==2 and len({r[1] for r in rows})==2 and len({r[3] for r in rows})==1 and all(
            r[2].strip()==r[4] and (rule:=_correction(r[2])) and rule[2]==e["text"] for r in rows)
        e["habitSources"]=[dict(messageId=i,priorMessageId=p,quote=q,model=m) for i,p,q,m,_ in rows] if original else []
    e["sourceValid"]=original
    e["warning"]=("Источник изменён. Нельзя подтвердить прежнюю цитату." if not original else
                  "Историческое наблюдение, не действующее знание." if e["superseded"] else None)

    e["evidenceCount"]=con.execute("SELECT count(*) FROM experience_sources WHERE candidate_id=?",(e["experienceId"],)).fetchone()[0]
    e["evidenceSources"]=[{"messageId":i,"observedAt":t} for i,t in con.execute("""SELECT m.id,m.created_utc
        FROM experience_sources s JOIN messages m ON m.id=s.message_id AND m.conversation_id=?
        WHERE s.candidate_id=? ORDER BY s.message_id DESC LIMIT 3""",(e["sourceId"],e["experienceId"]))]

    if original and e["detail"] in {"scene-decision","scene-outcome"}:
        e["decision"]=decision_fields(e["quote"])
    if e["detail"] in {"scene","scene-tradition","scene-decision","scene-outcome"}:
        e["scope"]="scene"
    if e["detail"]=="character":
        e["characterFacet"]=character_facet(e["quote"],e["priorQuote"]) if original else None
        e["scope"]="character"
        # Show a reason only if explicitly present, verbatim from the source.
        wording=e["priorQuote"] or e["quote"]
        reason=re.search(r"(?:потому\s+что|так\s+как)\s+(.+)$",wording,re.I|re.S)
        e["reason"]=reason[1] if reason else None
    target,version=e.pop("target_id"),e.pop("target_version")
    e["replacement"]=None
    if e["detail"]=="scene-tradition":
        from soul_development import authored_tradition,tradition_basis
        origin=tradition_basis(con,e["sourceId"],e["messageId"],authored_tradition(_norm(e["quote"])),pinned=e["priorMessageId"]) if e["priorMessageId"] else None
        e["traditionSource"]=origin if origin and (origin["memoryId"],origin["version"])==(target,version) else None
        if not e["traditionSource"]:
            e["sourceValid"]=False
            e["warning"]="Подтверждённый общий эпизод изменён или отозван."
    elif target and e["status"]=="pending":
        old=con.execute("""SELECT n.text,o.cid,o.message_id,o.quote FROM memory_notes n JOIN experience_candidates o
                           ON n.id=o.memory_id AND n.text=o.text AND n.version=o.note_version AND n.source_id=o.cid
                           WHERE n.id=? AND n.version=? AND o.superseded=0 AND o.status='accepted'""",(target,version)).fetchone()
        valid=bool(old and _target(con,e["quote"],e["priorQuote"])==(target,version))
        e["replacement"]={"memoryId":target,"version":version,"valid":valid,"text":old[0] if valid else None}
        if valid:
            e["replacement"].update(sourceId=old[1],messageId=old[2],quote=old[3])
    return e


def _closure(con,e,closed):
    if (e["kind"]!="promise" and e["detail"]!="topic") or e["status"]=="dismissed":
        raise ChatError("Это не открытая тема или обещание.",409)
    if e["closed"]==closed: return
    if e["memoryId"]:
        val=_note_value(e,closed)
        affected=con.execute("""UPDATE memory_notes SET text=?,version=version+1,updated_utc=?
            WHERE id=? AND text=? AND source_id=? AND version=(SELECT note_version FROM experience_candidates WHERE id=?)""",
            (val,datetime.now(timezone.utc).isoformat(),e["memoryId"],_note_value(e,e["closed"]),e["sourceId"],e["experienceId"])).rowcount
        if affected:
            _index(con,e["memoryId"],val)
            con.execute("UPDATE experience_candidates SET note_version=note_version+1 WHERE id=?",(e["experienceId"],))
    con.execute("UPDATE experience_candidates SET closed=? WHERE id=?",(int(closed),e["experienceId"]))


def _accept(con,e,body,secret):
    if e["status"]=="dismissed": raise ChatError("Сначала восстановите наблюдение.",409)
    if e["status"]=="accepted": return
    from persona_reply import canon_conflict
    if e["detail"]=="character" and any(canon_conflict(literal) for literal in (e["quote"],e["priorQuote"])):
        # Also protect explicitly flagged character candidates from older versions.
        raise ChatError("Эта черта противоречит постоянному канону. Память не изменена.",409)
    from soul_development import authored_tradition,tradition_basis
    if e["detail"]=="scene-tradition" and (custom:=authored_tradition(_norm(e["quote"]))):
        if not e.get("traditionSource") or e["priorMessageId"] is None or not tradition_basis(con,e["sourceId"],e["messageId"],custom,secret,pinned=e["priorMessageId"]):
            raise ChatError("Подтверждённый общий эпизод больше не доступен. Традиция не принята.",409)
    if not e["sourceValid"]: raise ChatError("Текст источника изменён. Проверьте наблюдение.",409)
    value=_note_value(e,e["closed"])
    if secret and secret in value: raise ChatError("Нельзя записывать ключ в память.")
    now=datetime.now(timezone.utc).isoformat(timespec="microseconds")
    replacement=e["replacement"]
    if replacement:
        ref=body.get("replace")
        if (not replacement["valid"] or not isinstance(ref,dict) or
                type(ref.get("version")) is not int or ref.get("version")!=replacement["version"] or
                ref.get("memoryId")!=replacement["memoryId"]):
            raise ChatError("Сравните старую и новую запись. Если старая изменилась, замена недоступна.",409)
        note,version=ref["memoryId"],ref["version"]+1
        con.execute("UPDATE experience_candidates SET superseded=1,memory_id=NULL WHERE memory_id=? AND status='accepted'", (note,))
        con.execute("UPDATE memory_notes SET text=?,source_id=?,updated_utc=?,version=? WHERE id=?",
                    (value,e["sourceId"],now,version,note))
    else:
        if "replace" in body:
            raise ChatError("Прежняя запись недоступна для замены.",409)
        # Another tab may have accepted the opposite preference since this
        # suggestion was created. Never silently create a conflicting fact.
        if e["detail"]=="observed-habit" and (_existing_habit(con,value) or _pending_opposite(con,value)):
            raise ChatError("Привычка уже есть в памяти или ожидает разбора другая явная просьба.",409)
        if (e["kind"]=="preference" or e["detail"]=="knowledge") and _slot_matches(con,e["quote"],e["priorQuote"]):
            raise ChatError("С момента наблюдения предпочтения изменились. Проверьте записи в памяти вручную.",409)
        note,version=uuid4().hex,1
        kind="lesson" if e["kind"]=="feedback" else "fact"
        con.execute("INSERT INTO memory_notes(id,version,kind,text,source_id,updated_utc) VALUES(?,1,?,?,?,?)",
                    (note,kind,value,e["sourceId"],now))
    _index(con,note,value)
    con.execute("UPDATE experience_candidates SET status='accepted',memory_id=?,note_version=? WHERE id=?",
                (note,version,e["experienceId"]))


class Experience:
    def __init__(self, database):
        self.db = database

    def handle(self, route, body, *, read_only=False, secret=None):
        if route == "experience-list":
            status = body.get("status", "pending")
            if status not in ("pending", "dismissed", "accepted", "open", "closed"):
                raise ChatError("Неизвестный список наблюдений.")
            sql, params = _SELECT + " WHERE status=?", [status]
            if status in ("open","closed"):
                sql = _SELECT+" WHERE status!='dismissed' AND (kind='promise' OR detail='topic') AND closed=?"
                params=[int(status=="closed")]
            if "conversationId" in body:
                cid = body["conversationId"]
                if not isinstance(cid, str) or not _ID.fullmatch(cid):
                    raise ChatError("Некорректный диалог.")
                sql += " AND cid=?"
                params.append(cid)
            offset = body.get("offset", 0)
            if type(offset) is not int or not 0 <= offset <= 2**31-1:
                raise ChatError("Некорректная страница наблюдений.")
            with self.db._connect() as con:
                rows = con.execute(sql + " ORDER BY message_id DESC,id LIMIT ? OFFSET ?", (*params, _PAGE + 1, offset)).fetchall()
                return {"entries": [_entry(con,r) for r in rows[:_PAGE]], "more": len(rows) > _PAGE}
        if read_only:
            raise ChatError("В резервном режиме наблюдения доступны только для чтения.", 403)
        if route not in ("experience-accept", "experience-dismiss", "experience-restore","experience-close","experience-reopen"):
            raise ChatError("Неизвестная команда наблюдений.", 404)
        ident = body.get("experienceId")
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise ChatError("Некорректная запись.")
        with self.db._write() as con:
            row = con.execute(_SELECT + " WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ChatError("Источник удалён или наблюдение больше не доступно.", 404)
            entry = _entry(con,row)
            status = entry["status"]
            if route == "experience-accept":
                _accept(con,entry,body,secret)
                if status=="pending" and entry["detail"]=="moment":
                    from queen_letters import mark_achievement
                    mark_achievement(con,entry,secret)
            elif route in ("experience-close","experience-reopen"):
                _closure(con,entry,route=="experience-close")
            else:
                if status == "accepted":
                    raise ChatError("Подтверждённую запись можно удалить в памяти.", 409)
                con.execute("UPDATE experience_candidates SET status=? WHERE id=?",
                            ("pending" if route == "experience-restore" else "dismissed", ident))
            return {"entry": _entry(con,con.execute(_SELECT + " WHERE id=?", (ident,)).fetchone())}
