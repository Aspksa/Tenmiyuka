"""Read-only, bounded presentation of documented changes; no separate store."""
def project(observations, stamps, paths, diary, warnings, biography, checks=()):
    from experience import decision_fields
    chronicle=[]; milestones=[]
    for (cid,mid),(kind,quote,src,prior) in observations.items():
        # Raw observations also include habits whose witnesses may have been
        # removed. Only include those after full validation in a path below.
        if kind not in {"scene","scene-decision"}:
            # A character declaration may have a revoked scene prerequisite.
            # Validated changes and linked convictions appear separately below.
            continue
        if kind=="scene-decision" and not decision_fields(quote):
            continue
        chronicle.append(dict(kind=kind,label="Выбор королевы" if kind=="scene-decision" else "Принятая сцена",
                              text=quote,when=stamps[cid,mid],sources=[src]))
    for entry in biography["entries"]:
        practice=entry.get("characterPractice")
        if practice:
            refs=[{k:entry[k] for k in ("conversationId","messageId","memoryId","version")}]
            detail=practice["before"]+" → "+practice["after"]+". Причина со слов автора: "+practice["because"]
            milestones.append(dict(kind="authored-practice",label=entry["label"],state="Изменение принято автором",detail=detail,sources=refs))
            chronicle.append(dict(kind="authored-practice",label=entry["label"],text=detail,when=entry.get("observedAt"),sources=refs))
        if entry["facet"]!="cherished-memory":continue
        origin=entry.get("sceneSource")
        refs=[{k:entry[k] for k in ("conversationId","messageId","memoryId","version")}]
        if origin:
            observed=observations.get((origin["conversationId"],origin["messageId"]))
            if observed and observed[2]==origin:refs.insert(0,origin)
        chronicle.append(dict(kind="cherished-memory",label=entry["label"],text=entry["text"],
                              when=entry.get("observedAt"),sources=refs))
    for row in diary:
        chronicle.append(dict(kind="revision",label=row["label"],text=row["before"]+" → "+row["after"],
                              when=row["when"],sources=row["sources"]))
    states={"decision-conviction":"Позиция принята","decision-reflection":"Вывод назван",
            "remembered-custom":"Традиция подтверждена","habit-practice":"Есть пример применения"}
    for path in paths:
        kind=path["kind"]
        state=states.get(kind)
        if not state:continue
        if kind=="habit-practice" and any(step["label"]=="Результат со слов автора" for step in path["steps"]):
            state="Получен отзыв"
        refs=path["sources"]
        last=max(refs,key=lambda s:s["messageId"])
        detail=" · ".join(step["label"]+": "+step["text"] for step in path["steps"])
        milestones.append(dict(kind=kind,label=path["label"],state=state,detail=detail,sources=refs))
        chronicle.append(dict(kind=kind,label=path["label"],text=detail,
                              when=stamps.get((last["conversationId"],last["messageId"])),sources=refs))
    chronicle.sort(key=lambda row:max(s["messageId"] for s in row["sources"]),reverse=True)
    return dict(chronicle=chronicle[:10],milestones=milestones[:6],practiceChecks=list(checks),canon=dict(
        state="conflict" if warnings else "no-observed-conflict",label="Тридцать хвостов",
        detail=("Найдено предложение изменить число хвостов. Канон не изменён." if warnings else
                "В просмотренных репликах не найдено предложения изменить число хвостов."),
        sources=[src for warning in warnings for src in warning["sources"]]))
