"""Private, read-only temporal view. The journal stores *no* note/quote/prompt text.

A version is a fact about a local database write, not proof that the contents are
true. No prompt-builder imports this module. Superseded or revoked values cannot
be reconstructed from this ledger. SQLite backups are a separate feature.
"""
from datetime import datetime, timezone, timedelta
from experience import _CLOSED, note_importance, classify, character_facet, decision_fields
from local_retrieval import _private

LEDGER_MIGRATION = (
    """CREATE TABLE memory_versions(
         seq INTEGER PRIMARY KEY, note_id TEXT NOT NULL, version INTEGER NOT NULL,
         action TEXT NOT NULL CHECK(action IN ('baseline','created','changed','revoked')),
         changed_utc TEXT NOT NULL, source_lost INTEGER NOT NULL DEFAULT 0 CHECK(source_lost IN(0,1))
       )""",
    "CREATE INDEX memory_versions_note ON memory_versions(note_id,seq DESC)",
    # Record the observed baseline only, not a fictional reconstruction of older versions.
    """INSERT INTO memory_versions(note_id,version,action,changed_utc)
       SELECT id,version,'baseline',updated_utc FROM memory_notes ORDER BY updated_utc,id""",
    """CREATE TRIGGER memory_ledger_created AFTER INSERT ON memory_notes BEGIN
         INSERT INTO memory_versions(note_id,version,action,changed_utc)
         VALUES(NEW.id,NEW.version,'created',NEW.updated_utc);
       END""",
    """CREATE TRIGGER memory_ledger_changed AFTER UPDATE ON memory_notes
       WHEN NEW.version<>OLD.version OR NEW.text<>OLD.text OR NEW.source_id IS NOT OLD.source_id
         OR NEW.kind<>OLD.kind BEGIN
         INSERT INTO memory_versions(note_id,version,action,changed_utc,source_lost)
         VALUES(NEW.id,NEW.version,'changed',
           CASE WHEN OLD.source_id IS NOT NULL AND NEW.source_id IS NULL AND NEW.version=OLD.version
             THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE NEW.updated_utc END,
           OLD.source_id IS NOT NULL AND NEW.source_id IS NULL AND NEW.version=OLD.version);
       END""",
    """CREATE TRIGGER memory_ledger_revoked AFTER DELETE ON memory_notes BEGIN
         INSERT INTO memory_versions(note_id,version,action,changed_utc)
         VALUES(OLD.id,OLD.version,'revoked',strftime('%Y-%m-%dT%H:%M:%fZ','now'));
       END""",
    """CREATE TABLE experience_sources(
          candidate_id TEXT NOT NULL REFERENCES experience_candidates(id) ON DELETE CASCADE,
          message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
          PRIMARY KEY(candidate_id,message_id)
       ) WITHOUT ROWID""",
    """INSERT INTO experience_sources SELECT e.id,m.id FROM experience_candidates e
       JOIN messages m ON m.id=e.message_id AND m.conversation_id=e.cid AND trim(m.content,char(9,10,13,32))=e.quote
       WHERE e.superseded=0 AND e.status<>'dismissed'""",
    """CREATE INDEX experience_sources_message ON experience_sources(message_id)""",
    # Capture loss of the exact source before FK cascades remove its candidate.
    # Only IDs/version/date survive; a new explicit manual edit may establish a
    # fresh version. A deleted or edited quote never silently becomes a manual note.
    """CREATE TRIGGER memory_ledger_source_delete BEFORE DELETE ON messages BEGIN
         INSERT INTO memory_versions(note_id,version,action,changed_utc,source_lost)
           SELECT DISTINCT n.id,n.version,'changed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),1
           FROM experience_candidates e JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
           WHERE e.status='accepted' AND e.superseded=0 AND (e.message_id=OLD.id OR e.prior_id=OLD.id)
             AND NOT EXISTS (SELECT 1 FROM memory_versions v WHERE v.note_id=n.id AND v.version=n.version AND v.source_lost=1
                 AND v.seq=(SELECT max(last.seq) FROM memory_versions last WHERE last.note_id=n.id));
       END""",
    """CREATE TRIGGER memory_ledger_source_edit BEFORE UPDATE OF content,role,conversation_id ON messages
       WHEN NEW.content<>OLD.content OR NEW.role<>OLD.role OR NEW.conversation_id<>OLD.conversation_id BEGIN
         INSERT INTO memory_versions(note_id,version,action,changed_utc,source_lost)
           SELECT DISTINCT n.id,n.version,'changed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),1
           FROM experience_candidates e JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
           WHERE e.status='accepted' AND e.superseded=0 AND (e.message_id=OLD.id OR e.prior_id=OLD.id)
             AND NOT EXISTS (SELECT 1 FROM memory_versions v WHERE v.note_id=n.id AND v.version=n.version AND v.source_lost=1
                 AND v.seq=(SELECT max(last.seq) FROM memory_versions last WHERE last.note_id=n.id));
       END""",
    """CREATE TRIGGER experience_evidence_edit AFTER UPDATE OF content,role,conversation_id ON messages BEGIN
         DELETE FROM experience_sources WHERE message_id=OLD.id OR candidate_id IN
           (SELECT id FROM experience_candidates WHERE prior_id=OLD.id);
       END""",
)

# A topical appraisal refers to a whole prior turn. The ordinary prior_id
# identifies its assistant reply; this minimal receipt pins the participating
# user message as well. No copy of the earlier text. Never scan old chats.
_INVALIDATE_REACTION = """
    INSERT INTO memory_versions(note_id,version,action,changed_utc,source_lost)
      SELECT n.id,n.version,'changed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),1
      FROM reaction_context r JOIN experience_candidates e ON e.id=r.candidate_id
      JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
      WHERE r.source_id=OLD.id AND e.status='accepted' AND e.superseded=0
        AND NOT EXISTS(SELECT 1 FROM memory_versions v WHERE v.note_id=n.id AND v.version=n.version
            AND v.source_lost=1 AND v.seq=(SELECT max(seq) FROM memory_versions WHERE note_id=n.id));
    DELETE FROM experience_sources WHERE candidate_id IN
      (SELECT candidate_id FROM reaction_context WHERE source_id=OLD.id);
"""
REACTION_SOURCE_MIGRATION=(
    """CREATE TABLE reaction_context(
        candidate_id TEXT PRIMARY KEY REFERENCES experience_candidates(id) ON DELETE CASCADE,
        source_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE) WITHOUT ROWID""",
    "CREATE INDEX reaction_context_source ON reaction_context(source_id)",
    "CREATE TRIGGER reaction_source_deleted BEFORE DELETE ON messages BEGIN "+_INVALIDATE_REACTION+" END",
    """CREATE TRIGGER reaction_source_edited BEFORE UPDATE OF content,role,conversation_id ON messages
       WHEN NEW.content<>OLD.content OR NEW.role<>OLD.role OR NEW.conversation_id<>OLD.conversation_id BEGIN """
       +_INVALIDATE_REACTION+" END",
)


# Index of voluntarily accepted revisions. No previous note/source text, slot,
# preference value, or duplicate quote is copied here. Revoking the note
# cascades the whole character history. Source erasure leaves only its date
# and version while its successor is still active; nothing is sent to a model.
CHARACTER_REVISION_MIGRATION=(
    """CREATE TABLE character_revisions(
       note_id TEXT NOT NULL REFERENCES memory_notes(id) ON DELETE CASCADE,
       version INTEGER NOT NULL CHECK(version>0),
       candidate_id TEXT UNIQUE REFERENCES experience_candidates(id) ON DELETE SET NULL,
       accepted_utc TEXT NOT NULL, PRIMARY KEY(note_id,version)) WITHOUT ROWID""",
    """INSERT INTO character_revisions SELECT n.id,n.version,e.id,n.updated_utc
       FROM memory_notes n JOIN experience_candidates e ON n.id=e.memory_id AND n.version=e.note_version
         AND n.source_id=e.cid AND n.text=e.text AND e.status='accepted' AND e.superseded=0
         AND e.kind='preference' AND e.detail='character'""",
    """CREATE TRIGGER character_revision_accepted AFTER UPDATE OF status ON experience_candidates
       WHEN OLD.status='pending' AND NEW.status='accepted' AND NEW.kind='preference'
         AND NEW.detail='character' AND NEW.superseded=0 BEGIN
       INSERT INTO character_revisions(note_id,version,candidate_id,accepted_utc)
       SELECT n.id,n.version,NEW.id,n.updated_utc FROM memory_notes n WHERE n.id=NEW.memory_id
         AND n.version=NEW.note_version AND n.text=NEW.text AND n.source_id=NEW.cid;
       END""",
)


def _character_history(con, ident, version, secret):
    rows=con.execute("""SELECT h.version,h.accepted_utc,e.cid,e.message_id,e.quote,e.prior_id,e.prior_quote,
                               m.content,m.created_utc,c.title,p.content,p.role,e.status,e.superseded,
                               EXISTS(SELECT 1 FROM experience_sources s WHERE s.candidate_id=e.id AND s.message_id=m.id)
                        FROM character_revisions h LEFT JOIN experience_candidates e ON e.id=h.candidate_id
                          AND e.kind='preference' AND e.detail='character' AND h.version=e.note_version
                        LEFT JOIN messages m ON m.id=e.message_id AND m.conversation_id=e.cid AND m.role='user'
                        LEFT JOIN messages p ON p.id=e.prior_id AND p.conversation_id=e.cid
                        LEFT JOIN conversations c ON c.id=e.cid
                        WHERE h.note_id=? ORDER BY h.version DESC LIMIT 9""",(ident,)).fetchall()
    result=[]
    for rev,when,cid,mid,q,pid,pq,literal,observed,title,prior,role,status,superseded,receipt in rows[:8]:
        current=rev==version
        original=bool(status=="accepted" and bool(superseded)!=current and receipt and literal and literal.strip()==q
                      and not _private(q,secret) and (pq is None or
                          role=="assistant" and pq==prior and not _private(pq,secret)))
        facet=character_facet(q,pq) if original else None
        row=dict(version=rev,when=when,current=current,sourceAvailable=bool(facet),facet=facet)
        if facet:
            row.update(sourceId=cid,messageId=mid,observedAt=observed,quote=q,priorMessageId=pid,priorQuote=pq,
                       sourceTitle=title if title and not _private(title,secret) else None)
        result.append(row)
    return result,len(rows)>8


_LIMIT = 32


def view(db, secret=None):
    """32 recent writes; only the current, non-sensitive version can expose text.

    The query takes one read snapshot; joins are restricted to current exact
    version + approved source. Prior timestamps are journal dates, NOT story dates.
    """
    sql="""SELECT v.note_id,v.version,v.action,v.changed_utc,v.source_lost,n.kind,n.text,c.title,
                  e.kind,e.detail,e.quote,e.message_id,m.content,m.created_utc,
                  n.source_id,EXISTS(SELECT 1 FROM experience_sources s WHERE s.candidate_id=e.id AND s.message_id=e.message_id),
                  v.seq=(SELECT max(p.seq) FROM memory_versions p WHERE p.note_id=v.note_id)
           FROM memory_versions v LEFT JOIN memory_notes n ON n.id=v.note_id AND n.version=v.version
           LEFT JOIN conversations c ON c.id=n.source_id
           LEFT JOIN experience_candidates e ON n.id=e.memory_id AND n.version=e.note_version
             AND n.source_id=e.cid AND e.status='accepted' AND e.superseded=0
             AND (n.text=e.text OR (e.closed=1 AND n.text=? || e.text))
           LEFT JOIN messages m ON m.id=e.message_id AND m.conversation_id=e.cid
           ORDER BY v.seq DESC LIMIT ?"""
    with db._connect() as con:
        con.execute("BEGIN")
        rows=con.execute(sql,(_CLOSED,_LIMIT+1)).fetchall()
        histories={}
        # Only current, source-valid active character notes may expose the
        # historical source trail in the local ledger. All checks use the same
        # read snapshot (manual edit/revoke cannot leave a mixed-version view).
        for r in rows[:_LIMIT]:
            ident,version,_,_,lost,_,text,_,_,detail,_,_,_,_,cid,valid,last=r
            if last and detail=="character" and not lost and cid and valid and text and not _private(text,secret):
                histories[ident]=_character_history(con,ident,version,secret)
    result=[]
    for ident,version,action,stamp,lost,kind,content,title,ek,detail,quote,mid,literal,observed,cid,has_source,last in rows[:_LIMIT]:
        current=bool(last and kind and action!="revoked")
        # Rows whose source was already detached before the migration have no
        # reconstructable provenance. Do not redisplay generated text from them.
        if current and not cid:
            from memory_graph import _AUTO_PREFIX
            lost=lost or content.startswith(_AUTO_PREFIX+("Сведения о названном проекте", "Оценка стиля предыдущего ответа"))
        available=current and not lost and not _private(content,secret)
        mismatch=ek is not None and (not has_source or not literal or literal.strip()!=quote)
        if mismatch:
            available=False
        warn=("Текст источника изменён; требуется повторная проверка." if current and mismatch else
              "Источник удалён; текст не показывается." if current and lost else
              "Запись отозвана." if action=="revoked" else
              "Историческая версия; прежний текст не хранится в журнале." if not current else
              "Содержимое скрыто." if not available else
              "Отзыв относится к тому обмену, не к нынешнему настроению или правилу на будущее."
              if detail in {"tone-reaction","topic-reaction","emotion-context"} else
              "Подтверждена реплика, не выполнение обещания." if ek=="promise" else
              "Это исходное состояние при обновлении, а не история старых правок." if action=="baseline" else None)
        # Report concrete age for volatile project facts, not an assertion that
        # old information is wrong. No automatic external verification or update.
        if current and available and detail=="knowledge" and observed:
            try:
                observed_time=datetime.fromisoformat(observed)
                if observed_time.tzinfo and datetime.now(timezone.utc)-observed_time>timedelta(days=90):
                    warn=(warn+" " if warn else "")+"Сведения старше 90 дней; проверьте актуальность."
            except (TypeError,ValueError,OverflowError):
                pass
        cat,evidence=classify(ek or kind,detail)
        result.append(dict(memoryId=ident,version=version,action=action,when=stamp,current=current,
                           category=cat if available else None,evidence=evidence if available else "metadata_only",
                           importance=note_importance(quote or content,detail) if available else None,
                           text=content if available else None,sourceTitle=title if available and title
                           and not _private(title,secret) else None,observedAt=observed if available else None,
                           warning=warn))
        if available and detail in {"scene-decision","scene-outcome"} and (fields:=decision_fields(quote)):
            result[-1].update(decision=fields,decisionKind=detail,messageId=mid,sourceId=cid)
        if available and detail=="character" and ident in histories:
            trail,more=histories[ident]
            result[-1].update(characterHistory=trail,moreCharacterHistory=more,
                              characterFacet=next((x["facet"] for x in trail if x["current"]),None))
    return {"entries":result,"more":len(rows)>_LIMIT}

# Four linked turns, no copied reply/prompt text. A lost receipt permanently
# detaches this particular proposal; restoring a dismissed observation cannot
# silently reactivate an already weakened rule.
HABIT_SOURCE_MIGRATION=(
    """CREATE TABLE habit_basis(
       candidate_id TEXT NOT NULL REFERENCES experience_candidates(id) ON DELETE CASCADE,
       evidence_id TEXT NOT NULL REFERENCES experience_candidates(id) ON DELETE CASCADE,
       prompt_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
       answer_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
       correction_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
       PRIMARY KEY(candidate_id,evidence_id), UNIQUE(candidate_id,answer_id)) WITHOUT ROWID""",
    "CREATE INDEX habit_basis_evidence ON habit_basis(evidence_id)",
    """CREATE TRIGGER habit_source_changed BEFORE UPDATE OF content,model,role,conversation_id ON messages
       WHEN OLD.content<>NEW.content OR OLD.model IS NOT NEW.model OR OLD.role<>NEW.role OR OLD.conversation_id<>NEW.conversation_id
       BEGIN DELETE FROM habit_basis WHERE prompt_id=OLD.id OR answer_id=OLD.id OR correction_id=OLD.id; END""",
    """CREATE TRIGGER habit_observation_hidden BEFORE UPDATE OF status ON experience_candidates
       WHEN NEW.status='dismissed' AND OLD.status<>NEW.status
       BEGIN DELETE FROM habit_basis WHERE evidence_id=OLD.id; END""",
    """CREATE TRIGGER habit_basis_lost BEFORE DELETE ON habit_basis BEGIN
       INSERT INTO memory_versions(note_id,version,action,changed_utc,source_lost)
       SELECT n.id,n.version,'changed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),1
       FROM experience_candidates e JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
       WHERE e.id=OLD.candidate_id AND e.status='accepted' AND e.superseded=0
       AND NOT EXISTS(SELECT 1 FROM memory_versions v WHERE v.note_id=n.id AND v.version=n.version AND v.source_lost=1
           AND v.seq=(SELECT max(seq) FROM memory_versions WHERE note_id=n.id));
       DELETE FROM experience_sources WHERE candidate_id=OLD.candidate_id;
       END""",
)
