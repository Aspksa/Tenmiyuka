from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import threading
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

SPEC = importlib.util.spec_from_file_location("tenmiyuka_main", Path(__file__).resolve().parents[1] / "main.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)


class ServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = app.Database(Path(folder.name))
        db.initialize()
        db.set_setting("test", "private-value")
        change = patch.object(app, "DB", db)
        change.start()
        self.addCleanup(change.stop)

    def test_runtime(self):
        app.check_runtime()

    def test_free_port(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            with app.create_server(occupied.getsockname()[1]) as server:
                self.assertNotEqual(server.server_port, occupied.getsockname()[1])
                self.assertEqual(server.server_address[0], "127.0.0.1")

    def test_health_page_and_browser_readiness(self):
        with app.create_server() as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(url + "health", timeout=5) as response:
                    health = json.load(response)
                self.assertEqual(health["status"], "ready")
                self.assertEqual(health["database"]["status"], "ready")
                self.assertNotIn("private-value", json.dumps(health))
                self.assertEqual(health["instance"], server.instance)
                with opener.open(url, timeout=5) as response:
                    self.assertIn(b"Tenmiyuka", response.read())
                with patch.object(app.webbrowser, "open", return_value=True) as browser:
                    app.open_when_ready(url, server.instance)
                    browser.assert_called_once_with(url, new=2)
            finally:
                server.shutdown()
                thread.join(timeout=3)


if __name__ == "__main__":
    # The Windows workflow runs this file directly. Include database tests too.
    from test_storage import DatabaseTests
    from test_chat import ChatTests
    unittest.main()
