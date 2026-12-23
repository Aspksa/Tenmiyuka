"""Cloud stream parsing + real loopback provider/app HTTP. No external traffic or credentials."""
import concurrent.futures
from contextlib import contextmanager
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import cloudru
import test_chat as fixture

_REAL_REQUEST = cloudru.request
KEY = fixture.KEY


def event(obj):
    s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return ("data: " + s + "\r\n\r\n").encode()


def delta(text=None, *, finish=None, **extra):
    d = dict(extra)
    if text is not None:
        d["content"] = text
    return event({"choices": [{"index": 0, "delta": d, "finish_reason": finish}]})


class Source(io.BytesIO):
    def __init__(self, data, mime, width=9):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = mime
        self.width = width

    def read1(self, size):
        return self.read(min(size, self.width))


def read(raw, key=KEY, mime="text/event-stream; charset=utf-8", width=9):
    chunks = []
    final = cloudru._stream_answer(key, Source(raw, mime, width), chunks.append, time.monotonic()+3)
    return final, chunks


class ParserTests(unittest.TestCase):
    def test_fragmented_utf8_crlf_public_only_and_secret_prefix(self):
        raw = (b": heartbeat\r\n\r\n" + delta("Звезда <th", reasoning_content="NOT_PUBLIC")
               + delta("ink>NOT_PUBLIC<analysis>nested</analysis></thi") + delta("nk>тут ")
               + delta(KEY[:6]) + delta(KEY[6:]+"!") + delta(KEY[:8], finish="stop")
               + event({"choices": [], "usage": {"x": 1}}) + event("[DONE]"))
        final, emissions = read(raw, width=1)
        self.assertEqual(final, "Звезда тут [ключ скрыт]![ключ скрыт]")
        self.assertEqual("".join(emissions), "Звезда тут [ключ скрыт]!")
        for i in range(len(emissions)):
            partial = "".join(emissions[:i+1])
            for denied in (KEY[:6], "NOT_PUBLIC", "nested", "<th"):
                self.assertNotIn(denied, partial)

    def test_unsupported_or_malformed_reasoning_never_exposes_body(self):
        for pieces in (("<thi","nk role=x>SECRET</think>"),("<ANAL", "YSIS   >SECRET"),
                       ("<reasoning>SECRET",),("<ana",)):
            emissions=[]
            raw=delta("Отвечаю.")+b"".join(delta(x) for x in pieces)+event("[DONE]")
            with self.assertRaises(ValueError):
                cloudru._stream_answer(KEY, Source(raw,"text/event-stream"),emissions.append,time.monotonic()+3)
            self.assertEqual("".join(emissions),"Отвечаю.")

    def test_only_terminal_text_succeeds(self):
        for end in (event("[DONE]"), delta(finish="stop")):
            self.assertEqual(read(delta("Ок") + end)[0], "Ок")
        for raw in (delta("обрыв"), delta("обрыв")+b"data: cut", delta("...")+event({"error":{"message":"secret"}}),
                    delta("обрыв", finish="length")+event("[DONE]"), event("[DONE]"),
                    delta("только <think>секрет")+event("[DONE]"),
                    delta(reasoning_content="без ответа", finish="stop"), delta("текст",finish="tool_calls"),
                    delta("готово",finish="stop")+delta("двойной конец")+event("[DONE]")):
            with self.subTest(raw=raw):
                with self.assertRaises((ValueError, KeyError)):
                    read(raw)
        with patch.object(cloudru, "_MAX_TEXT", 4), self.assertRaises(ValueError):
            read(delta("слишком много") + event("[DONE]"))
        with patch.object(cloudru, "_MAX_WIRE", 8), self.assertRaises(ValueError):
            read(delta("много"))
        with self.assertRaises(TimeoutError):
            cloudru._stream_answer(KEY, Source(delta("нет"), "text/event-stream"), self.fail, 0)
        with patch.object(cloudru, "_MAX_EVENT", 8), self.assertRaises(ValueError):
            read(b"data: "+b"a"*10)

    def test_key_with_overlapping_prefix_and_json_same_response(self):
        key="ababac"
        for text in ("ababa", "aababac", "ababababac!", "zababacababac", "!!!!"):
            expected = text.replace(key, "[ключ скрыт]")
            self.assertEqual(read(b"".join(delta(c) for c in text)+event("[DONE]"), key)[0], expected)
        for finish in ("length", None, "stop"):
            data = json.dumps({"choices":[{"message":{"content":"<think>private</think>Ок"+KEY,"reasoning_content":"private"},"finish_reason":finish}]}).encode()
            if finish == "stop":
                self.assertEqual(read(data, mime="application/json"), ("Ок[ключ скрыт]", []))
            else:
                with self.assertRaises(ValueError):
                    read(data, mime="application/json")


class HTTPProgressTests(unittest.TestCase):
    setUp = fixture.ChatTests.setUp
    api = fixture.ChatTests.api

    @contextmanager
    def provider(self, first, last):
        self.api("connect",key=KEY)
        gate, entered, calls = threading.Event(),threading.Event(),[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(h):
                calls.append((h.path,json.loads(h.rfile.read(int(h.headers["Content-Length"])))))
                h.send_response(200)
                h.send_header("Content-Type","text/event-stream")
                h.end_headers()
                h.wfile.write(first); h.wfile.flush(); entered.set()
                if gate.wait(5):
                    h.wfile.write(last); h.wfile.flush()
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True); thread.start()
        try:
            with patch.object(cloudru,"request",_REAL_REQUEST), patch.object(cloudru,"_API_BASE",f"http://127.0.0.1:{server.server_port}/v1/"):
                yield gate,entered,calls
        finally:
            gate.set()
            server.shutdown(); server.server_close(); thread.join(2)

    def reject(self, code, action, **data):
        with self.assertRaises(HTTPError) as err:
            self.api(action,**data)
        self.assertEqual(err.exception.code,code)
        err.exception.close()

    def test_provisional_scope_final_correction_and_one_network_call(self):
        rid=str(uuid4())
        body=dict(requestId=rid,text="Кто ты?",model="test/model",confirmed=True,stream=True)
        start=delta("Я помощница проекта. "+KEY[:7], reasoning_content="PRIVATE")
        with self.provider(start,delta(KEY[7:])+delta(finish="stop")+event("[DONE]")) as (gate,entered,calls), concurrent.futures.ThreadPoolExecutor(1) as pool:
            self.assertTrue(self.api("state")["streaming"])
            send=pool.submit(self.api,"send",**body)
            try:
                self.assertTrue(entered.wait(3))
                for _ in range(100):
                    info=self.api("request-progress",requestId=rid)
                    if "text" in info: break
                    time.sleep(.01)
                self.assertEqual(info,{"status":"pending","text":"Я помощница проекта. "})
                self.assertEqual(self.api("request-progress",requestId=str(uuid4())),{"status":"not_found"})
                self.assertEqual(self.api("request-status",requestId=rid),{"status":"pending"})
                self.assertEqual(self.db.conversations(),[])
                self.reject(409,"send",**body)
            finally: gate.set()
            final=send.result(timeout=3)
            self.assertIn("Я Тэнмиюка",final["answer"])
            self.assertEqual(self.api("send",**body),final)
            self.assertEqual(self.api("request-status",requestId=rid)["result"],final)
            self.assertEqual(self.api("request-progress",requestId=rid),{"status":"complete"})
            self.assertEqual(self.api("history",id=final["id"])["messages"][-1]["content"],final["answer"])
            self.api("delete",id=final["id"])
            self.assertEqual(self.api("request-progress",requestId=rid),{"status":"deleted"})
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0][0],"/v1/chat/completions")
            self.assertIs(calls[0][1]["stream"],True)

    def test_truncation_not_saved_no_retry_preflight_requires_uuid_and_consent(self):
        rid=str(uuid4())
        b=dict(text="Вопрос",model="test/model",stream=True,confirmed=True)
        with self.provider(delta("Частично"),delta(finish="length")+event("[DONE]")) as (gate,entered,calls):
            self.reject(400,"send",**b)
            self.reject(400,"send",requestId=rid,**dict(b,stream=1))
            self.reject(403,"send",requestId=rid,**dict(b,confirmed=False))
            self.assertFalse(calls)
            gate.set()
            self.reject(502,"send",requestId=rid,**b)
            self.assertEqual(self.api("request-progress",requestId=rid),{"status":"unknown"})
            self.reject(409,"send",requestId=rid,**b)
            self.assertEqual(self.db.conversations(),[])
            self.assertEqual(len(calls),1)


if __name__=="__main__":
    unittest.main()
