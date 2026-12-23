"""Calendar and provenance use local SQLite only. No new cloud permission."""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from memory_graph import graph
from storage import Database


class GroundedGraph(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize();self.r=Recall(self.db);self.exp=Experience(self.db);self.mem=Memory(self.db)
    def turn(self,text,cid="",answer="Хорошо.",model="mock/model"):
        return self.db.append_turn(cid,text,answer,model)
    def approve(self,cid,**more):
        e,=self.exp.handle("experience-list",{"conversationId":cid})["entries"]
        return self.exp.handle("experience-accept",dict(experienceId=e["experienceId"],**more))["entry"]
    def g(self,secret=None):return graph(self.db,secret=secret)
    @staticmethod
    def ref(n):return {k:n[k] for k in ("memoryId","version")}

    def test_calendar_search_offsets_chronology_no_match_and_source_scope(self):
        def at(prompt,stamp,model="mock/model"):
            c=self.turn(prompt,model=model)
            with self.db._write() as con:con.execute("UPDATE messages SET created_utc=? WHERE conversation_id=?",(stamp,c))
            return c
        # Sunday Dec 13 to Monday Dec 14 (calendar week starts Monday at user's
        # local midnight 14:00 UTC). Relative dates select the author's clock.
        early=at("Парусник у маяка","2026-12-13T13:59:30.000+00:00")
        late=at("Парусник вернулся","2026-12-13T14:01:00.000+00:00","another/model")
        last=at("Парусник у реки","2026-12-14T04:00:00.000+00:00")
        now=datetime(2026,12,15,2,tzinfo=timezone.utc)
        with patch("conversation_recall._now",return_value=now),patch("cloudru.complete",side_effect=AssertionError):
            lastweek=self.r.search_history("за прошлую неделю парусник",offsetMinutes=600)
            self.assertEqual([(t["conversationId"],t["localDate"]) for t in lastweek["turns"]],[(early,"2026-12-13")])
            self.assertEqual(self.r.search_history("сначала ранние: вчера парусник",offsetMinutes=600)["turns"][0]["conversationId"],late)
            found=self.r.search_history("с 2026-12-14 по 2026-12-14 парусник",offsetMinutes=600)
            self.assertEqual({i["conversationId"] for i in found["turns"]},{late,last})
            unknown=self.r.search_history("за прошлый месяц парусник",offsetMinutes=600)
            self.assertEqual(unknown,dict(turns=[],more=False,status="not-found"))
            for bad in ("с 2026-13-40 по 2026-12-12 парусник","с 2026-12-14 по 2026-12-13 парусник"):
                self.assertFalse(self.r.search_history(bad)["turns"])
            result=self.r.preview("Вспомни наш разговор про вчера парусник",late,600,model="another/model")
            self.assertEqual(result["turns"][0]["conversationId"],last)
            with self.assertRaises(ChatError):self.r.context(result["turns"],late,False)
            with self.assertRaises(ChatError):self.r.context(result["turns"],early,True)
            self.assertIn("Парусник у реки",self.r.context(result["turns"],late,True))
            with self.assertRaises(ChatError):self.r.search_history("парусник",offsetMinutes=True)
    def test_exact_direction_not_just_overlapping_nouns(self):
        one="В нашей сцене королева решила действовать без плана, потому что она не хотела торопиться."
        two="В этой сцене после её решения действовать без плана они пропустили деталь; поэтому она решила пересмотреть свой подход."
        three="По замыслу Тэнмиюка теперь предпочитает чёткий план, потому что в прошлой сцене они пропустили деталь."
        c=self.turn(one);a=self.approve(c);self.turn(two,c);b=self.approve(c);self.turn(three,c);d=self.approve(c)
        edges={(x['source'],x['target']):x['kind'] for x in self.g()['edges']}
        self.assertEqual(edges[a['memoryId'],b['memoryId']],'decision-outcome')
        self.assertEqual(edges[b['memoryId'],d['memoryId']],'outcome-position')
        self.assertFalse(self.g('прошлой сцене')['edges']==self.g()['edges'])
        self.db.delete_conversation(c);self.assertFalse(self.g()["edges"])
    def test_distinct_scopes_duplicates_and_receipts(self):
        first=self.mem.save(dict(kind="fact",text="Книги о саде."))["entry"]
        second=self.mem.save(dict(kind="fact",text="Книги о саде."))["entry"]
        c=self.turn("В нашей сцене мы гуляли в саду.");f=self.approve(c)
        view=self.g();self.assertEqual(view["duplicates"][0]["count"],2)
        self.assertEqual({e["kind"] for e in view["edges"]},{"exact-copy"})
        self.assertNotIn(f["memoryId"],view["duplicates"][0]["memoryIds"])
        self.mem.revoke(self.ref(first));self.assertFalse(self.g()["duplicates"])
        phrase="Я люблю кофе."
        c=self.turn(phrase);actual=self.approve(c);self.turn(phrase,c)
        node=next(i for i in self.g()["nodes"] if i["memoryId"]==actual["memoryId"])
        self.assertEqual(node["sourceCount"],2);self.assertEqual(node["sources"][0]["messageId"],actual["messageId"])
        with self.db._write() as con:con.execute("UPDATE messages SET content='Я передумал.' WHERE id=?",(node["sources"][-1]["messageId"],))
        self.assertEqual(next(n["sourceCount"] for n in self.g()["nodes"] if n["memoryId"]==actual["memoryId"]),1)
        self.assertEqual(second["memoryId"],self.mem.search("Книги о саде")["entries"][0]["memoryId"])
    def test_proposed_conflict_current_revision_and_undo(self):
        old="По замыслу Тэнмиюка предпочитает чай.";new="По замыслу Тэнмиюка теперь предпочитает кофе."
        c=self.turn(old);a=self.approve(c);other=self.turn(new)
        pending,=self.g()["conflicts"];node,=self.g()["nodes"]
        self.assertEqual((pending["current"],pending["proposed"],pending["version"],pending["sourceId"]),(old,new,1,other))
        self.assertEqual(node["version"],1);self.assertNotIn(new,node["text"])
        self.assertFalse(self.g("кофе")["conflicts"])
        self.approve(other,replace=self.ref(node));view=self.g();self.assertFalse(view["conflicts"])
        current,=view["nodes"];self.assertEqual((current["version"],current["previousVersion"]["version"],current["previousVersion"]["status"]),(2,1,"historical"))
        with self.assertRaises(ChatError):self.mem.context([self.ref(node)],confirmed=True)
        self.assertNotIn(old,current["text"])
        reopened=Database(self.root);reopened.initialize();self.assertEqual(graph(reopened),view)
        self.mem.revoke(self.ref(current));self.assertFalse(self.g()["nodes"])
    def test_pending_origin_edited_no_conflict_and_local_status_is_not_fact(self):
        q="Я люблю чай.";c=self.turn(q);self.approve(c);cid=self.turn("Я не люблю чай.")
        x,=self.g()["conflicts"]
        with self.db._write() as con:con.execute("UPDATE messages SET content='Опечатка' WHERE id=?",(x["messageId"],))
        self.assertFalse(self.g()["conflicts"])
        self.assertEqual(self.r.search_history(" ",offsetMinutes=600)["status"],"not-searched")
