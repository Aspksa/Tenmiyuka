"""Private, bounded delivery guidance. Fixtures are invented; no live provider."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS,context_hint,scene_intent,_user_cue
from scene_continuity import scene_hint
from persona_reply import review_reply


def pair(q,a):return [{"role":"user","content":q},{"role":"assistant","content":a}]


class SpokenDialogue(unittest.TestCase):
    def test_closed_vocabulary_slips_not_a_spelling_editor(self):
        h=pair("Сравни две версии.","Вторая короче.")
        for q in ("Ну чё там дальше-то?", "И чо дальше?", "Продалжи", "Слушай, чо думаешь?", "Погодь!"):
            if q.startswith("Слушай"):
                self.assertIn(_HINTS["opinion"],context_hint(q,h))
            elif q.startswith("Погодь"):
                self.assertEqual(scene_intent(q,h),"stop")
            else:self.assertIn(_HINTS["work"],context_hint(q,h))
        self.assertIn(_HINTS["plain_style"],context_hint("Плиз, обясни по простому."))
        for q in ("«продалжи»","Код: `продалжи`","Файл prodalji.py", "Запиши имя: Продалжи.", "Не продалжи."):
            self.assertNotIn(_HINTS["work"],context_hint(q,h))
        self.assertEqual(_user_cue("Проверь `getState()`"),"проверь")
        self.assertEqual(_user_cue("Продалжи. И потом не надо."),"продалжи. и потом не надо")

    def test_one_discussion_topic_is_not_an_authorization_or_guess(self):
        q="Ага, давай";a="Хочешь поговорить про музыку?"
        h=pair("Есть идея?",a)
        self.assertIn(_HINTS["single_topic"],context_hint(q,h))
        self.assertNotIn("музыку",context_hint(q,h));self.assertNotIn(_HINTS["single_topic"],context_hint(q,h,resumed=True))
        for a in ("Хочешь поговорить про музыку или книги?","Обсудим музыку? Или книги?",
                  "1) Музыка. 2) Книги.","В каком порядке? Какую тему выбрать?","Какой заголовок тебе подходит?"):
            self.assertIn(_HINTS["unclear"],context_hint(q,pair("Сравни варианты.",a)))
        for a in ("Хочешь отправить деньги?","Он сказал: «Хочешь поговорить про музыку?»","Хочешь поговорить про книги и музыку?"):
            self.assertNotIn(_HINTS["single_topic"],context_hint(q,pair("Есть идея?",a)))
        self.assertNotIn(_HINTS["single_topic"],context_hint(q,h[:-1]))
        self.assertNotIn(_HINTS["single_topic"],context_hint("«нет» да",h))

    def test_natural_topic_switch_resets_actual_scene_before_next_turn(self):
        h=pair("В нашей сцене мы в саду.","Стою у фонтана.")
        for q in ("Щас по делу: глянь на вывод.", "Ладно, другой вопрос: проверь отчёт.",
                  "Давай о другом: как дела?"):
            self.assertEqual(scene_intent(q,h),"stop")
            self.assertIn(_HINTS["switch"],context_hint(q,h))
            self.assertNotIn(_HINTS["scene"],context_hint(q,h));self.assertFalse(scene_hint(q,h))
            after=h+pair(q,"Вот ответ.")
            self.assertNotIn(_HINTS["scene"],context_hint("Ну чё дальше?",after))
            self.assertFalse(scene_hint("Ну чё дальше?",after))
        self.assertIn(_HINTS["work"],context_hint("Щас по делу: глянь на вывод.",h))
        self.assertNotIn(_HINTS["switch"],context_hint("Она сказала: «другой вопрос».",h))

    def test_disagreement_and_conflicting_recommendations_have_actual_sources(self):
        q="Какой цвет выбрать для обложки?"
        a="Я бы выбрала синий, а не белый."
        b="Я бы выбрала белый, а не синий."
        ask="Но ты же говорила наоборот, почему?"
        h=pair(q,a)+pair(q,b)
        self.assertIn(_HINTS["opposite_positions"],context_hint(ask,h))
        self.assertNotIn("синий",context_hint(ask,h))
        for h2 in ([],pair(q,a)+pair("А для шрифта?",b),pair(q,a)+pair(q,a),pair(q,"Она сказала: «"+a+"»")+pair(q,b),
                   pair("Что выбрать?",a)+pair("Что выбрать?",b)):
            self.assertNotIn(_HINTS["opposite_positions"],context_hint(ask,h2))
        self.assertNotIn(_HINTS["opposite_positions"],context_hint(ask,h,resumed=True))
        self.assertIn(_HINTS["specific_objection"],context_hint("Я считаю, обложке нужен только текст. Приведи контраргумент."))
        self.assertIn(_HINTS["specific_objection"],context_hint("Приведи один контраргумент.",pair("Я думаю, лучше оставить узкую строку.","Это понятно.")))
        self.assertIn(_HINTS["missing_thesis"],context_hint("Приведи один контраргумент."))
        self.assertNotIn(_HINTS["specific_objection"],context_hint("Он сказал: «Приведи один контраргумент»."))

    def test_repeat_only_known_boilerplate_and_omit_repeated_invitation(self):
        failure="Я не могу физически протянуть руку, у меня нет физического тела."
        q="Дай руку";first=review_reply(q,failure)
        second=review_reply(q,failure,pair(q,first))
        self.assertNotEqual(first,second)
        self.assertEqual(review_reply(q,failure,pair(q,second)),first)
        self.assertEqual(review_reply(q,"Не сейчас, хозяин.",pair(q,first)),"Не сейчас, хозяин.")
        h=pair("Хорошая новость: сдал экзамен.","Здорово! Хочешь, расскажу подробнее?")+pair("Еще одна новость","Поняла. Если хочешь, могу привести пример.")
        self.assertIn(_HINTS["no_offer_loop"],context_hint("Спасибо, лисичка.",h))
        self.assertNotIn(_HINTS["no_offer_loop"],context_hint("Проверь код.",h))
        self.assertNotIn(_HINTS["no_offer_loop"],context_hint("Спасибо, лисичка.",h,resumed=True))


class RawInputHttp(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_normalization_is_never_used_for_history_cloud_or_execution(self):
        self.api("connect",key=test_chat.KEY)
        q="Ну чё там дальше-то?"
        cid=self.db.append_turn("","Сравни версии.","Вторая короче.","test/model")
        with patch("cloudru.complete",return_value="Покажу одно отличие.") as provider:
            answer=self.api("send",id=cid,text=q,model="test/model",confirmed=True,requestId=str(uuid4()))
            self.assertEqual(provider.call_count,1)
            sent=provider.call_args.args[-1]
            self.assertIn(_HINTS["work"],sent[0]["content"])
            self.assertEqual(sent[-1],{"role":"user","content":q})
            self.assertEqual(self.api("history",id=answer["id"])["messages"][-2]["content"],q)
            self.assertNotIn(test_chat.KEY,json.dumps(sent,ensure_ascii=False))


if __name__=="__main__":unittest.main()
