from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

PROJECT = Path(__file__).resolve().parents[1]
sys.path.append(str(PROJECT))
import cloudru
import main
import storage
from chat import Chat

KEY = "dummy-secret-not-real"
CATALOG = {"data": [
    {"id": "test/model", "metadata": {"is_billable": False, "endpoints": [{"path": "/v1/chat/completions"}]}},
    {"id": "test/other", "metadata": {"is_billable": True}},
    {"id": "test/embedding", "metadata": {"endpoints": [{"path": "/v1/embeddings"}]}},
]}


class ChatTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = storage.Database(self.root)
        self.db.initialize()
        shutil.copytree(PROJECT / "web", self.root / "web")
        (self.root / "README.md").write_text("Example Project", "utf-8")
        for change in (patch.object(main, "ROOT", self.root), patch.object(main, "DB", self.db),
                       patch.dict(os.environ, {"TENMIYUKA_OFFLINE": "0"})):
            change.start()
            self.addCleanup(change.stop)
        self.calls = []
        def fake(key, payload=None, *, stream_emit=None):
            if key != KEY:
                raise cloudru.ChatError("Неверный ключ", 502)
            if payload is None:
                return CATALOG
            self.calls.append(payload)
            if stream_emit is not None:
                self.assertIs(payload.get("stream"), True)
                stream_emit("Тестовый ")
                stream_emit("ответ")
                return "Тестовый ответ"
            return {"choices": [{"finish_reason":"stop","message": {"content": "Тестовый ответ"}}]}
        mock = patch.object(cloudru, "request", side_effect=fake)
        mock.start()
        self.addCleanup(mock.stop)
        self.server = main.create_server()
        thread = threading.Thread(target=self.server.serve_forever, args=(.03,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = build_opener(ProxyHandler({}))

    def api(self, action, origin=None, **data):
        request = Request(self.url + "/api/" + action, json.dumps(data).encode(), {
            "Content-Type": "application/json", "Origin": origin or self.url,
            "X-Tenmiyuka": self.server.instance})
        with self.opener.open(request, timeout=5) as response:
            result = json.load(response)
            self.assertNotIn(KEY, json.dumps(result))
            return result

    def test_api_round_trip(self):
        data = self.api("connect", key=KEY)
        self.assertEqual(len(data["models"]), 2)
        self.assertEqual(data["key"], "session")
        self.api("select", model="test/other")
        self.assertEqual(self.api("models")["selected"], "test/other")
        request = {"model": "test/other", "text": "Расскажи о проекте", "confirmed": True}
        result = self.api("send", **request, project=True, files=["README.md"])
        self.assertIn("Example Project", self.calls[0]["messages"][-1]["content"])
        self.assertIn("Состояние Tenmiyuka", self.calls[0]["messages"][-1]["content"])
        cid = result["id"]
        self.api("send", id=cid, **request)
        self.assertEqual(len(self.calls[1]["messages"]), 4)
        self.assertNotIn("Example Project", json.dumps(self.calls[1]))
        self.assertEqual(len(self.api("history", id=cid)["messages"]), 4)
        copy = storage.Database(self.root)
        copy.initialize()
        self.assertEqual(copy.messages(cid)[-1]["content"], "Тестовый ответ")
        self.assertNotIn(KEY.encode(), copy.path.read_bytes())
        self.api("forget")
        self.assertEqual(self.api("state")["key"], "none")
        self.api("delete", id=cid)
        self.assertEqual(copy.conversations(), [])
        with closing(sqlite3.connect(copy.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)

    def test_safeguards(self):
        self.api("connect", key=KEY)
        for action, data in [
            ("connect", {"origin": "https://example.org", "key": KEY}),
            ("connect", {"key": "bad"}),
            ("send", {"model": "test/model", "text": "test"}),
            ("send", {"model": "test/model", "text": KEY, "confirmed": True}),
            ("send", {"model": "test/model", "text": "test", "confirmed": True, "files":["../data/cloudru.dpapi"]}),
            ("send", {"model": "unknown", "text": "test", "confirmed": True}),
        ]:
            with self.assertRaises(HTTPError) as err:
                self.api(action, **data)
            err.exception.close()
        self.assertFalse(self.calls)
        self.assertFalse(self.db.conversations())
        self.assertEqual(len(self.api("models")["models"]), 2)
        for route in ["data/cloudru.dpapi", "data/tenmiyuka.sqlite3", "main.py"]:
            with self.assertRaises(HTTPError) as error:
                self.opener.open(self.url + "/" + route)
            error.exception.close()

    def test_safe_and_offline(self):
        for safe in [True, False]:
            service = Chat(self.root, self.db, safe, lambda: {})
            service.offline = not safe
            for action in ["models", "connect", "send"]:
                with self.assertRaises(cloudru.ChatError):
                    service.handle(action, {"key": KEY})
            self.assertEqual(service.handle("state", {})["chats"], [])

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI required")
    def test_windows_key_restart(self):
        self.api("connect", key=KEY, remember=True)
        keys = cloudru.KeyStore(self.root)
        self.assertNotIn(KEY.encode(), keys.path.read_bytes())
        self.assertEqual(keys.get(), KEY)
        keys.forget()
        self.assertFalse(keys.path.exists())

    def test_old_schema(self):
        root = self.root / "v1"
        db = storage.Database(root)
        db.path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(db.path)) as conn:
            for sql in storage.MIGRATIONS[0]:
                conn.execute(sql)
            conn.execute("PRAGMA user_version=1")
            conn.execute(f"PRAGMA application_id={storage.APP_ID}")
            conn.execute("UPDATE app_state SET launches=13")
            conn.commit()
        db.initialize()
        self.assertEqual(db.status()["launches"], 13)
        self.assertEqual(db.status()["schema"], storage.VERSION)
        self.assertEqual(db.conversations(), [])
        self.assertEqual(len(list((db.path.parent / "backups").glob("*.sqlite3"))), 1)

    @unittest.skipUnless(os.name == "nt" and os.getenv("GITHUB_ACTIONS"), "Headless Windows CI")
    def test_windows_browser(self):
        browser = shutil.which("chrome") or shutil.which("msedge")
        if not browser:
            browser = next((str(Path(os.environ[folder]) / exe)
                for folder in ("ProgramFiles", "ProgramFiles(x86)")
                for exe in ("Google/Chrome/Application/chrome.exe","Microsoft/Edge/Application/msedge.exe")
                if (Path(os.environ[folder]) / exe).is_file()), None)
        if not browser:
            self.skipTest("Browser missing")
        # Use a private, disposable copy. The cloud endpoint remains mocked.
        with (self.root / "web/chat.js").open("a", encoding="utf-8") as script:
            script.write("""
window.confirm = () => true;
const probe = setInterval(() => {
 if (!state || busy) return;
 if (!connected) {
   $('key').value='dummy-secret-not-real';
   $('remember').checked=false;
   controls();
   $('keys').requestSubmit();
 } else if (!current) {
   $('text').value='Проверка';
   controls();
   $('sendForm').requestSubmit();
 } else if ($('messages').textContent.includes('Тестовый ответ')) {
   document.title='CHAT_TEST_OK';
   clearInterval(probe);
 }
},150);
""")
        result = subprocess.run([browser, "--headless", "--disable-gpu", "--no-first-run",
            "--disable-background-networking", "--no-default-browser-check",
            "--user-data-dir=" + str(self.root / "browser"), "--virtual-time-budget=5000",
            "--dump-dom", self.url + "/"], capture_output=True, timeout=50)
        self.assertIn(b"<title>CHAT_TEST_OK</title>", result.stdout[:1000])
        self.assertEqual(len(self.calls), 1)
