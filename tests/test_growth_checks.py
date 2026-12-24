"""Offline diagnostic contract; synthetic dialogues, no private DB or model."""
import json
import unittest
from unittest.mock import patch

import growth_checks as diagnostics


class GrowthChecksTests(unittest.TestCase):
    def test_isolated_repeatable_report_and_stable_keys(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("Unexpected external dependency")
        with patch("sqlite3.connect", side_effect=forbidden) as sql, \
             patch("socket.socket", side_effect=forbidden) as net, \
             patch("cloudru.complete", side_effect=forbidden) as model, \
             patch("cloudru.KeyStore.get", side_effect=forbidden) as key:
            first = diagnostics.growth_checks()
            self.assertEqual(first, json.loads(json.dumps(first, ensure_ascii=False)))
            self.assertEqual(first["scope"], "local_fixtures")
            self.assertIs(first["modelEvaluated"], False)
            rows = first["checks"]
            keys = {row["key"] for row in rows}
            self.assertEqual(keys, {"scene","switch","canon","correction","reference","initiative","compare","update","consequence","plan-transfer","paraphrase","missing-link","archive-scope","memory-dates","memory-conflict","constraints","three-rules","dependency-plan","long-goal","wisdom-strategy","wisdom-counterexample","wisdom-priority","wisdom-dialogue","source"})
            self.assertEqual(len(keys), first["total"])
            self.assertEqual(first["passedCount"], len(rows), [r for r in rows if not r["passed"]])
            self.assertTrue(all(r["label"] and r["detail"] and r["passed"] is True for r in rows))
            rows[0]["label"] = "mutated"
            self.assertNotEqual(first, diagnostics.growth_checks())
            for spy in (sql, net, model, key):
                spy.assert_not_called()

    def test_wrong_output_does_not_count_as_pass(self):
        with patch.object(diagnostics, "review_reply", side_effect=lambda q, a: a):
            report = diagnostics.growth_checks()
        failed = [r for r in report["checks"] if not r["passed"]]
        self.assertEqual([r["key"] for r in failed], ["canon"])
        self.assertIn("не подтверждено", failed[0]["detail"])
        self.assertEqual(report["passedCount"], report["total"] - 1)

    def test_failed_runtime_does_not_expose_exception_or_abort_siblings(self):
        with patch.object(diagnostics, "decision_fields", side_effect=ValueError("SENSITIVE_FIXTURE_SENTINEL")):
            report = diagnostics.growth_checks()
        self.assertNotIn("SENSITIVE_FIXTURE_SENTINEL", json.dumps(report))
        self.assertEqual([row["key"] for row in report["checks"] if not row["passed"]], ["source"])
        self.assertIn("ошибкой", report["checks"][-1]["detail"])
        self.assertEqual(report["passedCount"], report["total"] - 1)
