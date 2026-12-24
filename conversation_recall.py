"""Read-only local recall of confirmed notes and explicitly requested past turns.

Neither drafts nor unconfirmed experience are searched. A past turn is a pair
of historical quotations, not a fact about the user or a new instruction.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import unicodedata
import semantic_embeddings as embeddings
import persistent_vectors as persistent

from cloudru import ChatError
from memory import _ID, _SELECT as NOTES, _entry, _terms, current_statement_slot, contradicts_slot, current_character_slot, character_slot_conflict
from local_retrieval import _private, words_for, aggregate, term_key, fiction_text, texts_fictional, parse_archive, parse_thread_archive, archive_window


def _now():
    return datetime.now(timezone.utc)


_YESTERDAY = (
    r"(?:о чем|про что|что) (?:мы )?(?:вчера (?:с тобой )?(?:говорили|обсуждали|обсудили)|"
    r"(?:говорили|обсуждали|обсудили) вчера)|"
    r"(?:на чем|где) (?:мы )?(?:вчера остановились|остановились вчера)|"
    r"(?:продолжим|продолжи|вспомним|вспомни) вчерашний (?:разговор|диалог)|"
    r"вернемся к вчерашнему (?:разговору|диалогу)")
_LAST = (r"(?:на чем|где) (?:мы )?остановились(?: в (?:прошлом|предыдущем) (?:разговоре|диалоге|чате))?|"
         r"(?:продолжим|продолжи|вспомним|вспомни) (?:наш )?(?:прошлый|предыдущий) (?:разговор|диалог)|"
         r"(?:о чем|про что|что) (?:мы )?(?:говорили|обсуждали) в (?:прошлый раз|предыдущем диалоге)")


_OPEN = r"(?:что (?:мы )?не закончили|что (?:у нас )?осталось обсудить|какие (?:у нас )?открытые темы|что ты обещала|какие обещания (?:у нас )?остались|что осталось незавершенным)"

_SOCIAL_CUES = {
    "past_tone": r"(?:(?:вспомни )?(?:мои отзывы о твоем тоне|мои реакции на твой тон|мои отзывы о манере общения)|какой тон (?:мне понравился|я (?:хвалил[аи]?|отмечал[аи]?)) (?:в (?:прошлом|том) разговоре|раньше))",
    "past_topics": r"(?:(?:вспомни )?(?:мои оценки (?:тем|наших тем)|мои отзывы о темах)|какие темы мне (?:тогда |раньше )?понравились)",
    "named_interests": r"(?:(?:вспомни )?(?:мои темы для разговора|мои интересы для беседы)|какие темы я (?:называл[аи]?|предлагал[аи]?) для (?:разговора|беседы))",
    "past_impression": r"(?:(?:вспомни )?(?:мои впечатления от (?:нашего |прошлого |того )?разговора|что я (?:говорил[аи]?|сказал[аи]?) о своих впечатлениях)|как я описал[аи]? свои (?:тогдашние чувства|впечатления от разговора))",
}
_SOCIAL_FILTERS = {"past_tone":"tone-reaction","past_topics":"topic-reaction",
                   "named_interests":"topic-interest","past_impression":"emotion-context"}
_SOCIAL_TEXT = ("Оценка тона предыдущего обмена со слов пользователя (не постоянное правило):",
                "Оценка темы предыдущего обмена со слов пользователя (не постоянное правило):",
                "Пользователь о теме для разговора:",
                "Пользователь о впечатлении от конкретного разговора (тогда, не о текущем состоянии):")


# Personal pronouns here refer only to an addressed fictional queen ("у тебя"),
# never to a user or an arbitrary named character. These are explicit lookups;
# ordinary task queries, hypothetical/quoted requests and current role mood do
# not search the authored-character facet collection.
_FACET_CUES = {
    "value": r"(?:(?:какие|каковы) (?:твои )?(?:принципы|ценности)(?: у (?:тэнмиюки|тебя))?|какие у (?:тэнмиюки|тебя) (?:принципы|ценности)|что ценит тэнмиюка в споре)",
    "habit": r"(?:какой привычкой обладает тэнмиюка|какие (?:привычки у (?:тэнмиюки|тебя)|у (?:тэнмиюки|тебя) привычки)|расскажи о (?:привычках тэнмиюки|своих привычках))",
    "trait": r"(?:какие черты характера у тэнмиюки|какой характер у тэнмиюки|какой у тэнмиюки характер|как тэнмиюка обычно ведет себя на совете)",
    "interest": r"(?:чем увлекается тэнмиюка|какие у тэнмиюки увлечения|какие увлечения у тэнмиюки)",
}

# Direct, fictional biography lookups. A question about the user's own life,
# a quoted request or an unrelated character must not search the queen's past.
# Generic «расскажи о жизни» is deliberately not a cross-thread recall cue.
_BIO_CUES={
    "life":r"(?:расскажи (?:о своей биографии|свою биографию|о жизни тэнмиюки|биографию тэнмиюки)|(?:твоя биография|биография тэнмиюки)|(?:какая у тебя биография|какова твоя биография|какова биография тэнмиюки))",
    "childhood":r"(?:расскажи (?:о своем детстве|о детстве тэнмиюки)|(?:каким было|вспомни) (?:твое детство|детство тэнмиюки))",
    "coming-of-age":r"(?:как (?:ты повзрослела|тэнмиюка повзрослела)|расскажи (?:о своем взрослении|о взрослении тэнмиюки))",
    "formative":r"(?:что (?:сформировало твой характер|сформировало характер тэнмиюки)|как сформировался (?:твой характер|характер тэнмиюки))",
    "dream":r"(?:о чем (?:ты мечтаешь|мечтает тэнмиюка)|какие (?:у тебя мечты|мечты у тэнмиюки)|какая мечта у тэнмиюки|расскажи о своих мечтах)",
    "aspiration":r"(?:к чему (?:ты стремишься|стремится тэнмиюка)|какие (?:у тебя стремления|стремления у тэнмиюки))",
    "tradition":r"(?:какие (?:у тебя традиции|традиции у тэнмиюки|у тебя ритуалы|ритуалы у тэнмиюки)|расскажи о своих традициях)",
    "favorite-place":r"(?:какое (?:у тебя любимое место|любимое место у тэнмиюки)|где (?:ты любишь бывать|любит бывать тэнмиюка))",
    "favorite-music":r"(?:какую музыку (?:ты любишь|любит тэнмиюка)|какая (?:твоя любимая музыка|любимая музыка у тэнмиюки))",
    "favorite-book":r"(?:какие книги (?:ты любишь|любит тэнмиюка)|какие (?:твои любимые книги|любимые книги у тэнмиюки))",
    "favorite-activity":r"(?:чем (?:ты любишь заниматься|любит заниматься тэнмиюка)|какие (?:твои любимые занятия|любимые занятия у тэнмиюки))",
    "symbol":r"(?:какой (?:у тебя символ|символ у тэнмиюки)|какие (?:у тебя символы|символы у тэнмиюки))",
    "association":r"(?:какие (?:у тебя ассоциации|ассоциации у тэнмиюки)|расскажи о своих ассоциациях)",
    "reflection":r"(?:о чем (?:ты размышляла в нашей истории|размышляла тэнмиюка в нашей истории)|(?:твои размышления|размышления тэнмиюки) в нашей истории)",
    "milestone":r"(?:какие важные события (?:были в твоей истории|были в жизни тэнмиюки)|вехи жизни тэнмиюки)",
    "belief":r"(?:во что (?:ты веришь как героиня|верит тэнмиюка)|какие (?:твои убеждения|убеждения у тэнмиюки))",
    "lesson":r"(?:чему (?:ты научилась в нашей истории|научилась тэнмиюка в нашей истории)|уроки (?:тэнмиюки|королевы) в нашей истории)",
    "revealed-trait":r"(?:какая (?:сторона твоего характера раскрылась|сторона характера тэнмиюки раскрылась)|что нового в характере тэнмиюки)",
    "honor-code":r"(?:какой (?:у тебя кодекс чести|кодекс чести у тэнмиюки|кодекс чести тэнмиюки|твой кодекс чести)|расскажи о (?:своем кодексе чести|кодексе чести тэнмиюки))",
    "power-cost":r"(?:какова цена (?:твоего могущества|могущества тэнмиюки)|какую цену (?:ты платишь за могущество|тэнмиюка платит за могущество)|расскажи о цене (?:своего могущества|могущества тэнмиюки))",
    "past-mystery":r"(?:какие (?:тайны есть в твоем прошлом|тайны прошлого у тэнмиюки|тайны прошлого тэнмиюки)|расскажи о (?:тайнах своего прошлого|тайнах прошлого тэнмиюки))",
    "tail-symbolism":r"(?:что (?:символизируют|означают) (?:твои (?:30|тридцать) хвостов|(?:30|тридцать) хвостов тэнмиюки)|в чем смысл (?:твоих (?:30|тридцати) хвостов|(?:30|тридцати) хвостов тэнмиюки))",
    "inner-conflict":r"(?:какие (?:у тебя внутренние противоречия|внутренние противоречия у тэнмиюки)|расскажи о (?:своих внутренних противоречиях|внутренних противоречиях тэнмиюки))",
    "cherished-memory":r"(?:какими (?:воспоминаниями ты дорожишь|воспоминаниями дорожит тэнмиюка)|какие воспоминания (?:тебе дороги|дороги тэнмиюке)|расскажи о дорогих тебе воспоминаниях в нашей истории)",

}
# Only explicit literary questions may suggest these source-backed notes.
# Asking a real person to send a letter, discussing fashion for work or asking
# "ты мне доверяешь?" are not requests to retrieve fictional relationship history.
_BIO_CUES.update({
    "public-private":r"(?:чем тэнмиюка отличается при дворе и наедине|как тэнмиюка ведет себя (?:при дворе и наедине|наедине))",
    "pride-choice":r"(?:как проявляется гордость тэнмиюки|в каких поступках видна гордость тэнмиюки)",
    "court-tastes":r"(?:какую одежду (?:любит|предпочитает) тэнмиюка|какие украшения носит тэнмиюка|какую атмосферу любит тэнмиюка во дворце)",
    "object-memory":r"(?:с какими вещами связаны воспоминания тэнмиюки|какие вещи дороги тэнмиюке в нашей истории)",
    "story-writing":r"(?:покажи (?:письма и дневники|письма|дневник) тэнмиюки|что написала тэнмиюка в (?:письме|дневнике))",
    "trust-episode":r"(?:как менялось доверие тэнмиюки в нашей истории|кому тэнмиюка доверилась в нашей истории)",
    "care-action":r"(?:как тэнмиюка проявляет заботу в нашей истории|как проявляется нежность тэнмиюки)",
    "shared-episode":r"(?:какие (?:подарки|прогулки|разговоры) были у тэнмиюки в нашей истории|какие общие эпизоды помнит тэнмиюка)",
    "shy-pride":r"(?:как тэнмиюка скрывает смущение|как тэнмиюка повела себя когда смутилась)",
    "reconciliation":r"(?:как тэнмиюка помирилась в нашей истории|какие разногласия были у тэнмиюки)",
    "story-language":r"(?:какие свои выражения у тэнмиюки|какие (?:свои фразы|обычаи) есть у тэнмиюки в нашей истории)",
})
_BIO_FACETS=frozenset({"biography","childhood","coming-of-age","formative","milestone"})


def _facet_cue(s):
    s=re.sub(r"^вспомни[, ]+", "", s)
    if re.fullmatch(r"(?:как (?:ты изменилась|изменилась тэнмиюка) в нашей истории|что изменилось в характере тэнмиюки|как менялся характер тэнмиюки|какие (?:уроки и перемены|изменения) были у тэнмиюки в нашей истории)",s):
        return "queen:development-profile"
    if re.fullmatch(r"(?:что составляет (?:твой внутренний мир|внутренний мир тэнмиюки)|расскажи о душе тэнмиюки|расскажи о своем внутреннем мире|какие (?:у тэнмиюки|у тебя) ценности и мечты)",s):
        return "queen:inner-profile"
    if re.fullmatch(r"(?:какие поступки и события (?:изменили твое мнение|изменили характер тэнмиюки)|как опыт (?:изменил твои убеждения|изменил тэнмиюку)|чему (?:ты научилась|научилась тэнмиюка) по ходу нашей истории)",s):
        return "queen:development-profile"
    if re.fullmatch(r"(?:какие общие моменты (?:ты помнишь|помнит тэнмиюка) в нашей истории|какие (?:наши )?совместные моменты важны тэнмиюке в нашей истории|какие моменты нашей истории тэнмиюка особенно ценит)",s):
        return "queen:shared-profile"
    if re.fullmatch(r"(?:какие (?:твои|тэнмиюки) привычки общения (?:изменились|поменялись)|как менялась (?:твоя манера общения|манера общения тэнмиюки) в нашей истории)",s):
        return "queen:voice-profile"
    for facet, pattern in _FACET_CUES.items():
        # No unnamed "какие принципы?" without an explicit person.
        if re.fullmatch(pattern,s) and re.search(r"тэнмиюк|\b(?:твои|тебя|своих)\b",s):
            return "queen:"+facet
    for cue,pattern in {
        "story-writing/letter":r"(?:покажи письма тэнмиюки|что написала тэнмиюка в письме)",
        "story-writing/diary":r"(?:покажи дневник тэнмиюки|что написала тэнмиюка в дневнике)",
        "court-tastes/dress":r"какую одежду (?:любит|предпочитает) тэнмиюка",
        "court-tastes/jewel":r"какие украшения носит тэнмиюка",
        "court-tastes/room":r"какую атмосферу любит тэнмиюка во дворце",
        "shared-episode/подарок":r"какие подарки были у тэнмиюки в нашей истории",
        "shared-episode/прогулка":r"какие прогулки были у тэнмиюки в нашей истории",
        "shared-episode/разговор":r"какие разговоры были у тэнмиюки в нашей истории",
        "story-language/phrase":r"(?:какие свои выражения у тэнмиюки|какие свои фразы есть у тэнмиюки в нашей истории)",
        "story-language/custom":r"какие обычаи есть у тэнмиюки в нашей истории",
    }.items():
        if re.fullmatch(pattern,s):return "queen:"+cue
    for facet,pattern in _BIO_CUES.items():
        if re.fullmatch(pattern,s):
            return "queen:"+facet
    return None


def _cue(text):
    s = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("ё","е").split()).rstrip(".?!")
    s = re.sub(r"^(?:(?:пожалуйста|давай|напомни|скажи|помнишь)[, ]+){0,2}", "", s)
    facet=_facet_cue(s)
    if facet:
        return facet
    # Social reactions are past, explicitly reported episodes, not personality
    # profiles. Only these direct requests opt into the matching reviewed bucket.
    for category, pattern in _SOCIAL_CUES.items():
        if re.fullmatch(pattern, s):
            return category
    if re.fullmatch(r"(?:вспомни )?(?:(?:какие (?:у нас )?)?(?:наши |общие )|какие у нас )шутки(?: и (?:наши |особые |общие )?выражения)?", s):
        return "shared" if "выражения" in s else "jokes"
    if re.fullmatch(r"(?:вспомни )?(?:какие (?:у нас )?)?(?:наши (?:особые |общие )?|особые |общие )выражения", s):
        return "expressions"
    if re.fullmatch(r"(?:вспомни )?(?:(?:какие решения (?:принимала|приняла) (?:тэнмиюка|королева)|"
                    r"что (?:решила|выбрала) (?:тэнмиюка|королева)) в (?:наших сценах|нашей сцене|этой сцене)|"
                    r"решения (?:тэнмиюки|королевы) в (?:нашей истории|наших сценах))",s):
        return "decisions"
    if re.fullmatch(r"(?:вспомни )?(?:чем обернулись решения|каковы последствия решений|"
                    r"к чему привели решения) (?:тэнмиюки|королевы) "
                    r"в (?:нашей истории|наших сценах|нашей сцене|этой сцене)",s):
        return "decision-results"
    if re.fullmatch(r"(?:какие (?:у нас |наши )традиции|расскажи о наших традициях|вспомни наши традиции) в (?:нашей истории|наших сценах)",s):
        return "story-traditions"
    if re.fullmatch(r"(?:наша история сцен|история наших сцен|(?:вспомни )?наши сцены|что было в наших сценах)",s):
        return "scenes"
    if re.fullmatch(_OPEN, s):
        return "open"
    if re.fullmatch(_YESTERDAY, s):
        return "yesterday"
    if re.fullmatch(r"(?:на чем|где) (?:мы )?остановились|продолжим(?: наш (?:разговор|диалог))?", s):
        return "bare"
    return "last" if re.fullmatch(_LAST, s) else None


def character_recall_requested(text):
    """Same explicit cue as the local preview, usable without touching storage."""
    if not isinstance(text,str) or not text.strip() or len(text)>1000:
        return False
    cue=_cue(text)
    return bool(cue and cue.startswith("queen:"))


# Same conversation plus immediately preceding message, not two convenient
# quotations matched by content. One render implementation for preview and send.
_PAIR = """SELECT a.conversation_id,u.id,a.id,c.title,u.content,a.content,u.created_utc,a.created_utc
           FROM messages a JOIN conversations c ON c.id=a.conversation_id JOIN messages u ON u.id=(
             SELECT max(p.id) FROM messages p WHERE p.conversation_id=a.conversation_id AND p.id<a.id)
           WHERE a.role='assistant' AND u.role='user'"""
_REPAIR = "Отрывок изменился или больше недоступен. Проверьте подбор заново."


def _time(stamp):
    try:
        dt = datetime.fromisoformat(stamp)
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError,OverflowError):
        return None


def _render(row, cid, secret, fiction=False, *, same_thread=False):
    if not row:
        return None
    scid, uid, aid, title, user, answer, us, ans = row
    if not title or not user or not answer or len(title)>128 or len(user)>1100 or len(answer)>1500:
        return None  # Do not silently crop an undisclosed remainder.
    if any(_private(s,secret) for s in (title,user,answer)) or not _time(us) or not _time(ans):
        return None
    time_label = _time(ans).strftime("%Y-%m-%d %H:%M UTC")
    label = "Цитата вымышленной сцены" if fiction or texts_fictional(user, answer) else "Фрагмент прошлого диалога"
    # An automatic title may be taken from a different model's first turn.
    # No title quotation is needed to identify the currently open thread.
    heading=(("Цитата вымышленной сцены из этого диалога" if label.startswith("Цитата") else
              "Старый фрагмент этого диалога") if same_thread else f"{label} «{title}»")
    text = (f"{heading} · {time_label}\n"
            f"Пользователь: {user}\nТэнмиюка: {answer}")
    # Bind source, destination, timestamps, both raw contents and their exact display.
    wire = json.dumps([*row,cid,text],ensure_ascii=True,separators=(",",":"))
    return {"conversationId":scid, "userId":uid, "assistantId":aid,
            "digest":hashlib.sha256(wire.encode("ascii")).hexdigest(), "text":text}


def _note_scope(text,query):
    # Categories above bypass ordinary ranking entirely. The same guard runs
    # after persisted-vector hits and before on-demand embedding candidates.
    # Manual local browsing, explicit version consent and source checks remain intact.
    from experience import _SCENE_DECISION_PREFIX, _SCENE_RESULT_PREFIX
    if text.startswith((_SCENE_DECISION_PREFIX,_SCENE_RESULT_PREFIX)):
        return False  # These episodes have explicit reviewed category lookups.
    if text.startswith(_SOCIAL_TEXT):
        return False
    if text.startswith("Художественный вкус Тэнмиюки (не факт о хозяине):"):
        return wants_fiction(query) or bool(re.search(
            r"(?:вкус\w*|любит|нравится|предпочита\w*)\s+(?:самой )?тэнмиюк\w*|тэнмиюк\w*[^.!?]{0,20}(?:любит|предпочита\w*)",query,re.I))
    return not fiction_text(text) or wants_fiction(query)


def _semantic_notes(con,query,secret,root,existing,limit):
    if not limit or not _semantic_allowed(root,query,secret): return []
    scopes=[1,2] if wants_fiction(query) else ([2] if _note_scope("Художественный вкус Тэнмиюки (не факт о хозяине):",query) else [0])
    found=[]
    stored=persistent.search(con,root,"note",query,scopes)
    if stored is not None:
        for _,key,digest,_,_ in stored:
            if key in existing:continue
            row=con.execute(NOTES+" WHERE n.id=? AND "+persistent._ACTIVE,(key,)).fetchone()
            if not row or persistent.stamp(row)!=digest:continue
            item=_entry(row)
            if (_note_scope(item["text"],query) and not _private(item["text"],secret)
                    and not _private(item["sourceTitle"] or "",secret)):
                found.append(dict(item,matchType="semantic"))
                if len(found)==limit:return found
    rows=con.execute(NOTES+" WHERE "+persistent._ACTIVE+""" AND NOT EXISTS
        (SELECT 1 FROM vector_sources v WHERE v.note_id=n.id AND v.model=? AND v.state IN ('done','skipped'))
        ORDER BY n.updated_utc DESC,n.id LIMIT ?""",(persistent.MODEL_KEY,embeddings.MAX_DOCS,))
    candidates={}
    for row in rows:
        item=_entry(row)
        kind=2 if item["text"].startswith("Художественный вкус Тэнмиюки (не факт о хозяине):") else int(fiction_text(item["text"]))
        if (kind in scopes and item["memoryId"] not in existing and _note_scope(item["text"],query)
                and not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret)):
            candidates[item["memoryId"]]=item
    order=embeddings.rank(root,query,[(k,v["text"]) for k,v in candidates.items()])
    return found+[dict(candidates[k],matchType="semantic") for k in order[:limit-len(found)]]


def _semantic_allowed(root,query,secret):
    # Expensive inference only for substantial queries, explicitly invoked
    # search, and an installation that the user deliberately enabled.
    return (root is not None and not _private(query,secret) and len(query.strip())>=8
            and bool(words_for(query)[0]) and embeddings.status(root)["state"] in ("available","ready"))


_NOTE_SEARCH = re.compile(r"^(?:(?:вспомни|напомни)[:, ]+(?:мне )?(?:(?:про|о|об) )?|(?:найди|поищи) в памяти[:, ]+(?:про )?)(.+)$",re.I)


def _situated_lesson(con, text, model, secret):
    """Max one exact, confirmed note; no earlier trial text is returned.

    Newest reported result for that specific version/model/situation wins;
    a later failure suppresses the older success. Generic praise, multi-note
    trials and revoked or stale sources are not attributable.
    """
    from local_retrieval import situation_key
    from cloudru import valid_model_id
    if not valid_model_id(model):
        return None
    current=situation_key(text)
    if not current:
        return None
    rows=con.execute("""SELECT n.id,n.version,n.kind,n.text,n.source_id,c.title,n.updated_utc,
                 t.outcome,p.content,a.content,f.content
        FROM lesson_trials t JOIN messages a ON a.id=t.answer_id AND a.role='assistant' AND a.model=?
        JOIN messages p ON p.id=t.prompt_id AND p.role='user' AND p.model=a.model AND p.conversation_id=a.conversation_id
        JOIN messages f ON f.id=t.feedback_id AND f.role='user' AND f.conversation_id=a.conversation_id
        JOIN memory_notes n ON n.id=t.note_id AND n.version=t.version
        LEFT JOIN conversations c ON c.id=n.source_id
        WHERE t.single_ref=1 AND t.outcome IN ('reported_success','reported_failure') AND """
        +persistent._ACTIVE+""" ORDER BY t.feedback_id DESC,t.note_id LIMIT 64""",(model,))
    checked=set()
    for row in rows:
        ident,version=row[:2]
        if (ident,version) in checked or situation_key(row[8])!=current:
            continue
        checked.add((ident,version))
        item=_entry(row)
        if (row[7]!="reported_success" or not _current_note(item)
                or any(_private(x,secret) for x in (row[3],row[5] or "",*row[8:]))):
            continue
        return dict(item,matchType="reported_result",matchReason="В похожем вопросе с этой моделью вы отметили, что совет помог.")
    return None


def _transfer_lead(con,text,model,secret):
    """Offer one exact current note for an explicitly named objective.

    No matching by guessed topic, no prompt from another conversation in the
    response. Positive evidence in two other named conditions is a lead only;
    the new condition is not proven. Consent and normal memory validation
    still govern sending the selected note.
    """
    from cloudru import valid_model_id
    from growth_lab import _transfer_task,transfer_lab
    from lesson_review import _trial_entries
    if not valid_model_id(model) or _private(text,secret) or fiction_text(text):return None
    parsed=_transfer_task(text)
    if not parsed or parsed[0]!="condition":return None
    # Incomplete observation sets cannot establish that all sound retained
    # trials were positive. Avoid scanning the entire archive at chat time.
    if con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM lesson_trials LIMIT 97)").fetchone()[0]>96:return None
    selected=_trial_entries(con,"",secret)
    if selected["more"]:return None
    evidence=transfer_lab(con,selected,secret)
    if evidence["limited"]:return None
    leads=[]
    for group in evidence["groups"]:
        if (group["model"]!=model or group["kind"]!="condition"
                or group["metric"]!="reported_outcome" or group["status"]!="consistent_positive"):continue
        ident,version=group["memoryId"],group["version"]
        # Competing retained negative or unresolved practical uses suppress
        # a transfer recommendation rather than cherry-picking successes.
        related=[r for r in selected["entries"] if r["memoryId"]==ident and r["version"]==version and r["model"]==model]
        if any(not r["singleSelection"] or r["outcome"]!="reported_success" for r in related):continue
        conditions=set();answers=set();feedback=set();valid=True
        for bucket in group["contexts"]:
            if bucket["negative"] or bucket["unknown"] or len(bucket["sources"])!=bucket["positive"]:
                valid=False;break
            for src in bucket["sources"]:
                aid,mid=src["answerId"],src["messageId"]
                if aid in answers or mid in feedback or mid<=aid or src.get("observation")!="positive":
                    valid=False;break
                row=con.execute("SELECT content FROM messages WHERE id=? AND conversation_id=? AND role='user' AND model=?",
                    (src["promptId"],src["conversationId"],model)).fetchone()
                sample=_transfer_task(row[0]) if row else None
                if not sample or sample[:2]!=parsed[:2]:
                    valid=False;break
                conditions.add(sample[2]);answers.add(aid);feedback.add(mid)
            if not valid:break
        if not valid or len(conditions-{parsed[2]})<2:continue
        row=con.execute(NOTES+" WHERE n.id=? AND n.version=? AND "+persistent._ACTIVE,(ident,version)).fetchone()
        if not row:continue
        item=_entry(row)
        if not _current_note(item) or _private(item["text"],secret) or _private(item["sourceTitle"] or "",secret):continue
        leads.append(item)
    # No guessing when two different approaches fit the same objective.
    unique={(r["memoryId"],r["version"]):r for r in leads}
    if len(unique)!=1:return None
    return dict(next(iter(unique.values())),matchType="transfer_lead",
                matchReason="Есть положительные отзывы в двух других явно названных условиях; применимость здесь ещё не проверена.")


def _current_note(item):
    """Date-labeled history remains findable deliberately, not current facts."""
    return item.get("freshness",{}).get("state") not in {"expired","dated","invalid-date"}


def _notes(con, text, secret,root=None,model=None):
    wanted,threshold=words_for(text)
    if not wanted: return []
    slots=",".join("(?,?,?)" for _ in wanted)
    personal_search=_NOTE_SEARCH.fullmatch(text.strip().rstrip(".?!"))
    # Don't let an untested lesson crowd out an ordinary relevant fact.
    scope=""
    scope_args=()
    if not personal_search:
        # Keep the older, independently verified source: a real advice reply
        # and the author's explicit positive report, reviewed into memory.
        # This is not a successful *trial* or a claim that the note caused it.
        # The no-model local API can still browse this evidence; with an exact
        # selected model the real advice must have come from that model.
        target=model if isinstance(model,str) else (None if model is None else "")
        scope=""" AND (n.kind<>'lesson' OR EXISTS (
            SELECT 1 FROM experience_candidates e JOIN messages a
              ON a.id=e.prior_id AND a.role='assistant' AND a.conversation_id=e.cid AND a.content=e.prior_quote
            WHERE e.memory_id=n.id AND e.note_version=n.version AND e.status='accepted' AND e.superseded=0
              AND e.kind='feedback' AND e.detail='success' AND e.cid=n.source_id AND e.text=n.text
              AND (? IS NULL OR a.model=?)))
            AND NOT EXISTS (SELECT 1 FROM lesson_trials t JOIN messages a ON a.id=t.answer_id
              JOIN messages f ON f.id=t.feedback_id AND f.conversation_id=a.conversation_id AND f.role='user'
              WHERE t.note_id=n.id AND t.version=n.version AND t.single_ref=1 AND t.outcome='reported_failure'
                AND (? IS NULL OR a.model=?)) """
        scope_args=(target,target,target,target)
    rows=con.execute(f"WITH wanted(word,ord,literal) AS (VALUES {slots}) "+NOTES+"""
        JOIN memory_words w ON w.note_id=n.id JOIN wanted k ON k.word=w.word
        WHERE """+persistent._ACTIVE+scope+""" GROUP BY n.id HAVING count(DISTINCT k.ord)>=?
        ORDER BY count(DISTINCT k.ord) DESC,count(DISTINCT CASE WHEN k.literal=1 THEN k.ord END) DESC,
        n.updated_utc DESC,n.id LIMIT 24""", (*[v for record in wanted for v in record],*scope_args,threshold))
    found = []
    for row in rows:
        item = _entry(row)
        if not personal_search and not _current_note(item):continue
        if not _note_scope(item["text"],text):
            continue
        if not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret):
            found.append(item)
            if len(found)==3:
                break
    request=personal_search
    if request and len(found)<3:
        found.extend(_semantic_notes(con,request[1],secret,root,{r["memoryId"] for r in found},3-len(found)))
    return found



def _reviewed_notes(con, cue, secret):
    # These category buttons/cues are not a broad lexical search. Only the
    # currently confirmed, still unedited note with a matching observation
    # qualifies. A similarly titled manual note is not a shared joke.
    filters = {"open": "(e.kind='promise' OR e.detail='topic')",
               "jokes": "e.detail='joke'", "expressions": "e.detail='expression'",
               "shared": "e.detail IN ('expression','joke')",
               "decisions":"e.kind='event' AND e.detail='scene-decision'",
               "decision-results":"e.kind='event' AND e.detail IN ('scene-decision','scene-outcome')",
               "story-traditions":"e.kind='event' AND e.detail='scene-tradition'",
               "scenes":"(e.kind='event' AND (e.detail='scene' OR (e.detail IS NULL AND n.text LIKE 'Вымышленное событие (только внутри сцены): %')))"}
    filters.update({key:"e.detail=?" for key in _SOCIAL_FILTERS})
    selected = filters[cue]
    order="m.created_utc DESC,m.id DESC" if cue in {"scenes","decisions","decision-results"} else "n.updated_utc DESC,n.id"
    rows = con.execute("""SELECT n.id,n.version,n.kind,n.text,n.source_id,c.title,n.updated_utc,e.quote
        FROM memory_notes n LEFT JOIN conversations c ON c.id=n.source_id""" +
        f""" JOIN experience_candidates e ON e.memory_id=n.id
        JOIN messages m ON m.id=e.message_id
        WHERE e.status='accepted' AND {selected} AND {persistent._ACTIVE}
          AND e.closed=0 AND e.superseded=0 AND e.note_version=n.version AND e.cid=n.source_id AND e.text=n.text
        ORDER BY {order} LIMIT 24""", (_SOCIAL_FILTERS[cue],) if cue in _SOCIAL_FILTERS else ())
    found = []
    for row in rows:
        item = _entry(row)
        if cue=="decision-results":
            from experience import decision_fields
            if not (fields:=decision_fields(row[-1])) or not fields["outcome"]:
                continue
        if not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret):
            found.append(item)
            if len(found)==3:
                break
    return list(reversed(found)) if cue in {"scenes","decisions","decision-results"} else found


def _queen_notes(con,facet,secret):
    from experience import character_facet,_norm
    from queen_biography import descriptor,subkind
    facet,_,specific=facet.partition("/")
    # Decode the same finite author/proposal+endorsement forms used by experience;
    # neither a manually titled note nor the model's suggestion is proof of a trait.
    rows=con.execute("""SELECT n.id,e.quote,e.prior_quote FROM experience_candidates e
        JOIN memory_notes n ON n.id=e.memory_id WHERE e.detail='character'
        AND e.status='accepted' AND e.closed=0 AND e.superseded=0
        AND e.note_version=n.version AND e.cid=n.source_id AND e.text=n.text AND """+
        persistent._ACTIVE+" ORDER BY n.updated_utc DESC,n.id LIMIT 512")
    found=[];used_facets=set()
    development={"belief","lesson","revealed-trait","reflection","habit"}
    inner={"value","belief","inner-conflict","dream","aspiration","favorite-activity","tradition","habit","interest"}
    profiles={"development-profile":development,"inner-profile":inner,
              "shared-profile":{"cherished-memory","shared-episode","object-memory","trust-episode","reconciliation","care-action"},
              "voice-profile":{"habit","story-language","lesson","revealed-trait","trait"}}
    for key,quote,prior in rows:
        if _private(quote,secret) or (prior is not None and _private(prior,secret)):continue
        actual=character_facet(quote,prior)
        if specific and subkind(descriptor(_norm(quote)))!=specific:continue
        allowed=(actual in profiles[facet] if facet in profiles else actual in _BIO_FACETS if facet=="life" else actual==facet)
        if not allowed or facet in profiles and actual in used_facets:
            continue
        row=con.execute(NOTES+" WHERE n.id=?",(key,)).fetchone()
        item=_entry(row)
        if not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret):
            if facet in profiles:
                used_facets.add(actual)
                item.update(matchType="character_profile")
            found.append(item)
            if len(found)==3:
                break
    return found


def wants_fiction(query):
    return bool(re.search(r"\b(?:сцен[ауеы]|сюжет\w*|вымышлен\w*|персонаж\w*)\b",query,re.I))


def _fiction_index(con,aid):
    flag=con.execute("SELECT fiction FROM history_pair_index WHERE answer_id=?",(aid,)).fetchone()
    return bool(flag and flag[0])


def _excerpt(text,wanted,width=300,anchor=None):
    if len(text)<=width: return text
    # Prefer a matching term as the centre; every displayed character inside
    # the ellipses is literal and from this message, never generated.
    if anchor is None:
        anchor=0
        for m in re.finditer(r"[^\W_]+",text):
            if wanted.intersection(_terms(m[0])):
                anchor=m.start(); break
    start=max(0,min(anchor-width//3,len(text)-width))
    return ("…" if start else "")+text[start:start+width]+("…" if start+width<len(text) else "")


def _local_turn(row,fictional,secret,words,chunk=None):
    if not row: return None
    scid,uid,aid,title,user,answer,us,ans=row
    if (not user or not answer or not title or len(title)>128 or len(user)>12000 or len(answer)>24000 or
            not _time(us) or not _time(ans) or any(_private(x,secret) for x in (title,user,answer))):
        return None
    offsets={chunk[0]:chunk[1]} if chunk else {}
    clipped = len(user)>300 or len(answer)>300
    label="Вымышленная сцена" if fictional else "Цитата из переписки"
    if clipped: label+=" (сокращено)"
    return {"conversationId":scid,"userId":uid,"assistantId":aid,"excerpt":clipped,
            "text":f"{label} «{title}» · {_time(ans):%Y-%m-%d %H:%M UTC}\n"
                   f"Пользователь: {_excerpt(user,words,anchor=offsets.get(1))}\nТэнмиюка: {_excerpt(answer,words,anchor=offsets.get(2))}"}


def _find_pairs(con,query,cid,zone,secret,local,root=None,*,current_model=None):
    window,subject,oldest=archive_window(query,_now().astimezone(zone).date())
    if window is False:
        return [],False
    wanted,threshold=words_for(subject)
    if not wanted and (not window or subject.strip()):
        return [],False
    args=[]
    if wanted:
        slots=",".join("(?,?,?)" for _ in wanted)
        pre=f"WITH wanted(term,ord,literal) AS (VALUES {slots}) "
        args.extend(v for term,ord_,lit in wanted for v in (term_key(term),ord_,lit))
        sql=("SELECT h.answer_id,h.fiction,"+aggregate()+" FROM wanted k "
             "JOIN history_term_index t ON t.term=k.term JOIN history_pair_index h ON h.answer_id=t.answer_id ")
    else:
        pre=""
        sql="SELECT h.answer_id,h.fiction,0 AS hits,0 AS direct FROM history_pair_index h "
    sql+="JOIN messages a ON a.id=h.answer_id WHERE 1=1 "
    if current_model is not None:
        # Exclude the last ten pairs of THIS model even when other models were
        # interleaved. Require the exact model of both halves of the stored pair.
        # This is deliberately stricter than the normal adjacent context budget.
        sql+=""" AND h.cid=? AND a.model=?
               AND EXISTS(SELECT 1 FROM messages u WHERE u.id=h.user_id AND u.role='user'
                          AND u.conversation_id=h.cid AND u.model=?)
               AND h.answer_id<(SELECT m.id FROM messages m WHERE m.conversation_id=?
                    AND m.role='assistant' AND m.model=? ORDER BY m.id DESC LIMIT 1 OFFSET 9) """
        args.extend([cid,current_model,current_model,cid,current_model])
    elif not local and cid:
        sql+=" AND h.cid<>? "
        args.append(cid)
    if window:
        try:
            start=datetime.combine(window[0],datetime.min.time(),tzinfo=zone).astimezone(timezone.utc)
            end=datetime.combine(window[1]+timedelta(days=1),datetime.min.time(),tzinfo=zone).astimezone(timezone.utc)
        except OverflowError:
            return [],False
        sql+=" AND julianday(a.created_utc)>=julianday(?) AND julianday(a.created_utc)<julianday(?) "
        args.extend([start.isoformat(timespec="milliseconds"),end.isoformat(timespec="milliseconds")])
    if not local:
        # Undifferentiated archive lookups never proactively attach roleplay to real life.
        sql+=" AND h.fiction=? AND h.previewable=1 "
        args.append(int(wants_fiction(subject)))
    if wanted:
        sql+=" GROUP BY h.answer_id HAVING hits>=? "
        args.append(threshold)
    # Search all matching *postings*, never every raw chat. Re-read bounded candidates
    # only; cap the number of unindexed/excluded/sensitive documents inspected.
    chrono="ASC" if oldest else "DESC"
    order=(f"julianday(a.created_utc) {chrono},h.answer_id {chrono}" if oldest else "hits DESC,direct DESC,a.created_utc DESC,h.answer_id DESC")
    keys=con.execute(pre+sql+" ORDER BY "+order+" LIMIT 48",args)
    result=[]
    maximum=10 if local else 1
    first_score=None
    for aid,fictional,hits,direct in keys:
        row=con.execute(_PAIR+" AND a.id=?",(aid,)).fetchone()
        turn=(_local_turn(row,fictional,secret,{w for w,_,_ in wanted}) if local else _render(row,cid,secret,fictional,same_thread=current_model is not None))
        if not turn: continue
        if current_model is not None and (not row or bool(fictional)!=bool(wants_fiction(subject))
                or (not fictional and texts_fictional(row[4],row[5]))):
            continue
        if len(result)==maximum:
            # Equal-strength different episodes are ambiguous in this mode.
            # The user can narrow the topic/date or use the local history view.
            if current_model is not None and (hits,direct)==first_score:return [],True
            return result,True
        first_score=(hits,direct)
        turn["localDate"]=_time(row[-1]).astimezone(zone).date().isoformat()
        turn["matchType"]="date" if not wanted else ("lexical" if direct==hits else "related")
        turn["sourceType"]="scene" if fictional else "conversation"
        result.append(turn)
    if current_model is None and window is None and not oldest and len(result)<maximum and _semantic_allowed(root,subject,secret):
        exclude={r["assistantId"] for r in result}
        fictional=int(wants_fiction(subject))
        stored=persistent.search(con,root,"pair",subject,[fictional],exclude_cid=cid if not local else "",short=not local)
        if stored is not None:
            for _,aid,digest,part,offset in stored:
                if aid in exclude:continue
                row=con.execute(_PAIR+" AND a.id=?",(aid,)).fetchone()
                if not row or persistent.stamp(row)!=digest:continue
                turn=(_local_turn(row,fictional,secret,set(),chunk=(part,offset)) if local
                      else _render(row,cid,secret,fictional))
                if not turn:continue
                if len(result)==maximum:return result,True
                result.append(dict(turn,localDate=_time(row[-1]).astimezone(zone).date().isoformat(),
                                   matchType="semantic",sourceType="scene" if fictional else "conversation"))
            if len(result)==maximum:return result,False
        sql="""SELECT h.answer_id,h.fiction FROM history_pair_index h WHERE h.fiction=? AND NOT EXISTS
            (SELECT 1 FROM vector_sources v WHERE v.answer_id=h.answer_id AND v.model=? AND v.state IN ('done','skipped'))"""
        args=[int(wants_fiction(subject)),persistent.MODEL_KEY]
        if not local:
            sql+=" AND previewable=1 AND cid<>?"
            args.append(cid)
        sql+=" ORDER BY answer_id DESC LIMIT ?"
        rows=con.execute(sql,(*args,embeddings.MAX_DOCS))
        turns,passages={},[]
        for aid,fictional in rows:
            if aid in exclude: continue
            row=con.execute(_PAIR+" AND a.id=?",(aid,)).fetchone()
            turn=_local_turn(row,fictional,secret,set()) if local else _render(row,cid,secret,fictional)
            if turn is None: continue
            # Reuse the same source/privacy gates, revalidate complete source
            # texts first, then bound inference on both sides of the pair.
            turns[aid]=dict(turn,localDate=_time(row[-1]).astimezone(zone).date().isoformat(),
                            matchType="semantic",sourceType="scene" if fictional else "conversation")
            passages.append((aid,row[4][:690]+"\n"+row[5][:690]))
        order=embeddings.rank(root,subject,passages)
        spare=maximum-len(result)
        result.extend(turns[k] for k in order[:spare])
        if len(order)>spare: return result,True
    return result,False


def _old_in_thread(con,text,cid,model,offset,secret):
    from cloudru import valid_model_id
    if not cid or not valid_model_id(model) or not isinstance(text,str) or _private(text,secret):
        return None
    if type(offset) is not int or not -840<=offset<=840:return None
    query=parse_thread_archive(text)
    if not query or re.search(r"\bили\b",query):return None
    zone=timezone(timedelta(minutes=offset))
    turns,_=_find_pairs(con,query,cid,zone,secret,False,current_model=model)
    if not turns:return None
    turn=turns[0]
    # The additional binding prevents reuse after changing question, selected
    # model or local date interpretation; the underlying digest includes the
    # exact source/destination, title, raw messages, timestamps and rendering.
    wire=json.dumps(["older-current-v1",turn["digest"],text.strip(),model,offset],ensure_ascii=True,separators=(",",":"))
    return dict(turn,scope="older-current",digest=hashlib.sha256(wire.encode("ascii")).hexdigest())


def _current_conflicts(con,text,slot,secret,ordinary):
    # Source-reviewed slot conflicts, plus direct manual notes surfaced by
    # literal/semantic search. Full send validation does not depend on this cap.
    candidates=list(ordinary)
    # Look up shared slot vocabulary through existing postings, not a scan of
    # every accepted experience on every statement. Also covers directly saved
    # notes when opposing values ("кратко"/"подробно") share no literal terms.
    slotname=slot[0]
    anchors={
        "length":"ответы кратко коротко подробно","theme":"тема",
        "humor":"шутишь","address-frequency":"хозяином обращайся",
        "question-frequency":"вопросы вопросом","repetition":"повторяй",
        "question-count":"вопрос","register":"официоза","question-repeat":"вопрос",
        "disagreement":"согласна",
    }.get(slotname,"")
    if slotname.startswith("project-launcher:"):anchors="файл запуска запускной"
    elif slotname.startswith(("personal-attitude:","discussion-subject:")):
        anchors=text+" "+slotname.partition(":")[2]
    terms=_terms(anchors)[:24]
    if terms:
        marks=",".join("?" for _ in terms)
        rows=con.execute(NOTES+" WHERE n.id IN (SELECT w.note_id FROM memory_words w WHERE w.word IN ("+
                         marks+")) AND "+persistent._ACTIVE+" ORDER BY n.updated_utc DESC,n.id LIMIT 48",terms)
        seen={item["memoryId"] for item in candidates}
        candidates.extend(_entry(row) for row in rows if row[0] not in seen)
    found=[]
    for item in candidates:
        if (contradicts_slot(slot,item["text"]) and not _private(item["text"],secret)
                and not _private(item.get("sourceTitle") or "",secret)):
            found.append({k:item.get(k) for k in ("memoryId","version","text","sourceId","sourceTitle")})
            if len(found)==4:break
    return found


def _cid(cid):
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)):
        raise ChatError("Некорректный текущий диалог.")


class Recall:
    def __init__(self, database):
        self.db = database

    def preview(self, text, cid="", offsetMinutes=0, secret=None, *, model=None):
        _cid(cid)
        if (not isinstance(text,str) or len(text)>12000 or type(offsetMinutes) is not int
                or not -840 <= offsetMinutes <= 840):
            raise ChatError("Проверьте текст или часовой пояс.")
        result = {"memories":[], "turns":[]}
        if not text.strip() or len(text)>1000 or _private(text,secret):
            return result
        cue = _cue(text)
        # A bare continuation naturally points to the active chat. Its ordinary
        # history is available there; do not guess a different conversation.
        if cid and cue=="bare":
            return result
        zone = timezone(timedelta(minutes=offsetMinutes))
        with self.db._connect() as con:
            con.execute("BEGIN")
            if cue and cue.startswith("queen:"):
                result["memories"]=_queen_notes(con,cue[6:],secret)
                return result
            if cue in ("open","shared","jokes","expressions","scenes","story-traditions","decisions","decision-results") or cue in _SOCIAL_FILTERS:
                result["memories"] = _reviewed_notes(con,cue,secret)
                return result
            if parse_thread_archive(text):
                turn=_old_in_thread(con,text,cid,model,offsetMinutes,secret)
                if turn:result["turns"].append(turn)
                return result
            archive = parse_archive(text)
            if archive:
                result["turns"],_ = _find_pairs(con,archive,cid,zone,secret,False,self.db.path.parent.parent)
                return result
            if not cue:
                ordinary=_notes(con,text,secret,self.db.path.parent.parent,model)
                explicit=bool(_NOTE_SEARCH.fullmatch(text.strip().rstrip(".?!")))
                suggestion=None if explicit else (_situated_lesson(con,text,model,secret) or _transfer_lead(con,text,model,secret))
                if suggestion:
                    ordinary=[suggestion]+[r for r in ordinary if r["memoryId"]!=suggestion["memoryId"]]
                slot=current_statement_slot(text)
                if slot:
                    conflicts=_current_conflicts(con,text,slot,secret,ordinary)
                    if conflicts:result["conflicts"]=conflicts
                    ordinary=[r for r in ordinary if not contradicts_slot(slot,r["text"])]
                charslot=current_character_slot(text)
                if charslot:
                    rows=con.execute(NOTES+""" WHERE n.id IN (SELECT e.memory_id FROM experience_candidates e
                        WHERE e.detail='character' AND e.status='accepted' AND e.superseded=0 AND e.closed=0)
                        AND """+persistent._ACTIVE+" ORDER BY n.updated_utc DESC,n.id LIMIT 96").fetchall()
                    conflicts=[]
                    for row in rows:
                        item=_entry(row)
                        if (character_slot_conflict(con,charslot,item["memoryId"],item["version"]) and
                                not _private(item["text"],secret) and not _private(item.get("sourceTitle") or "",secret)):
                            conflicts.append({k:item.get(k) for k in ("memoryId","version","text","sourceId","sourceTitle")})
                            if len(conflicts)==4:break
                    if conflicts:result["conflicts"]=conflicts
                    ordinary=[r for r in ordinary if not character_slot_conflict(con,charslot,r["memoryId"],r["version"])]
                result["memories"]=ordinary[:3]
                return result
            args = [cid]
            sql = _PAIR + " AND a.conversation_id<>?"
            if cue == "yesterday":
                end = _now().astimezone(zone).replace(hour=0,minute=0,second=0,microsecond=0)
                start = end-timedelta(days=1)
                # Compare instants, not date prefixes: stored dates are UTC;
                # a midnight in Vladivostok is still yesterday afternoon in UTC.
                sql += """ AND julianday(u.created_utc)>=julianday(?) AND julianday(u.created_utc)<julianday(?)
                           AND julianday(a.created_utc)>=julianday(?) AND julianday(a.created_utc)<julianday(?)"""
                args.extend([start.isoformat(),end.isoformat()]*2)
            else:
                sql += " AND julianday(a.created_utc)<=julianday(?)"
                args.append(_now().isoformat())
            row = con.execute(sql + " ORDER BY julianday(a.created_utc) DESC, a.id DESC LIMIT 1",args).fetchone()
            match = _render(row,cid,secret,_fiction_index(con,row[2]) if row else False)
            if match:
                match["localDate"] = _time(row[-1]).astimezone(zone).date().isoformat()
                result["turns"].append(match)
        return result

    def search_history(self,query,secret=None,*,offsetMinutes=0):
        if not isinstance(query,str) or len(query)>400: raise ChatError("Запрос истории слишком длинный.")
        if type(offsetMinutes) is not int or not -840<=offsetMinutes<=840:raise ChatError("Проверьте часовой пояс.")
        if not query.strip() or _private(query,secret): return {"turns":[],"more":False,"status":"not-searched"}
        with self.db._connect() as con:
            con.execute("BEGIN")
            turns,more=_find_pairs(con,query.strip(),"",timezone(timedelta(minutes=offsetMinutes)),secret,True,self.db.path.parent.parent)
        return {"turns":turns,"more":more,"status":"found" if turns else "not-found"}

    def context(self, refs, cid="", confirmed=False, secret=None, *,query=None,model=None,offsetMinutes=0):
        _cid(cid)
        if not isinstance(refs,list) or len(refs)>1:
            raise ChatError("Можно выбрать один фрагмент прошлого диалога.")
        if not refs:
            return ""
        if confirmed is not True:
            raise ChatError("Подтвердите выбранный отрывок перед отправкой в Cloud.ru.",403)
        ref = refs[0]
        if not isinstance(ref,dict):
            raise ChatError("Некорректный отрывок.")
        scid, uid, aid, digest = (ref.get(k) for k in ("conversationId","userId","assistantId","digest"))
        if (not isinstance(scid,str) or not _ID.fullmatch(scid)
                or not all(type(i) is int and 0<i<=2**53-1 for i in (uid,aid))
                or not isinstance(digest,str) or not re.fullmatch("[0-9a-f]{64}",digest)):
            raise ChatError("Некорректная ссылка на отрывок.")
        with self.db._connect() as con:
            con.execute("BEGIN")
            if scid==cid:
                current=_old_in_thread(con,query,cid,model,offsetMinutes,secret)
                if current and (current["userId"]!=uid or current["assistantId"]!=aid):current=None
            elif parse_thread_archive(query):
                current=None  # an explicitly current-thread lookup cannot attach a different chat
            else:
                row = con.execute(_PAIR+" AND a.conversation_id=? AND u.id=? AND a.id=?", (scid,uid,aid)).fetchone()
                current = _render(row,cid,secret,_fiction_index(con,aid) if row else False)
        if not current or not hmac.compare_digest(current["digest"],digest):
            raise ChatError(_REPAIR,409)
        return current["text"]
