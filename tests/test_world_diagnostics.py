from unittest import TestCase
from unittest.mock import patch
from cloudru import ChatError
import world_diagnostics as wd
import world_research as wr
import test_chat

class Diagnostic(TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):
        test_chat.ChatTests.setUp(self)
    def test_exact_consent_no_network_before_preview_or_repeat(self):
        with patch.object(wd,"_probe",side_effect=lambda s,k: dict(id=s["id"],status="ok")) as p:
            a=self.api("world-diagnostic-preview")
            self.assertFalse(p.called)
            self.assertGreaterEqual(len(a["steps"]),10)
            from urllib.error import HTTPError
            with self.assertRaises(HTTPError) as err:self.api("world-diagnostic-run",diagnosticId=a["diagnosticId"],confirmed=False)
            err.exception.close();self.assertFalse(p.called)
            r=self.api("world-diagnostic-run",diagnosticId=a["diagnosticId"],confirmed=True)
            self.assertEqual(len(r["checks"]),len(a["steps"]));self.assertEqual(p.call_count,len(a["steps"]))
            with self.assertRaises(HTTPError) as err:self.api("world-diagnostic-run",diagnosticId=a["diagnosticId"],confirmed=True)
            err.exception.close();self.assertEqual(p.call_count,len(a["steps"]))
    def test_actual_probes_and_error(self):
        w=wr.WorldResearch(self.db); steps=wd._steps(w,None)
        wiki=steps[0]
        with patch.object(wr,"_fetch_json",return_value={"query":{"pages":[]}}) as get:
            self.assertEqual(wd._probe(wiki,None)["status"],"ok")
            get.assert_called_once_with(wiki["url"],wiki["parameters"])
        with patch.object(wr,"_fetch_json",return_value={"unexpected":True}):
            self.assertEqual(wd._probe(wiki,None)["status"],"failed")
        with patch.object(wd,"_searx_connection") as cf,patch.object(wr,"_fetch_json") as jf:
            r=wd._probe(dict(id="searxng",label="SearXNG",url="http://127.0.0.1:8080/search"),None)
            self.assertEqual(r["status"],"connection-only");cf.assert_called_once();jf.assert_not_called()
    def test_offline_gate_and_config_invalidation(self):
        w=wr.WorldResearch(self.db)
        with self.assertRaises(ChatError):wd.handle(w,"world-diagnostic-preview",{},offline=True)
        a=wd.handle(w,"world-diagnostic-preview",{})
        w.handle("world-settings",dict(provider="searxng",endpoint="http://127.0.0.1:8080/search",confirmed=True))
        with patch.object(wd,"_probe") as p:
            with self.assertRaises(ChatError):wd.handle(w,"world-diagnostic-run",dict(diagnosticId=a["diagnosticId"],confirmed=True))
            self.assertFalse(p.called)
