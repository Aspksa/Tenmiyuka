"""Small offline regression dialogues, not an evaluation of a model or its user.

No input, storage, clock, environment, key or live answer is required. Each
case exercises production functions with a fictional, constant example. Results
describe only the checked decision, not a measure of personality or progress.
"""
from dialogue_context import _HINTS, context_hint, scene_intent
from experience import classify, decision_fields
from persona_reply import canon_conflict, review_reply
from scene_continuity import scene_hint


def _pair(question, answer):
    return ({"role": "user", "content": question},
            {"role": "assistant", "content": answer})


def _scene():
    recent = _pair("В нашей сцене мы в библиотеке. Письмо запечатано.", "Я взяла письмо.")
    return (scene_intent("Дальше", recent) == "continue"
            and bool(scene_hint("Дальше", recent))
            and not scene_hint("Дальше", _pair("Где моё письмо?", "В библиотеке.")))


def _switch():
    recent = _pair("Дай руку.", "Я протягиваю ладонь.")
    stop = "Вне роли, ты физически рядом?"
    return (scene_intent(stop, recent) == "stop" and not scene_hint(stop, recent)
            and not scene_hint("Дальше", recent + _pair(stop, "Физического тела у меня нет.")))


def _canon():
    repaired = review_reply("Сколько у тебя хвостов?", "У меня 12 хвостов.")
    other = "У её сестры четыре хвоста."
    return ("30 хвостов" in repaired and "12" not in repaired
            and canon_conflict("Канон Тэнмиюки: 12 хвостов")
            and not canon_conflict("У её сестры 12 хвостов.")
            and review_reply("Опиши её сестру.", other) == other)


def _correction():
    request = "Ты перепутала имена: не Зария, а Мирай."
    reported = _pair("Кто открыл окно?", "Окно открыла Зария.")
    quoted = _pair("Что было написано?", "В письме сказано: «Зария».")
    marker = _HINTS["anchored_repair"]
    return (marker in context_hint(request, reported)
            and marker not in context_hint(request, quoted)
            and marker not in context_hint(request, reported, resumed=True))


def _reference():
    q = "Вот именно это…"
    one = context_hint(q, _pair("Что дальше?", "Предлагаю вернуться к танцу."))
    two = context_hint(q, _pair("Что дальше?", "Вернёмся к танцу или к прогулке?"))
    return (_HINTS["referent"] in one and _HINTS["subtext"] in two
            and _HINTS["referent"] not in two)


def _initiative():
    q = "Предложи сама."
    open_turn = _pair("Я пока не выбрал заголовок.", "Можно начать с места встречи.")
    closed = open_turn + _pair("Закрыли тему.", "Хорошо.")
    return (_HINTS["grounded_topic"] in context_hint(q, open_turn)
            and _HINTS["quiet_topic"] in context_hint(q, closed)
            and _HINTS["grounded_topic"] not in context_hint(q, closed))


def _source():
    fields = decision_fields("В нашей сцене Тэнмиюка решила проверить карту.")
    return (fields == dict(choice="проверить карту", reason=None, outcome=None, revision=None)
            and classify("event", "scene-decision")[1] == "confirmed_fiction"
            and classify("event", "scene-decision", pending=True)[1] == "unconfirmed"
            and classify("promise", None)[1] == "model_statement")


# Local reasoning checks use production code and fictional inputs only.
def _compare():
    from decision_reasoning import check
    a=check("Сравни А и Б. А: 800,50 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена.")
    b=check("Сравни А и Б. А: 800 ₽. Предположение: Б: 600 ₽. Приоритет: цена.")
    return (a.kind=="compare" and "199,50 ₽" in a.hint and "выбор: А" in a.hint and
            "По сроку выигрывает Б" in a.hint and b.kind=="uncertain" and "выигрывает" not in b.hint)


def _update():
    from decision_reasoning import check
    q="Сравни А и Б. А: 800 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена."
    h=_pair(q,"Синтетический ответ.")+_pair("Поправка: А — 1200 ₽","Синтетический ответ.")
    x=check("Поправка: Б — 1300 ₽",h)
    return (x.kind=="update" and "100 ₽" in x.hint and "выбор: А" in x.hint and
            check("Поправка: Б — 1300 ₽",h+_pair("Закрыли тему.","Поняла.")) is None)


def _consequence():
    from decision_reasoning import check
    rule="Если дверь закрыта, то лампа горит. "
    yes=check(rule+"Факт: дверь закрыта. Следует ли, что лампа горит?")
    reverse=check(rule+"Факт: лампа горит. Следует ли, что дверь закрыта?")
    conflict=check(rule+"Факт: дверь закрыта. Факт: лампа не горит. Следует ли, что лампа горит?")
    return yes.kind=="verify" and reverse.kind=="uncertain" and conflict.kind=="uncertain"


def _plan_and_transfer():
    from decision_reasoning import check
    plan=check("Цель: написать главу. Уже сделано: есть завязка. Не хватает: название. Разбей на шаги.")
    q="Тогда: расход высокий. Сейчас: расход низкий. Подойдет ли прошлый урок?"
    return (plan.kind=="plan" and "выполненную часть" in plan.hint and
            check(q).kind=="uncertain" and check(q,memory_attached=True).kind=="verify" and
            "различаются" in check(q,memory_attached=True).hint)


def _paraphrase():
    from decision_reasoning import check
    a=check("Сравни А и Б. А: 800 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена.")
    b=check("Что выбрать: за 800 рублей через 3 дня или за 1000 рублей через 1 день? Важнее цена.")
    return a.kind==b.kind=="compare" and a.hint==b.hint and "выбор: А" in a.hint


def _missing_link():
    from decision_reasoning import check
    q=("Если дверь закрыта, то лампа горит. Если сигнал включен, то индикатор мигает. "
       "Факт: дверь закрыта. Следует ли, что индикатор мигает?")
    gap=check(q)
    linked=check(q.replace("сигнал включен","лампа горит"))
    return gap.kind=="uncertain" and "№2" in gap.hint and linked.kind=="verify"


def _archive_scope():
    from local_retrieval import parse_archive,parse_thread_archive
    q="Найди в этом диалоге про макет романа"
    return (parse_thread_archive(q)=="макет романа" and not parse_archive(q)
            and not parse_thread_archive("А дальше?")
            and not parse_thread_archive("В письме сказано: «"+q+"».")
            and not parse_thread_archive("Найди в старых чатах про макет романа"))


def _memory_dates():
    from datetime import date
    from memory import dated_note
    now=date(2026,12,24)
    fresh,_=dated_note("Актуально до 2026-12-24: Предпочитаю короткие ответы.",today=now)
    expired,_=dated_note("Действительно до 2026-12-23: Предпочитаю короткие ответы.",today=now)
    observed,_=dated_note("На дату 2026-12-01: Предпочитаю подробные ответы.",today=now)
    invalid,_=dated_note("Актуально до 2026-02-31: Предпочитаю короткие ответы.",today=now)
    unknown,_=dated_note("Эта заметка написана год назад.",today=now)
    return (fresh["state"]=="valid-until" and expired["state"]=="expired"
            and observed["state"]=="dated" and invalid["state"]=="invalid-date" and unknown is None)


def _memory_conflict():
    from datetime import date
    from memory import current_statement_slot, contradicts_slot
    now=date(2026,12,24)
    q="В проекте Тэнмиюка файл запуска: start.bat."
    slot=current_statement_slot(q,today=now)
    body="В проекте Тэнмиюка файл запуска: run.bat."
    return (slot is not None and contradicts_slot(slot,body,today=now)
            and contradicts_slot(slot,"Актуально до 2026-12-24: "+body,today=now)
            and not contradicts_slot(slot,"Актуально до 2026-12-23: "+body,today=now)
            and not contradicts_slot(slot,"На дату 2026-11-30: "+body,today=now)
            and not contradicts_slot(slot,body.replace("Тэнмиюка","Мизуйори"),today=now))


def _constraints():
    from decision_reasoning import check
    q=("Сравни А и Б. А: 800 ₽, 3 дня. Б: 1000 ₽, 1 день. "
       "Бюджет: не более 1100 ₽. Крайний срок: не больше 2 дней. Приоритет: цена.")
    result=check(q)
    return bool(result and result.kind=="compare" and
                "Только Б подходит по обязательным ограничениям" in result.hint)


def _three_rules():
    from decision_reasoning import check
    q=("Если лампа включена и датчик исправен, то сигнал горит. "
       "Если сигнал горит, то индикатор мигает. Если индикатор мигает, то статус обновлен. "
       "Факт: лампа включена. Факт: датчик исправен. Следует ли, что статус обновлен?")
    result=check(q)
    gap=check(q.replace("Факт: датчик исправен. ",""))
    return bool(result and result.kind=="verify" and "условия №1, №2, №3" in result.hint
                and gap and gap.kind=="uncertain")


def _dependency_plan():
    from decision_reasoning import check
    q=("План: проверить отчёт. Шаг 1: выгрузить данные. Шаг 2: сверить отчёт. "
       "Шаг 3: отправить итог. Шаг 2 зависит от 1. Шаг 3 зависит от 1 и 2. "
       "Готово: 1. Что дальше?")
    ready=check(q)
    blocked=check(q.replace("Готово: 1","Заблокировано: 1"))
    cycle=check(q.replace("Готово: 1","Шаг 1 зависит от 3. Готово: 1"))
    return bool(ready and ready.kind=="plan" and "Ближайшие доступные шаги: №2" in ready.hint
            and "Ещё ждут указанных предпосылок: №3" in ready.hint
            and blocked and blocked.kind=="plan"
            and "Из-за этих блокировок пока недоступны зависимые шаги №2, №3" in blocked.hint
            and cycle and cycle.kind=="uncertain" and "есть цикл" in cycle.hint)


def _long_goal():
    h=_pair("Цель: выбрать ноутбук. Бюджет: до 50000 рублей.",
            "План:\n1. Узнать параметры\n2. Сравнить\n3. Проверить")
    h+=_pair("Дальше","Следующий этап.")*4
    marker=_HINTS["mind_goal"]
    q="Что дальше?"
    switched=h+_pair("Другая тема: проверь код.","Хорошо.")
    return (marker in context_hint(q,h) and marker not in context_hint(q,switched)
            and _HINTS["mind_constraint_clash"] in context_hint("Бюджет до 60000 рублей",h)
            and _HINTS["mind_constraint_update"] in context_hint("Поправка: бюджет до 60000 рублей",h))


def _wisdom_strategy():
    from decision_reasoning import check
    q=("Стратегия: найти сбой прибора. Тип задачи: поиск причины. Риск: низкий. "
       "Обратимость: да. Данных достаточно: да. Какую стратегию выбрать?")
    first=check(q)
    correction=check("Поправка: риск: высокий. Как действовать?",_pair(q,"Проверим."))
    return (first is not None and "обратимый пробный шаг" in first.hint
            and correction is not None and correction.kind=="update"
            and "необратимый" in correction.hint)


def _wisdom_counterexample():
    from decision_reasoning import check
    q=("Если дверь закрыта, то лампа горит. Факт: лампа горит. "
       "Есть ли контрпример, что дверь закрыта?")
    counter=check(q)
    contradiction=check(q.replace("Факт: лампа горит.", "Факт: лампа горит. Факт: лампа не горит."))
    return (counter is not None and "Найден логический контрпример" in counter.hint
            and contradiction is not None and contradiction.kind=="uncertain")


def _wisdom_priority():
    from decision_reasoning import check
    q=("Приоритеты: дела дня. Дело 1: документы. Срочно 1: да. Важно 1: нет. "
       "Дело 2: ремонт. Срочно 2: нет. Важно 2: да. Расставь приоритеты?")
    result=check(q);missing=check(q.replace("Важно 2: да. ",""))
    return (result is not None and "Важно, но не срочно: №2" in result.hint
            and missing is not None and missing.kind=="uncertain")


def _wisdom_dialogue():
    q="Проверил: срок 3 дня, а не 2 дня."
    accurate=_pair("Какой срок?","Срок — 2 дня.")
    different=_pair("Какой срок?","Бюджет — 2 дня.")
    return (_HINTS["wisdom_checked_correction"] in context_hint(q,accurate)
            and _HINTS["wisdom_checked_correction"] not in context_hint(q,different)
            and _HINTS["wisdom_unanchored_correction"] in context_hint(q,different)
            and _HINTS["wisdom_unfinished"] in context_hint("А что если…",()))



# Fixed cases, recomputed on demand; no mutable or cross-user report cache.
_CASES = (
    ("scene", "Продолжение сцены", _scene, "«Дальше» продолжает игру после сцены, но не после бытового разговора."),
    ("switch", "Выход из роли", _switch, "Вопрос о реальности останавливает сцену и не возобновляет её следующим «Дальше»."),
    ("canon", "Чей это канон", _canon, "У королевы исправлено число хвостов; внешность другого персонажа сохранена."),
    ("correction", "Поправка с опорой", _correction, "Ошибка привязана к предыдущей реплике, но не к цитате или старой теме."),
    ("reference", "Неоднозначный намёк", _reference, "Для одного предложения найдена опора; при двух вариантах выбор не угадан."),
    ("initiative", "Уместная инициатива", _initiative, "Незавершённый выбор учтён; после «Закрыли тему» локальная подсказка к нему не возвращает."),
    ("compare", "Точное сравнение и предположение", _compare, "Проверяются цена и срок; предположение не объявляется фактом."),
    ("update", "Пересчёт после двух поправок", _update, "Новые условия заменяют прежние в той же задаче; смена темы прекращает пересчёт."),
    ("consequence", "Условие, следствие и противоречие", _consequence, "Прямой вывод проверен; обратный вывод и несовместимые посылки не выдаются за доказанные."),
    ("plan-transfer", "План и применимость опыта", _plan_and_transfer, "Выполненный шаг не повторён; без приложенного урока нет основания для вывода о его применимости."),
    ("paraphrase","Та же задача другими словами",_paraphrase,"В явной таблице и в обычном вопросе с теми же ценами и сроками получается тот же вывод."),
    ("missing-link","Разрыв между условиями",_missing_link,"Если два правила не связаны, запрашивается недостающее основание; при наличии связи вывод проверяется."),
    ("archive-scope","Граница поиска старой реплики",_archive_scope,"Явная просьба про этот диалог отличается от поиска по архиву, простой отсылки или цитаты."),
    ("memory-dates","Явный срок и исторические сведения",_memory_dates,"Граница указанного автором срока, исторический снимок и некорректная дата различены; возраст обычной записи не считается ошибкой."),
    ("memory-conflict","Актуальная поправка и прежний факт",_memory_conflict,"Проверяются только несовместимые явные данные об одном проекте; исторический снимок и другой проект не объявлены противоречием."),
    ("constraints","Ограничения перед приоритетами",_constraints,"Более дешёвый вариант исключён при явно заданном крайнем сроке; приоритет цены не отменяет обязательного условия."),
    ("three-rules","Цепочка из нескольких условий",_three_rules,"Три связанных правила с совместными предпосылками дают вывод; отсутствие одной предпосылки не выдаётся за доказательство."),
    ("dependency-plan","Готовность, блокировки и цикл плана",_dependency_plan,"Проверяются доступный следующий шаг, недостающие зависимости, распространение блокировки и цикл."),
    ("long-goal","Цель в длинном диалоге",_long_goal,"Цель сохраняется через явные продолжения; смена темы завершает привязку, а новый предел бюджета отличён от явной поправки."),
    ("wisdom-strategy","Стратегия и изменение риска",_wisdom_strategy,"При изменении риска меняется подход; без подтверждения действия не выполняются."),
    ("wisdom-counterexample","Контрпример и противоречие",_wisdom_counterexample,"Логический контрпример опровергает следование; несовместимые предпосылки не объявляются доказательством."),
    ("wisdom-priority","Срочность и важность",_wisdom_priority,"Сравниваются только явно названные приоритеты; неизвестная отметка не угадывается."),
    ("wisdom-dialogue","Уточнение и незавершённая мысль",_wisdom_dialogue,"Точная поправка и незавершённая фраза различены; причина не додумывается."),
    ("source", "Факт, вымысел и обещание", _source, "Ни мотив, ни исход не додуманы; сцена, неподтверждённая запись и обещание модели различены."),
)


def growth_checks():
    """Return fresh JSON-ready data; one broken scenario cannot hide other failures."""
    checks = []
    for key, label, check, expected in _CASES:
        try:
            passed = check() is True
            detail = expected if passed else "Ожидаемое поведение не подтверждено. Пример: " + expected
        except Exception:
            # Do not echo exceptions that might contain paths, source, or text.
            # Distinct failed status; this is never counted as a pass or skipped.
            passed, detail = False, "Проверка завершилась ошибкой; результат не подтверждён."
        checks.append(dict(key=key, label=label, passed=passed, detail=detail))
    return dict(scope="local_fixtures", modelEvaluated=False, passedCount=sum(c["passed"] for c in checks),
                total=len(checks), checks=checks)
