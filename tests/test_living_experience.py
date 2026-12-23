"""Explicit reactions stay attached to their own episode, not to today's user."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from memory_ledger import view
from storage import Database


class LivingExperience(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize()
        self.x=Experience(self.db);self.notes=Memory(self.db)

    def put(self,user,answer="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,answer,"mock")

    def get(self,cid,status="pending"):
        return self.x.handle("experience-list",{"status":status,"conversationId":cid})["entries"]

    def do(self,mode,e,**extra):
        return self.x.handle("experience-"+mode,{"experienceId":e["experienceId"],**extra})["entry"]

    def test_explicit_episode_not_current_mood_or_blanket_consent(self):
        question="Давай обсудим книгу?"
        answer="В книге есть короткая глава о музыке."
        cid=self.put(question,answer)
        appraisal="Мне было приятно обсуждать книгу."
        self.put(appraisal,cid=cid);(e,)=self.get(cid)
        self.assertEqual((e["kind"],e["detail"],e["quote"]),("event","emotion-context",appraisal))
        self.assertIsNotNone(e["priorMessageId"]);self.assertIsNone(e["priorQuote"])
        self.assertNotIn(answer,e["text"]);self.assertIn("не о текущем состоянии",e["text"])
        self.assertFalse(self.notes.search()["entries"])
        self.do("accept",e)
        (saved,)=view(self.db)["entries"]; self.assertEqual(saved["evidence"],"author_report")
        self.assertIn("не к нынешнему настроению",saved["warning"])
        self.notes.revoke(saved)
        self.assertFalse(self.notes.search()["entries"])
        self.assertFalse(self.get(self.put(appraisal)))
        cid=self.put("Обсудим музыку?","Люблю музыку.")
        self.put(appraisal,cid=cid);self.assertFalse(self.get(cid))
        cid=self.put("Я не хочу обсуждать книгу.","Не будем обсуждать книгу.")
        self.put(appraisal,cid=cid);self.assertFalse(self.get(cid))
        for unclear in ("Спасибо!","Хм.","Мне плохо.","Она писала: мне было приятно обсуждать книгу.",
                        "Если бы мне было приятно обсуждать книгу.","Мне было приятно обсуждать книгу?"):
            cid=self.put(question,answer)
            self.put(unclear,cid=cid);self.assertFalse(self.get(cid),unclear)

    def test_conversation_appraisal_and_behavioral_correction_are_not_success_claims(self):
        for phrase,kind in (("В этот раз ты ответила слишком сухо.","tone-reaction"),
                            ("Мне понравился спокойный тон твоего ответа.","tone-reaction"),
                            ("Мне понравился наш разговор про книги.","topic-reaction")):
            cid=self.put("Поговорим про книги?","В книге можно сделать короткую главу.")
            self.put(phrase,cid=cid);(e,)=self.get(cid)
            self.assertEqual(e["detail"],kind);self.assertIsNone(e["replacement"])
            self.assertIn("не постоянное правило",e["text"])
            self.do("dismiss",e);self.assertFalse(self.get(cid));self.do("restore",e)
            with self.db._write() as con:
                con.execute("UPDATE messages SET content='Другой совет.' WHERE id=?",(e["priorMessageId"],))
            self.assertFalse(self.get(cid)[0]["sourceValid"])
            with self.assertRaises(ChatError):self.do("accept",e)

    def test_prior_topic_source_edit_or_delete_invalidates_pending_and_accepted(self):
        for approved in (False,True):
            for erase in (False,True):
                cid=self.put("Обсудим книгу?", "В книге есть короткая глава.")
                self.put("Мне было приятно обсуждать книгу.",cid=cid)
                (entry,)=self.get(cid)
                if approved: self.do("accept",entry)
                with self.db._write() as con:
                    first=con.execute("SELECT source_id FROM reaction_context WHERE candidate_id=?",
                                      (entry["experienceId"],)).fetchone()[0]
                    if erase:
                        con.execute("DELETE FROM messages WHERE id=?",(first,))
                    else:
                        # Even changing to *another* book-related statement is
                        # not the identical evidence previously reviewed.
                        con.execute("UPDATE messages SET content='Я не читал эту книгу.' WHERE id=?",(first,))
                changed=self.get(cid,"accepted" if approved else "pending")[0]
                self.assertFalse(changed["sourceValid"])
                if approved:
                    latest=view(self.db)["entries"][0]
                    self.assertIsNone(latest["text"]);self.assertEqual(latest["evidence"],"metadata_only")
                    self.assertFalse(Recall(self.db).preview("что я раньше чувствовал в нашем разговоре про книгу")["memories"])
                else:
                    with self.assertRaises(ChatError):self.do("accept",entry)
        with self.db._connect() as con:
            self.assertEqual([r[1] for r in con.execute("PRAGMA table_info(reaction_context)")],["candidate_id","source_id"])

    def test_explicit_interest_reversal_but_not_one_off_or_auto_reminder(self):
        cid=self.put("Мне интересно обсуждать книги.")
        (e,)=self.get(cid);self.assertEqual(e["detail"],"topic-interest")
        self.do("accept",e)
        (other,)=self.get(self.put("Мне интересно обсуждать музыку."))
        self.assertIsNone(other["replacement"])
        (change,)=self.get(self.put("Мне больше не интересно обсуждать книги."))
        self.assertEqual(change["replacement"]["quote"],e["quote"])
        with self.assertRaises(ChatError): self.do("accept",change)
        ref={k:change["replacement"][k] for k in ("memoryId","version")}
        self.do("accept",change,replace=ref)
        self.assertIn("не интересно",self.notes.search()["entries"][0]["text"])
        self.assertFalse(self.get(self.put("Сегодня давай про книги.")))
        cid=self.put("Давай вернёмся позже к разговору о музыке.")
        (opened,)=self.get(cid,"open");self.assertEqual(opened["detail"],"topic")
        self.assertIn("не запланированное действие",opened["text"])
        self.do("close",opened);self.assertFalse(self.get(cid,"open"))

    def test_character_can_propose_an_interest_but_cannot_promote_her_own_words(self):
        proposal="В образе королевы я интересуюсь астрономией, потому что я учусь различать созвездия."
        cid=self.put("Какое увлечение тебе подходит как персонажу?",proposal)
        self.assertFalse(self.get(cid))
        self.assertFalse(self.get(self.put("Это подходит характеру Тэнмиюки.")))
        self.put("Это подходит характеру Тэнмиюки.",cid=cid)
        (e,)=self.get(cid)
        self.assertEqual((e["detail"],e["priorQuote"],e["reason"]),("character",proposal,"я учусь различать созвездия."))
        self.assertFalse(self.notes.search()["entries"])
        self.do("accept",e)
        (changed,)=self.get(self.put("По замыслу Тэнмиюка больше не интересуется астрономией."))
        self.assertEqual(changed["replacement"]["quote"],"Это подходит характеру Тэнмиюки.")
        self.assertIn(proposal,changed["replacement"]["text"])

    def test_fictional_hobbies_and_relationship_changes_only_when_author_supplied(self):
        cid=self.put("По замыслу Тэнмиюка интересуется астрономией, потому что она учится различать созвездия.")
        (e,)=self.get(cid);self.assertEqual((e["detail"],e["reason"]),("character","она учится различать созвездия."))
        self.do("accept",e)
        (different,)=self.get(self.put("В нашей истории Тэнмиюка интересуется картографией."))
        self.assertIsNone(different["replacement"])
        (lost,)=self.get(self.put("По замыслу Тэнмиюка больше не интересуется астрономией."))
        self.assertEqual(lost["replacement"]["quote"],e["quote"])
        cid=self.put("В нашей сцене сначала мы помирились после спора, потом договорились не торопить события.")
        (beat,)=self.get(cid);self.assertEqual(beat["detail"],"scene")
        self.assertIn("только внутри сцены",beat["text"]);self.do("accept",beat)
        self.assertEqual(view(self.db)["entries"][0]["evidence"],"confirmed_fiction")
        for not_evidence in ("Мы помирились после спора.","В нашей сцене мы теперь навсегда вместе.",
                             "Ты прогулялась по саду.","По замыслу Тэнмиюка интересуется 29 хвостами.",
                             "По замыслу Тэнмиюка интересуется астрономией, потому что ей одиноко без меня."):
            self.assertFalse(self.get(self.put(not_evidence)),not_evidence)
