"""Loopback HTTP tests of locally recoverable generations (no real Cloud.ru calls)."""
import concurrent.futures
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat as fixture
import cloudru
from chat import Chat


class DurableRequests(unittest.TestCase):
    setUp = fixture.ChatTests.setUp
    api = fixture.ChatTests.api

    def request(self):
        self.api("connect", key=fixture.KEY)
        return {"requestId": str(uuid4()), "text": "Рассказ", "model": "test/model", "confirmed": True}

    def check_rejected(self, status_code, action, **data):
        with self.assertRaises(HTTPError) as error:
            self.api(action, **data)
        self.assertEqual(error.exception.code, status_code)
        error.exception.close()

    def test_lost_reply_has_one_cloud_call_and_recoverable_exact_answer(self):
        send = self.request()
        rid = send["requestId"]
        first = self.api("send", **send)
        self.assertEqual(self.api("request-status", requestId=rid), {"status": "complete", "result": first})
        self.assertEqual(self.api("send", **send), first)
        reopened = Chat(self.root, self.db, safe=True, health=lambda: {})
        reopened.offline = True
        self.assertEqual(reopened.handle("send", send), first)
        self.assertEqual(reopened.handle("request-status", {"requestId": rid})["result"], first)
        self.check_rejected(409, "send", **dict(send, text="Другой текст"))
        self.check_rejected(409, "send", **dict(send, files=["README.md"]))
        self.check_rejected(409, "send", **dict(send, model="test/other"))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.api("history", id=first["id"])["messages"]), 2)
        self.api("delete", id=first["id"])
        self.assertEqual(self.api("request-status", requestId=rid), {"status": "deleted"})
        self.check_rejected(409, "send", **send)
        self.assertEqual(len(self.calls), 1)

    def test_two_overlapping_requests_invoke_model_once(self):
        send = self.request()
        started = threading.Event()
        release = threading.Event()
        def fake(*args):
            started.set()
            if not release.wait(5):
                raise AssertionError("timed out waiting for duplicate")
            return "Готово"
        with patch.object(cloudru, "complete", side_effect=fake) as provider, concurrent.futures.ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.api, "send", **send)
            try:
                self.assertTrue(started.wait(3))
                self.assertEqual(self.api("request-status", requestId=send["requestId"]), {"status": "pending"})
                self.check_rejected(409, "send", **send)
            finally:
                release.set()
            self.assertEqual(future.result(timeout=3)["answer"], "Готово")
            self.assertEqual(provider.call_count, 1)

    def test_unresolved_request_is_never_reissued_after_restart(self):
        send = self.request()
        rid = Chat.request_id(send)
        self.assertTrue(self.db.reserve_request(rid, Chat.fingerprint(send), "dead-process"))
        self.assertEqual(self.api("request-status", requestId=rid), {"status": "unknown"})
        self.check_rejected(409, "send", **send)
        self.assertFalse(self.calls)
        self.assertEqual(self.db.conversations(), [])

    def test_provider_timeout_or_storage_failure_never_retried(self):
        send = self.request()
        with patch.object(cloudru, "complete", side_effect=cloudru.ChatError("Таймаут", 504)) as provider:
            self.check_rejected(504, "send", **send)
            self.check_rejected(409, "send", **send)
            self.assertEqual(provider.call_count, 1)
        self.assertEqual(self.api("request-status", requestId=send["requestId"])["status"], "unknown")
        send["requestId"] = str(uuid4())
        # Abort the success transaction after messages have been inserted.
        with self.db._write() as db:
            db.execute("""CREATE TRIGGER fail_completion BEFORE UPDATE OF status ON chat_requests
                WHEN NEW.status='complete' BEGIN SELECT RAISE(ABORT,'no space'); END""")
        self.check_rejected(503, "send", **send)
        self.check_rejected(409, "send", **send)
        self.assertEqual(self.api("request-status", requestId=send["requestId"]), {"status": "unknown"})
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.db.conversations())

    def test_preflight_invalid_ids_and_validation(self):
        send = self.request()
        self.assertTrue(self.api("state")["storageId"])
        for rid in (None, {}, "", "bad", "ab" * 17):
            self.check_rejected(400, "send", **dict(send, requestId=rid))
            self.check_rejected(400, "request-status", requestId=rid)
        self.check_rejected(403, "send", **dict(send, confirmed=False))
        self.assertEqual(self.api("request-status", requestId=send["requestId"]), {"status": "not_found"})
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
