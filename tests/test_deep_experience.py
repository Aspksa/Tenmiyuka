"""Reviewed, attributable changes; fiction never promoted to a personal fact."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from experience import Experience
from memory import Memory
from storage import Database


class DeepExperience(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name)); self.db.initialize()
        self.x=Experience(self.db);self.mem=Memory(self.db)

    def put(self,user,reply="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def get(self,cid,status="pending"):
        return self.x.handle("experience-list",{"conversationId":cid,"status":status})["entries"]

    def do(self,mode,e,**extra):
        return self.x.handle("experience-"+mode,{"experienceId":e["experienceId"],**extra})["entry"]

    def test_explicit_correction_in_existing_slot_and_disjoint_ones(self):
        first=self.put("Мне нравятся короткие ответы.")
        old=self.do("accept",self.get(first)[0])
        for fleeting in ("Отвечай не коротко, а подробно.","Сегодня отвечай не коротко, а подробно.",
                         "Если бы ты отвечала не коротко, а подробно.","На будущее: отвечай не коротко, а подробно?"):
            self.assertFalse(self.get(self.put(fleeting)),fleeting)
        correction="На будущее: отвечай не коротко, а подробно."
        cid=self.put(correction); (e,)=self.get(cid)
        self.assertEqual(e["quote"],correction)
        self.assertEqual(e["replacement"]["memoryId"],old["memoryId"])
        with self.assertRaises(ChatError):self.do("accept",e)
        self.assertIn("короткие ответы",self.mem.search()["entries"][0]["text"])
        self.do("accept",e,replace={k:e["replacement"][k] for k in ("memoryId","version")})
        self.assertEqual(len(self.mem.search()["entries"]),1)
        self.assertIn(correction,self.mem.search()["entries"][0]["text"])
        for phrase in ("Задавай один вопрос за раз.","Если ты не согласна, спокойно объясни почему."):
            (e,)=self.get(self.put(phrase));self.assertEqual(e["kind"],"preference");self.assertIsNone(e["replacement"])
        # No canonical persona/register overrides.
        self.assertFalse(self.get(self.put("Обращайся ко мне на вы.")))

    def test_link_milestone_only_to_the_actual_last_user_event(self):
        cid=self.put("Мы закончили главу.","Поздравляю!")
        self.put("Это был наш важный момент.",cid=cid)
        tagged=[x for x in self.get(cid) if x["detail"]=="moment"]
        self.assertEqual(len(tagged),1)
        e=tagged[0]
        self.assertEqual(e["priorQuote"],"Мы закончили главу.")
        self.assertEqual(e["quote"],"Это был наш важный момент.")
        self.assertLess(e["priorMessageId"],e["messageId"])
        self.assertFalse(self.mem.search()["entries"])
        self.do("dismiss",e)
        self.assertFalse([x for x in self.get(cid) if x["detail"]=="moment"])
        self.do("restore",e)
        self.assertEqual(self.get(cid)[0]["priorMessageId"],e["priorMessageId"])
        other=self.put("Что произошло?","Мы закончили главу.")
        self.put("Это был наш важный момент.",cid=other)
        self.assertFalse(self.get(other))
        self.assertFalse(self.get(self.put("Это был наш важный момент.")))
        cid=self.put("Мы закончили главу.","А что будем делать завтра?")
        self.put("Это был наш важный момент.",cid=cid)
        self.assertFalse([e for e in self.get(cid) if e["detail"]=="moment"])
        self.assertEqual(self.get(self.put("Важный момент: мы закончили сцену."))[0]["detail"],"moment")

    def test_fictional_chronology_not_a_promise_hypothesis_or_choice(self):
        ordered="В нашей сцене сначала мы пили чай, а потом мы танцевали."
        cid=self.put(ordered,"Завтра проверю отчет.")
        (e,)=self.get(cid)
        self.assertEqual((e["detail"],e["quote"]),("scene",ordered))
        self.assertTrue(e["text"].startswith("Вымышленное событие"))
        self.assertFalse(self.get(cid,"open"))
        natural="В нашей сцене сначала мы взялись за руки, потом вышли на балкон."
        self.assertEqual(self.get(self.put(natural))[0]["quote"],natural)
        for hypothetical in ("В нашей сцене мы могли бы танцевать.",
                             "В нашей сцене сначала мы пили чай, а потом она полюбила меня.",
                             "В нашей сцене сначала мы пили чай, а потом мы танцевали?",
                             "Мы пили чай, а потом мы танцевали."):
            self.assertFalse(self.get(self.put(hypothetical)),hypothetical)
        self.assertEqual(self.mem.search()["entries"],[])

    def test_real_advice_required_after_fiction_and_only_one_action(self):
        for prompt in ("Разыграем сцену: мастер советует что делать.","Скажи фразу: открой журнал."):
            cid=self.put(prompt,"Открой журнал.")
            self.put("Вне сцены: это помогло.",cid=cid)
            self.assertFalse([e for e in self.get(cid) if e["kind"]=="feedback"])
        cid=self.put("Как открыть проект?","Перезапусти приложение и обнови проект.")
        self.put("По твоему совету перезапустил приложение. Теперь всё работает.",cid=cid)
        self.assertFalse(self.get(cid))
        cid=self.put("Как открыть проект?","Перезапусти приложение.")
        self.put("Спасибо","Пожалуйста.",cid=cid)
        for report,detail in (("По твоему совету перезапустил приложение. Теперь всё работает.","success"),
                              ("Я перезапустил приложение, но всё ещё не запускается.","failure")):
            self.put(report,cid=cid); e=self.get(cid)[0]
            self.assertEqual((e["quote"],e["priorQuote"],e["detail"]),(report,"Перезапусти приложение.",detail))
        self.assertFalse(self.mem.search()["entries"])

    def test_unresolved_is_an_explicit_report_not_inferred_completion(self):
        phrase="Мы пока не решили, как закончить главу."
        cid=self.put(phrase,"Обсудим.")
        (entry,)=self.get(cid,"open");self.assertEqual((entry["detail"],entry["quote"]),("topic",phrase))
        self.assertIsNone(entry["memoryId"]);self.assertFalse(self.get(cid,"closed"))
        self.do("close",entry);self.assertFalse(self.get(cid,"open"))
        self.do("reopen",entry);self.assertEqual(self.get(cid,"open")[0]["experienceId"],entry["experienceId"])
        self.assertFalse(self.get(self.put("Мы пока не решили, как закончить главу?"),"open"))


if __name__=="__main__":
    unittest.main()
