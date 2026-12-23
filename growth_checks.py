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
