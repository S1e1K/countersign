"""Do stable work now. Release unstarted work only on explicit confirmation."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import changes
import clients
import cs
import test_workflow
from test_workflow import body, reply
import vault


class Confirm(unittest.TestCase):
    build = test_workflow.Workspace.build

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        self.build()
        self.at = changes.revision(self.s)
        (self.data / "sales.txt").write_text("latest approved quantity 17", encoding="utf8")

    def confirm(self, *args):
        opts = cs.parser().parse_args(
            ["refresh", str(self.d), "--contract", self.at, "--sources", str(self.data), *args]
        )
        return cs.execute(opts)

    def fake(self, view, *args):
        self.assertEqual(view["sources"], {"sales.txt": "latest approved quantity 17"})
        return reply(view, {"sales.json": body()}), {"tokens": 100}

    def test_confirmation_starts_only_the_waiting_job(self):
        with vault.transaction(self.d) as (_, s):
            first = vault.issue(s, ["lead"], "manual")["lead"]
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=self.fake) as client,
        ):
            result, code = self.confirm("--client", "north=codex")
            client.assert_called_once()
        self.assertEqual(code, 0)
        self.assertEqual(result["phase"], "working")
        self.assertEqual(result["delta"]["revoked"], [])
        self.assertEqual(result["delta"]["changed"], ["sales.json"])
        self.assertEqual(result["usage"]["calls"], 2)
        with vault.transaction(self.d) as (d, s):
            vault.receive(d, s, "lead", reply(first, {"stock.json": body()}), {"tokens": 200})
            self.assertEqual(vault.meter(s)["tokens"], 300)
            self.assertEqual(s["reviews"]["join:stock-count"]["status"], "pass")
            self.assertIsNone(s["accepted"])

    def test_unconfirmed_refresh_never_sends_work(self):
        with patch.object(clients, "login") as login:
            result, code = self.confirm()
            self.assertEqual(code, 0)
            self.assertEqual(result["usage"]["calls"], 0)
            login.assert_not_called()

    def test_previously_issued_or_expired_does_not_receive_an_automatic_retry(self):
        with vault.transaction(self.d) as (_, s):
            vault.issue(s, ["north"], "manual")
        with patch.object(clients, "login") as login:
            with self.assertRaisesRegex(ValueError, "untouched"):
                self.confirm("--client", "north=codex")
            with vault.transaction(self.d) as (_, s):
                vault.expire(s, "north")
            with self.assertRaisesRegex(ValueError, "untouched"):
                self.confirm("--client", "north=codex")
            login.assert_not_called()

    def test_no_implicit_replacement_if_the_confirmation_changes_during_login(self):
        def alter(_provider):
            (self.data / "sales.txt").write_text("correction at login", encoding="utf8")
            with vault.transaction(self.d) as (d, s):
                changes.replace_inputs(d, s, self.data, at=changes.revision(s))
            return {}

        with (
            patch.object(clients, "login", side_effect=alter),
            patch.object(clients, "perform") as real,
        ):
            result, code = self.confirm("--client", "north=codex")
            self.assertEqual(code, 2)
            self.assertIn("changed", result["error"])
            real.assert_not_called()
        with vault.transaction(self.d, False) as (_, s):
            self.assertFalse(s["metrics"])
            self.assertIn("correction", s["scope"]["evidence"]["sales.txt"])

    def test_wrong_contract_and_unknown_recipient_block_before_login(self):
        with patch.object(clients, "login") as login:
            with self.assertRaises(ValueError):
                self.confirm("--client", "unknown=codex")
            self.at = "expired"
            with self.assertRaisesRegex(ValueError, "Contract changed"):
                self.confirm("--client", "north=codex")
            login.assert_not_called()


if __name__ == "__main__":
    unittest.main()
