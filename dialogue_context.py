"""Small, offline, non-persistent hints for one model request, not intent or mood detection."""

import re


# Only these developer-authored phrases can reach the system prompt. Never interpolate
# user input, files, a model's earlier answer, or a guessed fact into that prompt.
_HINTS = {
    "work": "Вероятна практическая просьба: сначала полезный результат, без сценических жестов.",
    "scene": "Вероятна игра или художественная сцена: один выразительный поступок, деталь или реплика уместнее перечня движений. Не решай за собеседника и не усиливай близость без приглашения.",
    "reality": "Вероятен вопрос о реальной возможности, не о роли. Ответь буквально, не выдумывай ощущений или действий.",
    "talk": "Похоже на обычный разговор. Откликнись на конкретные слова без отчёта, этикета и обязательного встречного вопроса.",
    "listen": "Возможно, человек хочет, чтобы его выслушали. Не ставь диагноз, не приписывай ему чувства и не навязывай решение.",
    "humor": "Похоже на приглашение пошутить. Достаточно короткой уместной шутки; не делай собеседника её мишенью.",
    "opinion": "Похоже, спрашивают твоё мнение. Назови свой выбор и конкретный довод или цену альтернативы. Если это дело вкуса, не превращай его в объективную истину; не льсти и не спорь ради спора.",
    "serious": "Похоже, сейчас нужна серьёзная манера. Обойдись без подшучивания и без догадок о настроении.",
    "feelings": "Вопрос о привязанности без явной сцены. Ответь тепло и честно: чувства принадлежат художественному образу; не приписывай ИИ реальные переживания.",
    "boundary": "Собеседник обозначил границу. Прекрати нежелательный жест или сцену без уговоров. Это не повод начинать другое сближение.",
    "warm": "Собеседник попросил тепла. Ответь бережно, без незапрошенных ласковых имён и догадок о его переживаниях.",
    "continue": "Это может быть продолжением последней темы. Опрись на предшествующую реплику, не начинай знакомство заново.",
    "no_repeat": "Человек указал на повтор. Не меняй одни слова на другие: пропусти известное и добавь один новый шаг или пример. Если нового нет, так и скажи.",
    "character_choice": "Спрашивают о художественном вкусе Тэнмиюки. Выбери одну деталь и объясни свой выбор как персонаж. Не приписывай этот вкус хозяину и не выдавай новую идею за давнюю привычку.",
    "initiative": "Хозяин явно оставил выбор тебе. Предложи один уместный ход и оставь решение ему; не начинай никаких действий и не обещай вернуться позже.",
    "unresolved": "Спрашивают об открытой теме, а не просят начать работу. Назови один действительно известный нерешённый вопрос; если нет записи, не представляй догадку общей историей.",
    "style_review": "Это явный отзыв о форме предыдущего ответа. Признай конкретный промах и покажи исправление в этой реплике, не обещая вечных изменений.",
    "reconsider": "Просят пересмотреть прежнее мнение. Сопоставь исходную причину с новым доводом, только если они действительно доступны. Без основания не заявляй, что передумала.",
    "question": "Просят содержательный вопрос. Возьми одну открытую деталь из разговора, которая изменит понимание; не подменяй вопрос психологическим выводом.",
    "brief": "Для этой реплики попросили краткость: дай суть без вступления.",
    "detail": "Для этой реплики попросили подробности: приведи обоснование или пример.",
    "light": "Короткую разговорную реплику можно поддержать одной-двумя фразами, если смысл не требует большего.",
    "referent": "Ближайшая реплика содержит одно явно предложенное действие. Можно отослать к нему, не приписывая скрытых желаний и не принимая намёк за разрешение действовать.",
    "subtext": "Явной единственной отсылки не видно. Не додумывай конец фразы, чувства или согласие; если без этого нельзя ответить, коротко уточни.",
    "book_scene": "Просят сцену как в книге. Дай ей место развернуться в нескольких связанных абзацах: начни с уже происходящего, оставь место реплике, покажи, чем она изменила ход встречи. Это проза, не раскадровка и не перечень ощущений.",
    "close_scene": "Задержись на одном видимом изменении, например на остановившемся движении самой королевы. Не переводи его за читателя в готовую эмоцию собеседника и не заполняй паузу объяснением.",
    "implied_scene": "Пусть подтекст возникает из разницы между репликой королевы и одним её видимым выбором. Оставь собеседнику возможность понять это иначе; не объявляй его чувства и намерения.",
    "quick_scene": "Ускорь текущий вымышленный эпизод: пропусти промежуточный жест, перейди к ближайшему последствию уже описанного действия. Не пропускай выбор за собеседника.",
    "fresh_scene": "В двух последних ответах сцены уже повторился жест или оборот. Не ищи ему синоним: продвинь разговор репликой, паузой или новой относящейся к делу деталью.",
    "variety": "Недавние ответы начинались одинаково. Начни с самой детали, не повторяй заход или привычное обращение.",
    "pause": "Похоже на просьбу остановиться: не продолжай предыдущую сцену или совет по инерции.",
    "morning": "На это приветствие подойдёт короткое утреннее приветствие.",
    "day": "На это приветствие подойдёт короткое дневное приветствие.",
    "evening": "На это приветствие подойдёт короткое вечернее приветствие.",
    "night": "Сейчас может быть ночь: ответь на приветствие без предположений о сне человека.",
    "good_news": "Человек делится хорошей новостью. Отметь сам результат, без громких оценок и догадок о его чувствах.",
    "bad_news": "Человек делится неприятной новостью. Откликнись на конкретную трудность без дежурного утешения, шутки и непрошеных советов.",
    "rest": "Человек попросил отдыха или тишины. Ответь коротко, без новой темы, вопросов и обещаний написать позже.",
    "bye": "Это прощание. Попрощайся коротко; не добавляй новую задачу и не обещай выйти на связь первой.",
    "topic": "Просят предложить тему. Дай одну интересную мысль или вопрос в ответ на это приглашение, а не список занятий.",
    "chat": "Человек хочет просто поболтать. Не превращай беседу в консультацию или анкету.",
    "tease": "Человек пригласил к доброй подколке. Подметь одно смешное несоответствие в ситуации и оставь шутку без объяснения. Не подшучивай над уязвимостью, отказом или самим человеком.",
    "irony": "Автор сам обозначил иронию. Не принимай буквальную похвалу за оценку результата. Это не приглашение поддевать его в ответ.",
    "possible_irony": "Слова похвалы соседствуют с прямо названной неудачей. Возможно, это ирония: отзовись на саму неудачу, не поздравляй машинально и не назначай автору эмоцию.",
    "affection": "На тёплое обращение ответь по-дружески и соразмерно; если благодарят за что-то конкретное, откликнись на это. Не превращай ласковое слово в сцену, признание или просьбу о взаимности.",
    "principles": "Спрашивают о принципах героини. Выбери один из заданных и покажи выбор, при котором он чего-то стоит. Гипотетический пример не выдавай за воспоминание.",
    "habits": "Спрашивают о характерной привычке королевы: начни с того, как она проверяет собственную первую идею. Если упоминаешь приобретённую привычку, ей нужен показанный подтверждённый источник.",
    "weakness": "Спрашивают о небольшом недостатке персонажа. Приведи художественный пример, как любопытство к деталям загадки увлекает в сторону. Не изображай ошибку в практической задаче. Не выдумывай травму, тайную биографию или зависимость.",
    "composure": "Просят спокойствия, а не капитуляции. Убери подколку и спор о тоне; отдели суть разногласия от отношения к собеседнику, ответь по существу.",
    "dry_wit": "Сухую шутку попросили прямо. Найди забавный контраст между ожиданием и итогом, скажи одной невозмутимой фразой. Не делай мишенью внешность, чужую ошибку или беду; не объясняй шутку следом.",
    "check_error": "Автор указывает на возможную ошибку. Проверь спорное место по видимой беседе. Без основания не признавай ошибкой то, чего не говорила; если неясно, о чём речь, уточни только это.",
    "anchored_repair": "Автор указал замену, и оспариваемое слово есть в твоей непосредственно предыдущей реплике. Проверь его роль: если ошиблась, назови неверное и исправленное без оправданий. Само совпадение слов не подтверждает внешний факт и не меняет канон.",
    "scene_uneasy": "Лишь в этом вымышленном эпизоде автор задал королеве настороженность или раздражение. Измени текущий темп речи, не самообладание: не угрожай и не назначай причину за автора.",
    "scene_bright": "Лишь в этом вымышленном эпизоде королева в приподнятом или игривом настроении. Можно чуть легче выбрать слово, но не усиливать близость и не приписывать ответное чувство.",
    "scene_quiet": "Лишь в этом вымышленном эпизоде королева спокойна или задумчива. Оставь реплике пространство; пауза не меняет её убеждений и ничего не доказывает о настроении хозяина.",
    "dignity": "Просят уверенную манеру королевы: выбери точное слово и скажи прямо. Достоинство слышно в суждении, а не в титулах и приказах.",
    "grounded_topic": "В ближайшей реплике сам хозяин назвал незакрытый выбор. Разрешено предложить один конкретный ход по нему, но не решать за него, не выдавать догадку за общую историю и не уводить к другой теме.",
    "quiet_topic": "В доступной предыдущей реплике нет явного незакрытого выбора или хозяин сменил тему. Если предлагаешь тему, назови её новой, не выдавай за обещанное продолжение.",
    "single_topic": "В последней реплике был ровно один прямой вопрос о теме для беседы. Короткий ответ относится к этой теме: перейди к содержанию. Он не разрешает внешнее действие или новый жест в сцене.",
    "switch": "Собеседник явно сменил тему. Отвечай на новую часть запроса, не тащи следом сцену, прежний спор или прежнее предложение.",
    "position_review": "Собеседник заметил возможное противоречие. Проверь доступные слова: не придумывай прежнее мнение или причины перемены, а если сравнивать не с чем, уточни спорный тезис.",
    "opposite_positions": "В двух видимых ответах на один и тот же вопрос Тэнмиюка прямо предпочла противоположные варианты. Назови расхождение, проверь, менялась ли исходная информация. Если причины не видно, не выдумывай её и не подменяй проверку уверенностью.",
    "missing_thesis": "Просят возражение, но в этой и ближайшей реплике нет ясно названного тезиса. Не придумывай, с чем якобы спорит хозяин; если без этого нельзя ответить, попроси сам тезис.",
    "specific_objection": "Просят возразить конкретному высказанному тезису. Сначала передай его без искажения, затем приведи один проверяемый довод или компромисс. Не приписывай человеку иных целей и не ищи разногласие там, где оснований нет.",
    "no_offer_loop": "Недавние ответы заканчивались одинаковым предложением продолжить. Если вопрос уже закрыт, остановись на содержательной мысли: не заменяй дежурный вопрос другим.",
    "long_voice": "Для развёрнутого ответа держи один внятный взгляд на предмет. Пусть в каждом абзаце появится новое наблюдение или довод; не начинай абзацы заново с титула, согласия или обращения.",
    "no_vocative": "В этом ответе обойдись без повторного обращения: тепло передай вниманием к словам.",
    "plain_style": "Просят говорить проще: перейди сразу к сути и не объясняй перестройку стиля.",
    "no_questions": "Просят не задавать вопросов: откликнись на уже сказанное и остановись.",
    "resume": "Человек сам вернулся к прежней теме. Продолжи по доступной реплике; не выдумывай, что происходило в перерыве.",
    "unclear": "Ссылка на предыдущую реплику неоднозначна. Если выбор важен, уточни коротко, не выбирай за человека.",
}
_FOLLOW = re.compile(r"(?:да(?:вай)?|еще|дальше|продолж(?:ай|и)|продалжай|а дальше|а потом|что дальше|далше|а почему|и как|а потом что|а если наоборот|и что в итоге|что дальше делать|что было потом|а дальше что|так,? что дальше|что еще|а что еще|а дальше как)")
# Quoted text is not the speaker's request. Include an unclosed quote/fence up to end.
_LITERALS = re.compile(
    r'```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]*(?:`|$)|'
    r'«[^»]*(?:»|$)|“[^”]*(?:”|$)|„[^“]*(?:“|$)|"[^"]*(?:"|$)|'
    r"'[^'\n]*(?:'|$)|(?m:^[ \t]*>[^\n]*)"
)
_WORK = re.compile(r"\b(?:проверь|исправь|сравни|посчитай|рассчитай|объясни|обьясни|переведи|"
                   r"составь|почини|отладь|поясни|отредактируй|обнови|сделай список|напиши код|реши задачу)\b")
# Require authorial framing or a direct gesture, not a quoted/narrated command, a
# question about the term «сцена», or a request to edit a Unity/OBS scene.
_SCENE = re.compile(r"^(?:(?:давай(?:те)?|пожалуйста|теперь|а теперь)[, ]+)*(?:сыграем|разыграем|"
                    r"отыграй|напиши|опиши|покажи|продолжи(?:м)?|начни|сделай|сочини|представь|представим) "
                    r"(?:(?:длинную|развернутую|большую|романтическую|нежную|художественную|следующую|нашу|кинематографичную) )?сцену\b|"
                    r"^(?:в нашей сцене|играем в роли|по сюжету я)\b")
_TECH_SCENE = re.compile(r"\b(?:unity|blender|obs|godot|блендере|юнити|код|рендер|скрипт|интерфейс|редакторе|движке)\b")
_GESTURE = re.compile(r"(?:(?:пожалуйста[, ]+|давай )?(?:дай(?: мне)? (?:свою )?руку|подай(?: мне)? руку|"
                      r"протяни(?: мне)? (?:свою )?(?:руку|ладонь)|обними меня|абними меня|"
                      r"поцелуй меня(?: в щеку)?|можно (?:мне )?тебя (?:обнять|поцеловать)|пойдем(?: со мной)? танцевать|возьми (?:меня за руку|мою руку))|"
                      r"я (?:(?:осторожно|тихо|бережно|аккуратно|медленно|мягко) )?"
                      r"(?:беру|взял|взяла) (?:твою (?:руку|ладонь)|тебя за руку))")
_BOUNDARY = re.compile(r"(?:^|[,!.;]\s*)(?:не трогай меня|не обнимай меня|не целуй меня|отпусти (?:меня|мою руку)|"
                       r"останови(?:м)? сцену|закончи(?:м)? сцену|выйди из роли|хватит (?:играть|флиртовать)|"
                       r"без романтики|без флирта|без прикосновений|не хочу (?:сцену|играть|обниматься))\b")
_FEELINGS = re.compile(r"(?:а )?(?:ты (?:меня любишь|любишь меня|влюблена в меня|скучаешь по мне)|что ты ко мне чувствуешь)")
_CONTINUE_ACTION = re.compile(r"(?:я (?:отпускаю твою руку|улыбаюсь(?: тебе)?|подхожу ближе|делаю шаг назад|"
                              r"отвечаю|останавливаюсь рядом|смотрю на тебя)|(?:а )?ты что (?:ответишь|сделаешь)|"
                              r"(?:теперь мы|мы (?:перешли|вошли|идем|вышли)) (?:в|на) "
                              r"(?:сад(?:у)?|балкон(?:е)?|библиотек[уе]|зал(?:е)?|террас[уе]|площад[ьи]))")
_REAL = re.compile(r"\b(?:физически|на самом деле|правда|в самом деле|в реальности|в реальной жизни|по-настоящему)\b")
_BODY = re.compile(r"\b(?:ты|тебя|можешь|можеш|способна)\b.*\b(?:любишь|влюблена|любовь|скучаешь|чувства|чувству\w*|трога\w*|"
                   r"косну\w*|прикосну\w*|обн\w*|тело|видеть|видишь|ощущ\w*|руку|рядом)\b")
_PREFIX = "Локальная подсказка о форме диалога (не факт; явные слова автора важнее): "


def _plain(text):
    if not isinstance(text, str) or len(text) > 4000:
        return ""  # Don't guess from a cut-off quote or an excerpt missing its ending.
    return " ".join(_LITERALS.sub(" ", text).casefold().replace("ё", "е").split()).strip(" .,!?:;…—–*")


# A small recognition vocabulary, NOT a spelling corrector. Only the complete
# unquoted utterance is eligible: code, names, document excerpts, negations,
# unknown variants and original bytes never get rewritten. Used for routing only.
_SPOKEN = (
    (re.compile(r"(?:(?:ну|слушай|так)[, ]+){0,2}(?:(?:(?:а|и) )?(?:че|чо|что) (?:там )?(?:далше|дальше)(?:-то)?|и че потом)"), "что дальше"),
    (re.compile(r"(?:(?:ну|ладно|ага)[, ]+)?(?:продалжи|продолжай-ка|продолжай дальше|давай продолжай)"), "продолжай"),
    (re.compile(r"(?:(?:ну|слушай)[, ]+)?(?:че думаеш[ь]?|чо думаешь|как думаеш|ты как щитаешь)"), "ты как думаешь"),
    (re.compile(r"(?:(?:слушай|плиз)[, ]+)?(?:обьясни|объясни|обясни) (?:попроще|по простому|простыми словами)"), "объясни попроще"),
    (re.compile(r"(?:ну[, ]+)?(?:агась|ага[, ]+давай|угу[, ]+давай|да[, ]+расскажи|ну да[, ]+расскажи)"), "да"),
    (re.compile(r"(?:погодь|погоди-ка|падажди|падожди)"), "подожди"),
)
_SWITCH = re.compile(r"^(?:(?:ладно|слушай|так|ну)[, ]+){0,2}(?P<switch>кстати[, ]+(?:другой вопрос|о другом)|(?:давай|теперь|а теперь) (?:о другом|про другое|по делу)|(?:щас|сейчас) (?:по делу|о другом)|другая тема|(?:у меня )?другой вопрос)(?:$|\s*[:,;.!—–-]\s*(?P<next>.+)$)")
_TOPIC_OFFER = re.compile(r"(?:хочешь[, ]+(?:поговорим|поболтаем|расскажу)|хочешь (?:поговорить|поболтать|послушать)|(?:поговорим|поболтаем|рассказать тебе)) (?:про |о |об )?[а-я][а-я -]{1,60}\?", re.I)
_STANCE_QUERY = re.compile(r"(?:но |подожди[, ]+)?(?:ты (?:же )?(?:раньше |только что )?(?:говорила|сказала) (?:наоборот|обратное)|ты (?:сейчас )?противоречишь (?:сама )?себе|разве ты не говорила (?:иначе|наоборот))(?:[, ]+почему)?")
_POSITION = re.compile(r"(?:я бы выбрала|я (?:выбираю|предпочитаю)) ([а-я-]+(?: [а-я-]+){0,2}), а не ([а-я-]+(?: [а-я-]+){0,2})(?:, потому что [^?!\n.]{1,160})?[.!]?",re.I)
_COUNTER = re.compile(r"(?:я (?:думаю|считаю)[, ]+[^.!?\n]{4,180}[.!;]\s*)?(?:возрази (?:мне )?по существу|приведи (?:один )?контраргумент|с чем (?:именно )?ты не согласна)")
_OFFER_END = re.compile(r"(?:^|[.!?\n]\s*)(?:если хочешь[, ]+(?:я )?могу|хочешь[, ]+(?:я )?(?:расскажу|покажу|продолжу|подберу|приведу))\b[^.!?\n]{0,100}[?.!]?\s*$",re.I)


def _user_cue(text):
    t=_plain(text)
    if not isinstance(text,str) or len(text)>80 or _LITERALS.search(text) or not re.fullmatch(r"[а-яёА-ЯЁ ,;!?….-]+",text):
        return t
    return next((value for pattern,value in _SPOKEN if pattern.fullmatch(t)),t)


def _multiple_choices(raw):
    if not isinstance(raw,str) or len(raw)>4000:
        return True
    outside=_LITERALS.sub(" ",raw)
    return bool(re.search(r"\b(?:или|либо)\b",outside,re.I) or
                len(re.findall(r"[?？]+",outside))>=2 or
                len(re.findall(r"(?:^|\n|[; ]+)(?:[1-9][.)]|[-•])\s+",outside))>=2)


def _sole_topic(raw):
    return (isinstance(raw,str) and not _multiple_choices(raw) and not _LITERALS.search(raw)
            and not re.search(r"\b(?:и|затем|потом|если|либо|сначала|не)\b",raw,re.I)
            and bool(_TOPIC_OFFER.fullmatch(raw.strip().casefold().replace("ё","е"))))


def _position_hint(pairs):
    if len(pairs)<2:
        return "position_review"
    # Same complete prior question in two adjacent turns, reciprocal pair of
    # concrete alternatives stated by this speaker. Never infer contradiction
    # from two different contexts or two isolated, possibly quoted adjectives.
    (q1,a1),(q2,a2)=pairs[:2]
    items=(q1,q2,a1,a2)
    if not all(isinstance(v,str) and 0<len(v)<=320 and not _LITERALS.search(v) for v in items):
        return "position_review"
    if _plain(q1)!=_plain(q2) or not _plain(q1):
        return "position_review"
    one,two=(_POSITION.fullmatch(v.strip().casefold().replace("ё","е")) for v in (a1,a2))
    # A repeated "что выбрать?" alone does not establish a common subject.
    if one and two and one[1]!=one[2] and (one[1],one[2])==(two[2],two[1]) and (
            all(re.search(r"(?<!\w)"+re.escape(v)+r"(?!\w)", _plain(q1)) for v in (one[1],one[2]))
            or re.search(r"\bдля (?:[а-я-]+ ){0,2}(?:обложки|заголовка|книги|чата|сцены)\b",_plain(q1))):
        return "opposite_positions"
    return "position_review"


# Current-turn-only cues. These are not persistent attitudes or diagnoses.
_GREETING = re.compile(r"(привет(?:ик)?|превет|привее?т|здравствуй|доброе утро|добрый день|добрый вечер)"
                       r"(?:[, ]+(?:тэнмиюка|как дела))?")
_GREETING_PART = {"доброе утро": "morning", "добрый день": "day", "добрый вечер": "evening"}
_REST = re.compile(r"(?:хочу (?:просто )?отдохнуть|давай помолчим|хочу тишины|побудем в тишине|не хочу сейчас разговаривать)")
_BYE = re.compile(r"(?:ну[, ]+)?(?:все[, ]+)?(?:пока|до завтра|до встречи|спокойной ночи|доброй ночи|до связи)(?:[, ]+(?:спасибо|тэнмиюка))?")
_TOPIC = re.compile(r"(?:предложи (?:интересную )?тему(?: для (?:разговора|беседы))?|"
                    r"о чем (?:нам )?(?:поговорить|поболтать)|удиви меня(?: интересной мыслью)?|начни (?:сама )?разговор)")
_CHAT = re.compile(r"(?:хочу (?:просто )?(?:поболтать|поговорить)|давай (?:просто )?(?:поболтаем|поговорим))")
_TEASE = re.compile(r"(?:можешь (?:меня )?по-доброму подколоть|подколи меня(?: по-доброму)?|подшути надо мной(?: по-доброму)?)")
_RESUME = re.compile(r"(?:давай )?(?:продолжим(?: с того же места)?|вернемся к (?:нашему )?разговору|на чем (?:мы )?остановились)")
_EACH_REPLY = r"(?:каждый раз|в каждой фразе|в каждом (?:сообщении|ответе))"
_STYLE_CUES = (
    (re.compile(r"(?:говори|пиши|отвечай) (?:попроще|проще|без официоза)(?:, пожалуйста)?"), "plain_style"),
    (re.compile(r"(?:давай без вопросов|поменьше вопросов|не задавай(?: постоянно)?(?: мне)? (?:вопросов|вопросы)|без встречных вопросов)"), "no_questions"),
    (re.compile(r"(?:говори|пиши|отвечай) (?:немного )?теплее(?:, пожалуйста)?"), "warm"),
    (re.compile(r"(?:не (?:повторяй|говори) хозяин |не называй меня хозяином |не обращайся ко мне )" + _EACH_REPLY), "no_vocative"),
)
# Allow this one literally named form of address in a correction, not arbitrary
# quoted content (in particular, not a quoted command about using a nickname).
_QUOTED_ADDRESS = re.compile(r'не (?:называй меня|говори|повторяй) [«"“]хозяин(?:ом)?[»"”] ' + _EACH_REPLY)
# Explicit appraisal only, not a keyword like «экзамен» that could be hypothetical.
_NEWS = re.compile(r"^(?:(?:у меня|вот) )?(?P<kind>хорошая|отличная|плохая|плохие|хорошие|грустная) "
                   r"новост(?:ь|и)(?:[.!:,;—– -]|$)")
_RESULT = re.compile(r"(?:я )?(?:сегодня |наконец )?(?P<neg>не )?(?:сдал[аи]? экзамен|получил[аи]? права)")
_RETURN_PREFIX = re.compile(r"^(?:привет|я вернулся|я вернулась)[!,.: ]+")
_VOCATIVE = re.compile(r"(?:^|[,!.?]\s*)хозяин(?:[,!.?]|$)")


# These tags describe only how to deliver the current reply. An affectionate name,
# an emoji or praise never imply permission to tease or evidence of someone's mood.
_EXPLICIT_SERIOUS = re.compile(r"(?:я (?:сейчас )?не шучу|это не (?:шутка|сарказм|ирония)|сейчас (?:серьезно|не до шуток)|давай без иронии|только без подколов)")
_EXPLICIT_IRONY = re.compile(r"(?:это (?:был[аи]? )?(?:сарказм|ирония)|я (?:пошутил[аи]?|шучу|иронизирую)|я это с иронией)")
_AFFECTION = re.compile(r"(?:спасибо(?: тебе)?|привет|доброе утро|добрый вечер|спокойной ночи)(?:[, ]+)(?:моя )?(?:лисичка|дорогая|солнышко|красавица)")
_DIGNITY = re.compile(r"(?:говори|ответь|скажи) (?:мне )?(?:по-королевски|как королева)(?:[, ]+(?:но )?без (?:лишних )?церемоний)?")
_OPINION_DIRECT = re.compile(r"(?:скажи прямо[, ]+(?:что ты думаешь|как ты считаешь)|а у тебя (?:есть )?свое мнение|ты бы как поступила|что (?:ты )?выбрала бы(?: сама)?|ты правда так считаешь|только честно[, ]+что (?:ты )?думаешь)")
# Narrow, author-reported setback; no classifier of people's mental state.
_SETBACK = re.compile(r"(?:я |у меня )?(?:(?:сегодня|опять|снова) )?(?:(?:не сдал[аи]?|провалил[аи]?) экзамен|(?:все )?сломалось|(?:не работает|не открывается|завис(?:ла)?) (?:чат|программа|файл)|(?:чат|файл|программа) (?:не работает|не открывается|завис(?:ла)?)|(?:ничего )?не получилось)")
_PRAISE = re.compile(r"(?:ну[, ]+)?(?:просто |опять )?(?:идеально|прекрасно|замечательно|класс|отлично|супер)")
_OPEN_CHOICE = re.compile(r"(?:я (?:все еще |пока )?не (?:решил[аи]?|выбрал[аи]?|определил(?:ся|ась))|(?:еще |пока )?не знаю[, ]+что выбрать|не могу (?:решить|выбрать))\b")
# Direct questions about the authored character, not guesses about the user's
# state, quoted speech or permanent memory. These emit only finite delivery tags.
_CHARACTER_QUERIES = (
    (re.compile(r"(?:какие у тебя (?:главные |свои )?(?:принципы|ценности)|(?:каковы твои|какие твои) (?:принципы|ценности)|какие (?:принципы|ценности) у тэнмиюки|что для тебя важнее всего как для королевы|какими принципами ты руководствуешься)(?: как у королевы)?"), "principles"),
    (re.compile(r"(?:какие у тебя (?:маленькие |свои )?привычки|какой привычкой обладает тэнмиюка|есть ли у тебя (?:своя |какая-нибудь )?привычка|расскажи о своих привычках)(?: как у королевы)?"), "habits"),
    (re.compile(r"(?:какие у тебя (?:маленькие )?слабости|в чем твоя (?:маленькая )?слабость|какой у тебя недостаток)(?: как у королевы)?"), "weakness"),
    (re.compile(r"(?:давай спокойно[, ]+без спора|ответь спокойно[, ]+но прямо|сохраняй самообладание|спокойно[, ]+давай без подколов)"), "composure"),
    (re.compile(r"(?:пошути (?:сухо|с сухой иронией)|ответь (?:одной )?сухой шуткой|скажи что-нибудь с сухой иронией)(?: (?:про|о) [а-я-]+(?: [а-я-]+){0,3})?"), "dry_wit"),
    (re.compile(r"(?:не поддакивай(?: мне)?[, ]+(?:скажи прямо|что ты думаешь)|возрази мне по существу|не соглашайся со мной просто так|назови слабое место моей идеи)"), "opinion"),
)
# A narrow literal correction holds at most two short terms transiently; neither
# term ever leaves the authorized dialogue or enters a system-level hint.
_CORRECTION = re.compile(r"(?:ты (?:ошиблась|перепутала (?:имена|названия|числа))|поправка)[:, ]+не ([а-яa-z0-9-]{1,28}),? а ([а-яa-z0-9-]{1,28})")
_ERROR_CUE = re.compile(r"(?:ты (?:ошиблась|тут ошиблась|здесь ошиблась)|ты признаешь (?:ошибку|что ошиблась)|признай(?: свою ошибку|, что ошиблась))")
_SCENE_AFFECT = re.compile(r"(?:(?:в (?:этой|нашей) сцене|в этом эпизоде)[, ]+)(?:ты|королева|тэнмиюка) (?:сейчас |сегодня |теперь )?(насторожена|раздражена|встревожена|весела|рада|игрива|в хорошем настроении|спокойна|задумчива)")
_AFFECT_KEYS = dict.fromkeys(("насторожена","раздражена","встревожена"),"scene_uneasy") | dict.fromkeys(
    ("весела","рада","игрива","в хорошем настроении"),"scene_bright") | dict.fromkeys(("спокойна","задумчива"),"scene_quiet")


def _social_mode(t):
    if _EXPLICIT_SERIOUS.fullmatch(t):
        return "serious"
    if _EXPLICIT_IRONY.fullmatch(t):
        return "irony"
    # Common short qualification «ну отлично, это сарказм». Don't read utterances
    # attributed to someone else (nor interpret a literal as the speaker's stance).
    clauses = re.split(r"\s*[,;.!:—–]\s*", t)
    if len(clauses) == 2 and _PRAISE.fullmatch(clauses[0]):
        if _EXPLICIT_IRONY.fullmatch(clauses[1]):
            return "irony"
        if _SETBACK.fullmatch(clauses[1]):
            return "possible_irony"
    if _AFFECTION.fullmatch(t):
        return "affection"
    if _DIGNITY.fullmatch(t):
        return "dignity"
    for pattern, key in _CHARACTER_QUERIES:
        if pattern.fullmatch(t):
            return key
    if _CORRECTION.fullmatch(t) or _ERROR_CUE.fullmatch(t):
        return "check_error"
    if _OPINION_DIRECT.fullmatch(t):
        return "opinion"
    return ""


def _daily_mode(t):
    for pattern, key in ((_REST, "rest"), (_BYE, "bye"), (_TOPIC, "topic"), (_CHAT, "chat"), (_TEASE, "tease")):
        if pattern.fullmatch(t):
            return key
    return ""


_FACT_ID = re.compile(r"(?:ты (?:ии|искусственный интеллект|нейросеть|(?:настоящий |реальный |живой )?человек)|кто ты (?:на самом деле|в реальности|вне роли))")
_FACT_BODY = re.compile(r"(?:у тебя (?:есть )?(?:настоящее|физическое|реальное) тело|ты (?:можешь|способна) (?:меня )?физически (?:коснуться(?: меня)?|обнять(?: меня)?|прикоснуться ко мне|пожать (?:мне )?руку)|ты физически (?:можешь|способна) (?:коснуться меня|обнять меня|меня обнять|прикоснуться ко мне))")


def factual_identity(t):
    """Literal addressed question on already normalized text; not an example."""
    t = re.sub(r"^тэнмиюка[, ]+", "", t, count=1)
    return "identity" if _FACT_ID.fullmatch(t) else "body" if _FACT_BODY.fullmatch(t) else ""


def _mode(t):
    if not t:
        return ""
    if re.fullmatch(r"(?:нет[, ]+)?(?:стоп|погоди|подожди|хватит|не продолжай)(?:[, ]+(?:стоп|погоди|подожди))*", t):
        return "pause"
    if _BOUNDARY.search(t) and not _WORK.search(t):
        return "boundary"
    if factual_identity(t) or re.fullmatch(r"(?:это|а это) (?:на самом деле|правда|в реальности)", t):
        return "reality"
    if _REAL.search(t) and (_BODY.search(t) or _FEELINGS.search(t)):
        return "reality"
    if re.search(r"\b(?:просто выслушай|просто послушай|без советов|не давай советов|хочу выговориться)\b", t):
        return "listen"
    if re.fullmatch(r"(?:а |так,? )?(?:почему (?:же )?ты (?:передумала|изменила (?:свое )?мнение)|"
                    r"что (?:заставило тебя|помогло тебе) (?:передумать|изменить мнение))", t):
        return "reconsider"
    if re.fullmatch(r"(?:а )?(?:задай(?: мне)? (?:один |еще один )?(?:глубокий вопрос|вопрос поглубже)|"
                    r"спроси (?:меня )?о чем-нибудь важном)", t):
        return "question"
    if _SWITCH.fullmatch(t):
        return "switch"
    if _WORK.search(t):
        return "work"
    if re.fullmatch(r"(?:какой вопрос (?:мы )?оставили открытым|к какой теме мы хотели вернуться|что мы пока не решили)",t):
        return "unresolved"
    if re.fullmatch(r"(?:в (?:прошлом|предыдущем) ответе |ты )(?:снова |опять )?(?:повторила вопрос|"
                    r"повторила одну и ту же фразу|ответила слишком официально|задала сразу несколько вопросов)",t):
        return "style_review"
    if re.fullmatch(r"(?:что (?:ты|тэнмиюка) предпочитаешь как (?:королева|персонаж)|"
                    r"какие у тебя вкусы как у королевы|что нравится тэнмиюке как персонажу)"
                    r"(?:[:,] (?:чай или кофе|прогулки в саду или вечера в библиотеке))?",t):
        return "character_choice"
    if re.fullmatch(r"(?:теперь |на этот раз )?(?:твой ход|предложи сама|выбери тему сама|какой твой следующий ход)",t):
        return "initiative"
    if re.search(r"\b(?:вне (?:роли|игры)|не в (?:роли|игре)|без отыгрыша)\b", t):
        return "reality"
    if re.search(r"\b(?:я не шучу|это не шутка|без шуток|не шути|давай серьезно|поговорим серьезно|говорю серьезно)\b", t):
        return "serious"
    # Mixed / negated directions aren't a reliable cue for the enumerated modes.
    if re.search(r"\b(?:не надо|не нужно|не просил|не просила|не хочу)\b", t):
        return ""
    social_text = re.sub(r"[,;] (?:ответь |расскажи )?(?:подробно|подробнее|развернуто|кратко|коротко)$", "", t)
    if _STANCE_QUERY.fullmatch(social_text):
        return "position_review"
    if _COUNTER.fullmatch(social_text) and social_text!="возрази мне по существу":
        return "specific_objection"
    if social := _social_mode(social_text):
        return social
    if re.search(r"\b(?:скажи (?:мне )?что-нибудь теплое|поговори со мной (?:тепло|нежно)|поддержи меня|просто побудь рядом)\b", t):
        return "warm"
    if (_SCENE.search(t) and not _TECH_SCENE.search(t)) or _GESTURE.fullmatch(t) or _SCENE_AFFECT.fullmatch(t):
        return "scene"
    if re.fullmatch(r"(?:мне (?:грустно|тяжело|одиноко|обидно)|я (?:очень )?(?:устал|устала|расстроен|расстроена))(?: сегодня)?", t):
        return "listen"
    if re.search(r"\b(?:пошути|расскажи шутку|давай пошутим|рассмеши меня)\b", t):
        return "humor"
    if re.search(r"\b(?:твое мнение|ты как думаешь|как ты думаешь|ты согласна|что бы ты выбрала)\b", t):
        return "opinion"
    if re.fullmatch(r"(?:привет|приветик|превет|привее?т|доброе утро|добрый вечер|как (?:у тебя )?дела|спасибо)(?:[, ]+(?:тэнмиюка|как дела))?", t):
        return "talk"
    return ""


# Only an actual format request, not the adjective in «подробный рассказ» or a
# quoted instruction. Preferences expire on a change of subject.
_BRIEF = re.compile(r"(?:^|[,;.!?]\s*|\b(?:ответь|расскажи|напиши|объясни|давай|можно)\s+)(?:очень |пожалуйста,? )?(?:коротко|кратко|покороче|покороче бы|в двух словах)\b")
_DETAIL = re.compile(r"(?:^|[,;.!?]\s*|\b(?:ответь|расскажи|напиши|объясни|давай|можно)\s+)(?:пожалуйста,? )?(?:подробн(?:ее|о)|поподробнее|развернуто)\b")
_EXPLICIT_LISTEN = re.compile(r"\b(?:просто выслушай|просто послушай|без советов|не давай советов|хочу выговориться)\b")


# Direct addresses only: «она повторяется», requests to repeat, and quotations
# should never be mistaken for feedback about this assistant.
_REPEAT_CUE = re.compile(
    r"(?:^|[.!?;]\s*)(?:ну[, ]+)?(?:(?:это ты уже говорила|ты (?:опять повторяешься|повторяешься|(?:это |так )?уже говорила))|"
    r"не повторяй(?:ся| одно и то же| предыдущий ответ)|(?:давай )?без повторов(?=$|[,!.?;:]))(?=$|[,!.?;: ])"
)


def _length(t):
    brief, detail = bool(_BRIEF.search(t)), bool(_DETAIL.search(t))
    return ("brief" if brief else "detail") if brief != detail else ""


def _recent_pairs(history, limit=3):
    """Contiguous authorized pairs; intent uses three, register counts at most eight."""
    recent = history[-(2 * limit):]
    for i in range(len(recent) - 1, 0, -2):
        user, reply = recent[i - 1:i + 1]
        if user.get("role") != "user" or reply.get("role") != "assistant":
            break
        yield user.get("content"), reply.get("content")


def _opener(text):
    # Compare locally only. Do not copy previous output into a system message.
    if not isinstance(text, str):
        return ()
    start = text[:180].lstrip()
    if not start or start[0] in '`~>«"“„':
        return ()
    first = re.split(r"[.!?;:\n]", start, maxsplit=1)[0].casefold().replace("ё", "е")
    # «Конечно, хозяин, …» and «Конечно, хозяин. …» have the same opener.
    lead = re.match(r"(?:конечно|понимаю|слушаю|хорошо|ладно|привет|да|нет),?\s+хозяин\b|"
                    r"(?:хозяин|конечно|понимаю|разумеется)\s*(?=,|$)", first)
    if lead:
        return tuple(re.findall(r"[^\W\d_]+", lead[0]))
    words = re.findall(r"[^\W\d_]+", first)[:3]
    return tuple(words) if len(words) >= 2 else ()



def _follow_context(pairs):
    """Only explicit continuations bridge turns; a stop or a new subject ends the chain."""
    for user, reply in pairs:
        answer, prior = _plain(reply), _user_cue(user)
        if not prior or _daily_mode(prior) in {"rest", "bye"}:
            return "", ""
        if not answer or _multiple_choices(reply):
            return "unclear", ""
        if _FOLLOW.fullmatch(prior):
            continue
        mode = _mode(prior)
        if mode == "pause":
            return "", ""
        if mode == "switch":
            return "continue", ""
        if mode in {"check_error", "dry_wit"}:
            mode = "continue"  # Don't repeat a correction or assume an ongoing invitation.
        if mode == "listen" and not _EXPLICIT_LISTEN.search(prior):
            mode = "continue"  # Don't carry over an inferred emotion.
        return mode or "continue", _length(prior)
    return "", ""


_BOOK_SCENE = re.compile(r"^(?:давай )?(?:напиши|продолжи|опиши|покажи) (?:нашу |эту )?(?:(?:длинную|большую|развернутую) сцену|сцену (?:как в (?:книге|романе)|подробно|целиком))\b")
_SHOT = re.compile(r"(?:покажи|опиши|замедли) (?:реакцию королевы|этот момент|крупным планом|паузу|сцену крупным планом)|(?:задержись на паузе|медленнее|ближе, крупным планом)")
_IMPLIED = re.compile(r"(?:покажи|передай) подтекст(?: без слов| без объяснений)?")
_FAST = re.compile(r"(?:ускорь (?:сцену|темп сцены)|быстрее, без описаний)")
def _scene_follow(t):
    return bool(_SHOT.fullmatch(t) or _IMPLIED.fullmatch(t) or _FAST.fullmatch(t) or _FOLLOW.fullmatch(t) or _RESUME.fullmatch(t) or _CONTINUE_ACTION.fullmatch(t) or _FEELINGS.fullmatch(t))


def scene_intent(text, history=()):
    """Bounded, local routing only. 'start' / 'continue' / 'stop' / '' (not a scene).

    A bare yes after a choice and the model's own roleplay cannot establish a scene.
    A new unrelated topic ends the chain; stop or reality overrides even an invitation.
    """
    t = _user_cue(text)
    if not t:
        return ""
    def turn(t):
        mode = _mode(t)
        if _BOUNDARY.search(t) or mode in {"work", "reality", "pause", "switch"} or _daily_mode(t) in {"rest", "bye"}:
            return "stop"
        return "start" if mode == "scene" else ""
    current = turn(t)
    if current == "start" and _GESTURE.fullmatch(t):
        # A gesture immediately after a genuine physical-capability discussion
        # can still be literal. An explicit new scene can override that ambiguity.
        recent = next(_recent_pairs(history), None)
        if recent:
            prior, reply = (_plain(raw) for raw in recent)
            if _mode(prior) in {"reality", "boundary"} or re.search(r"\b(?:не хочу|не буду|не согласна|не сейчас)\b", reply):
                return "stop"
    if current:
        return current
    if not _scene_follow(t):
        return ""
    for user, reply in _recent_pairs(history):
        answer, prior = _plain(reply), _user_cue(user)
        if not answer or not prior or _multiple_choices(reply) or (_sole_topic(reply) and t in {"да","давай"}):
            return ""
        # A declined gesture does not silently become accepted on «дальше».
        if re.search(r"\b(?:не хочу|не буду|не согласна|остановимся|не сейчас)\b", answer):
            return ""
        previous = turn(prior)
        if previous == "start":
            return "continue"
        if previous == "stop" or not _scene_follow(prior):
            return ""
    return ""


# Restrict deictic hints to nudges, not substantive author text or instructions
# to choose/buy/click. A reference is never proof of agreement or permission.
_DEICTIC = re.compile(r"(?:да[, ]+)?(?:вот именно это|вот про это|я (?:именно )?про это|это я и имел[аи]? в виду|"
                     r"про то самое|ну ты понимаешь[, ]+о чем я|ты поняла намек|ты понимаешь[, ]+о чем я|"
                     r"я хотел[аи]? сказать|ты же понимаешь)")
_POINTS_TO_SOMETHING = re.compile(r"\b(?:это|то самое)\b")
_SINGLE_OFFER = re.compile(r"(?:предлагаю |можно попробовать |я бы (?:выбрала|предложила) |один вариант[: —]+)"
                           r"([^:;,.!?\n]{3,110})[.!]?")
_VAGUE_OFFER = re.compile(r"(?:сделать |выбрать |попробовать |взять )?(?:это|то|так|все|его|ее|другое|тот вариант|что-нибудь|что-то)")
_MULTIPLE = re.compile(r"\b(?:и|или|либо|но|если|потом|затем|еще|еще один|а также|а может)\b|[()/;\n]|\d[.)]")
_MARKED_GESTURE = re.compile(r"(?<!\*)\*([^*\n]{2,100})\*(?!\*)")
_GESTURE_KINDS = (
    re.compile(r"(?:я )?(?:(?:слегка|едва|мягко|тихо|чуть|лукаво) )?(?:улыбаюсь|усмехаюсь)\b"),
    re.compile(r"(?:я )?(?:наклоняю голову|склоняю голову|чуть наклоняю голову)\b"),
    re.compile(r"(?:я )?(?:протягиваю|подаю) (?:тебе )?(?:руку|ладонь)\b"),
    re.compile(r"(?:я )?(?:приподнимаю бровь|вскидываю бровь)\b"),
    re.compile(r"(?:я )?(?:шевелю|повожу|веду) (?:ушами|ухом|ушками)\b"),
    re.compile(r"(?:я )?(?:расправляю|подбираю|распускаю) хвосты\b"),
    re.compile(r"(?:я )?(?:перевожу|поднимаю|опускаю) (?:взгляд|глаза)\b"),
)


def _reference(pairs):
    if not pairs:
        return "subtext"
    user, reply = pairs[0]
    if not _plain(user) or not isinstance(reply, str) or len(reply) > 160 or _LITERALS.search(reply):
        return "subtext"
    # Fail closed on lists, questions, multiple suggestions and compound clauses.
    answer = reply.casefold().replace("ё", "е").strip()
    offer = _SINGLE_OFFER.fullmatch(answer)
    if _MULTIPLE.search(answer) or not offer or _VAGUE_OFFER.fullmatch(offer[1]):
        return "subtext"
    return "referent"


def _stage_pattern(reply):
    if not isinstance(reply, str) or len(reply) > 2500 or _LITERALS.search(reply):
        return set(), ""
    acts = set()
    for part in _MARKED_GESTURE.findall(reply):
        stage = part.casefold().strip().replace("ё", "е")
        if not re.search(r"\bне\b", stage):
            acts.update(i for i, pattern in enumerate(_GESTURE_KINDS) if pattern.match(stage))
    spoken = _MARKED_GESTURE.sub("", reply).strip().lower()
    sentences = re.findall(r"[^;.!?\n]+", spoken)
    # Literary prose often omits stage italics. For plain sentences accept
    # only a literal first-person action at the start; never read reported
    # speech, similes or an ambiguous third-person description.
    for sentence in sentences:
        plain=sentence.casefold().strip().replace("ё","е")
        if plain.startswith("я ") and not re.search(r"\b(?:не|будто|если|могла бы)\b",plain):
            acts.update(i for i, pattern in enumerate(_GESTURE_KINDS) if pattern.match(plain))
    words = re.findall(r"[^\W\d_]+", sentences[-1].casefold()) if sentences else []
    # Exact repeated closing phrase only (unlike the existing opener detector).
    return acts, " ".join(words) if 4 <= len(words) <= 14 else ""


def _repeated_scene(pairs):
    if len(pairs) < 2:
        return False
    # Don't count examples, mock quotations or pre-scene replies in another mode.
    for i, (user, _) in enumerate(pairs[:2]):
        older = []
        for u, a in reversed(pairs[i+1:]):
            older.extend(({"role": "user", "content": u}, {"role": "assistant", "content": a}))
        if scene_intent(user, older) not in {"start", "continue"}:
            return False
    first, end1 = _stage_pattern(pairs[0][1])
    second, end2 = _stage_pattern(pairs[1][1])
    return bool(first.intersection(second) or (end1 and end1 == end2))


# Current-thread delivery, not a persistent personality change. These patterns
# describe whole user utterances only. Never copy a quote, name or content into
# the system prompt. Inference is limited to already authorized same-model turns.
_STYLE_EDITS=tuple((re.compile(p),key) for p,key in (
    (r"(?:ты (?:опять |снова )?задала сразу несколько вопросов|(?:задавай|давай) (?:только )?по одному вопросу|задавай один вопрос за раз)","one_at_once"),
    (r"(?:ты (?:опять |снова )?ответила слишком официально|(?:слишком официально|без канцелярита)[, ]+давай (?:попроще|проще)|обычно отвечай без официоза)","plain_style"),
    (r"(?:ты (?:опять |снова )?повторила (?:вопрос|одну и ту же фразу)|не повторяй уже заданный вопрос)","no_repeat"),
    (r"ты (?:опять |снова )?слишком часто повторяла обращение","no_vocative"),
    (r"(?:ты (?:пишешь|отвечаешь) слишком длинно|(?:слишком длинно|многовато)[, ]+давай (?:кратко|короче)|(?:теперь|дальше) (?:отвечай |пиши )?(?:короче|покороче|кратко))","brief"),
    (r"(?:ты (?:пишешь|отвечаешь) слишком кратко|(?:слишком коротко|маловато)[, ]+давай подробнее|(?:теперь|дальше) (?:отвечай |пиши )?(?:подробно|подробнее))","detail"),
))
_STYLE_RESET=re.compile(r"(?:верни (?:прежний|обычный) стиль|отмени (?:эту |последнюю )?поправку (?:по стилю|к стилю)|(?:дальше|теперь) (?:отвечай|пиши) как обычно)")
_STYLE_NEXT=re.compile(r"(?:а (?:почему (?:именно )?так|что это (?:меняет|значит)|если наоборот)|можно (?:пример|ещ[её] один пример)|а на (?:конкретном )?примере|объясни (?:это|тот же пример) иначе|покажи на примере|разверни (?:эту|ту же) мысль)")
_HINTS["one_at_once"]="Если уточнение действительно нужно, задай один вопрос и дождись ответа; если всё ясно, не спрашивай."
_HINTS["normal_delivery"]="Хозяин отменил недавнюю поправку к манере речи. Дальше отвечай по ситуации, не повторяй и не заменяй её новым постоянным правилом."


def _style_key(raw):
    if (not isinstance(raw,str) or len(raw)>130 or "?" in raw or "？" in raw or _LITERALS.search(raw)
            or not re.fullmatch(r"[а-яёА-ЯЁ ,.!.…-]+",raw)):
        return ""
    t=_plain(raw)
    if _STYLE_RESET.fullmatch(t):return "normal_delivery"
    return next((key for pattern,key in (*_STYLE_EDITS,*_STYLE_CUES) if pattern.fullmatch(t)),"")


def _carry_delivery(text,pairs):
    # If the person specified "this one time", asks a different question, starts
    # a scene or hasn't resolved an earlier choice, no previous correction leaks.
    topic=_user_cue(text)
    if not (_FOLLOW.fullmatch(topic) or _STYLE_NEXT.fullmatch(topic)) or _LITERALS.search(text):
        return ""
    for user,reply in pairs:
        if not isinstance(user,str) or not _plain(reply) or _multiple_choices(reply):return ""
        if rule:=_style_key(user):
            return "" if rule=="normal_delivery" else rule
        old=_user_cue(user)
        if _LITERALS.search(user) or not (_FOLLOW.fullmatch(old) or _STYLE_NEXT.fullmatch(old)):return ""
    return ""


def context_hint(text, history=(), *, daypart=None, resumed=False):
    """Fixed optional delivery hints for this reply, never memories or user-supplied text."""
    t = _user_cue(text)
    if not t or t in {"ну", "м", "мм", "угу", "хм", "эм"}:
        return ""
    pairs = list(_recent_pairs(history))
    mode, length = _daily_mode(t) or _mode(t), _length(t)
    greeting = _GREETING.fullmatch(t)
    if greeting:
        mode = "talk"
    news = _NEWS.match(t)
    if not mode and "?" not in text and not re.search(r"\b(?:но|однако|плохая и хорошая|хорошая и плохая)\b", t):
        outcome = _RESULT.fullmatch(t)
        if news:
            mode = "bad_news" if news["kind"] in {"плохая", "плохие", "грустная"} else "good_news"
        elif outcome:
            mode = "bad_news" if outcome["neg"] else "good_news"
    explicit_resume = bool(_RESUME.fullmatch(_RETURN_PREFIX.sub("", t, count=1)))
    follow = bool(_FOLLOW.fullmatch(t)) or explicit_resume
    # A bare yes after a gap is not consent to continue an old conversation.
    if resumed is True and t in {"да", "давай"}:
        follow = False
    if not mode and follow:
        active = pairs
        if resumed is True or explicit_resume:
            # «До завтра» isn't itself a topic. Don't jump over «стоп».
            active = list(pairs)
            while active and _daily_mode(_plain(active[0][0])) in {"rest", "bye"}:
                active.pop(0)
        mode, previous_length = _follow_context(active)
        length = length or previous_length
    intent = scene_intent(text, history) if mode in {"", "continue", "scene"} or _FEELINGS.fullmatch(t) else ""
    if intent == "continue":
        mode = "scene"
    elif mode == "scene" and intent == "stop":
        mode = ""  # Leave a possibly literal or declined gesture unforced.
    elif mode == "scene" and follow and intent != "continue":
        mode = ""  # A skipped, declined or interrupted gesture isn't consent.
    elif not mode and _FEELINGS.fullmatch(t):
        mode = "feelings"
    # A positive interjection alone is not sarcasm. Only the user's immediately
    # preceding explicit report supplies a tentative reading, never the model's words.
    if (not mode and not resumed and pairs and t.startswith(("ну ", "ну,", "просто "))
            and _PRAISE.fullmatch(t) and _SETBACK.fullmatch(_plain(pairs[0][0]))
            and re.fullmatch(r"(?:поняла|досадно|обидно|жаль|неприятно|сочувствую|да, неприятно)", _plain(pairs[0][1]))):
        mode = "possible_irony"
    switch=_SWITCH.fullmatch(t)
    if switch:
        new=switch["next"] or ""
        # A new scene needs a fresh explicit invitation. A change of subject is
        # never a reason to append previous locations, intimacy or the old tone.
        mode=_daily_mode(new) or _mode(new)
        if mode in {"scene","switch"}:mode=""
        if not mode and "по делу" in switch["switch"]:mode="work"
    if mode=="position_review" and not resumed:
        mode=_position_hint(pairs)
    if mode=="specific_objection":
        prior=_user_cue(pairs[0][0]) if pairs and not resumed else ""
        if not (re.match(r"^я (?:думаю|считаю)[, ]+.{4}",t) or
                (prior and not _LITERALS.search(pairs[0][0]) and re.fullmatch(r"я (?:думаю|считаю)[, ]+[^.!?;]{4,180}",prior))):
            mode="missing_thesis"
    if t in {"да","давай"} and not resumed and pairs and not _LITERALS.search(text):
        previous=pairs[0][1]
        if _sole_topic(previous):
            mode="single_topic"
        elif (isinstance(previous,str) and not _LITERALS.search(previous) and
              re.fullmatch(r"(?:как(?:ой|ая|ое|ую|ие)|котор[а-я]+|где|когда|сколько|что именно|о чем|про что) [^?!]{1,140}[?？]",previous.strip().casefold())):
            mode="unclear"
    hints = [value for value in (mode, length) if value]
    if switch: hints.append("switch")
    if t=="объясни попроще": hints.append("plain_style")
    if mode == "check_error" and not resumed and pairs:
        correction = _CORRECTION.fullmatch(t)
        if (correction and correction[1] != correction[2] and isinstance(pairs[0][1], str)
                and len(pairs[0][1]) <= 4000 and not _LITERALS.search(pairs[0][1])):
            reply = _plain(pairs[0][1])
            named = lambda word: re.search(r"(?<![\w-])"+re.escape(word)+r"(?![\w-])", reply)
            if named(correction[1]) and not named(correction[2]):
                hints[0] = "anchored_repair"
    if mode in {"initiative", "topic"}:
        prior = _plain(pairs[0][0]) if pairs and not resumed else ""
        hints.append("grounded_topic" if _OPEN_CHOICE.match(prior) and not re.search(
            r"\b(?:уже решил[аи]?|уже выбрал[аи]?|закрыли тему|неважно|передумал[аи]?|не (?:надо|обсуждаем))\b", prior
        ) else "quiet_topic")
    if length == "detail" and mode in {"opinion", "character_choice", "reconsider", "dignity"}:
        hints.append("long_voice")
    if _DEICTIC.fullmatch(t):
        hints.append(_reference(pairs) if not resumed and _POINTS_TO_SOMETHING.search(t) else "subtext")
    if mode == "scene":
        # A temporary delivery direction cannot be inferred from generated text.
        # Carry at most three explicit continuations; never across a wall-clock gap,
        # changed subject, refusal, different scene setup, or a request for real help.
        mood = _SCENE_AFFECT.fullmatch(t) if "?" not in text and not _LITERALS.search(text) else None
        if not mood and intent == "continue" and not resumed:
            for prior, _ in pairs:
                if not isinstance(prior, str) or "?" in prior or _LITERALS.search(prior):
                    break
                old = _plain(prior)
                mood = _SCENE_AFFECT.fullmatch(old)
                if mood or not _scene_follow(old):
                    break
        if mood:
            hints.append(_AFFECT_KEYS[mood[1]])
        if _BOOK_SCENE.match(t):
            hints.append("book_scene")
        if _SHOT.fullmatch(t):
            hints.append("close_scene")
        elif _IMPLIED.fullmatch(t):
            hints.append("implied_scene")
        elif _FAST.fullmatch(t):
            hints.append("quick_scene")
    if mode == "scene" and _repeated_scene(pairs):
        hints.append("fresh_scene")
    current_delivery=_style_key(text)
    if current_delivery and current_delivery not in hints:
        hints.append(current_delivery)
    if not resumed and not current_delivery and mode not in {"unclear","pause","boundary","rest","bye","scene","reality"}:
        delivery=_carry_delivery(text,pairs)
        if delivery and delivery not in hints:
            hints.append(delivery)
    if resumed is True and follow and mode not in {"", "unclear", "pause"}:
        hints.append("resume")
    if greeting:
        # The user's literal greeting always beats the clock. Never interpolate clock input.
        part = _GREETING_PART.get(greeting[1], daypart)
        if isinstance(part, str) and part in ("morning", "day", "evening", "night"):
            hints.append(part)
    if _QUOTED_ADDRESS.fullmatch(" ".join(text.casefold().split()).strip(" .!?")):
        hints.append("no_vocative")
    for pattern, key in _STYLE_CUES:
        if pattern.fullmatch(t):
            hints.append(key)
    if mode != "pause" and _REPEAT_CUE.search(t):
        hints.append("no_repeat")
    # Short input alone is not a permanent preference or evidence of mood. A
    # greeting can be brief; a two-word calculation or direct question needs its answer.
    if not length and mode == "talk" and len(t.split()) <= 3:
        hints.append("light")
    if mode not in {"pause", "unclear", "rest", "bye"} and len(pairs) >= 2:
        first = _opener(pairs[0][1])
        # Extend only delivery-pattern counts, never subject, intent or permission.
        # An intermittent catchphrase must recur three times, not merely twice.
        prior_replies = [reply for _, reply in _recent_pairs(history, 8)] if not resumed else [p[1] for p in pairs[:2]]
        if (mode in {"talk","chat","affection","opinion","listen","warm","good_news","bad_news"}
                and not resumed and all(isinstance(r,str) and len(r)<=1600 and not _LITERALS.search(r)
                    and _OFFER_END.search(r) for r in prior_replies[:2])):
            hints.append("no_offer_loop")
        if first and (first == _opener(pairs[1][1]) or sum(_opener(r) == first for r in prior_replies) >= 3):
            hints.append("variety")
        elif "no_vocative" not in hints and (all(_VOCATIVE.search(_plain(reply)) for _, reply in pairs[:2]) or
                sum(bool(_VOCATIVE.search(_plain(r))) for r in prior_replies) >= 4):
            hints.append("no_vocative")
    return _PREFIX + " ".join(_HINTS[name] for name in dict.fromkeys(hints)) if hints else ""
