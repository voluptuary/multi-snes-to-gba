"""Pure tests for restricted model transport; no model calls or saved secrets."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.port import routine_workers as workers


class WorkerTransport(TestCase):
    def test_codex_preflight_timeout_disables_only_this_route(self):
        with patch.object(workers.codex, "CLI", "codex"), patch.object(
                subprocess, "check_output", side_effect=subprocess.TimeoutExpired("codex", 20)):
            routes, reason = workers.codex.routes(None, {}, workers.CODEX)
        self.assertFalse(routes)
        self.assertIn("timed out", reason)

    def test_oauth_only_subscription(self):
        with patch.object(workers, "launch") as launch:
            for methods in ([], ["key"], ["oauth", "key"], ["oauth"]):
                auth = [{"id": "openai", "connections": [{"method": m} for m in methods]}]
                launch.side_effect = [json.dumps(auth), "openai/gpt-6-luna\n"]
                routes, _ = workers.subscription(None, {})
                self.assertEqual(routes, {workers.GPT[0]} if methods == ["oauth"] else set())

    def test_restricted_environment_retains_cli_runtime_without_secrets(self):
        with patch.object(workers, "CLI", "/opt/opencode/bin/opencode"), \
                patch.object(workers.codex, "CLI", "/opt/node/bin/codex"), \
                patch.object(workers.shutil, "which", return_value="/nvm/node/bin/node"), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "never-copy", "PATH": "/private"}):
            env = workers.environment("/tmp/home", plus=True)
        self.assertIn("/opt/opencode/bin", env["PATH"])
        self.assertIn("/opt/node/bin", env["PATH"])
        self.assertIn("/nvm/node/bin", env["PATH"])
        self.assertNotIn("/private", env["PATH"])
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertEqual(env["XDG_DATA_HOME"], str(Path.home()/".local/share"))

    def test_opencode_detects_installed_version_and_flags(self):
        outputs = iter(("opencode v2.7.0", "run options --standalone --archived"))
        with patch.object(workers, "CLI", "/tmp/opencode"), \
                patch.object(workers.subprocess, "check_output", side_effect=lambda *a, **k: next(outputs)):
            caps = workers.opencode_caps(refresh=True)
        self.assertEqual(caps, dict(cli="/tmp/opencode", version="opencode v2.7.0",
                                    standalone=True, archived=True))

    def test_run_cli_classifies_provider_errors_but_rejects_partial_answers(self):
        with TemporaryDirectory() as tmp:
            output = '{"type":"error","error":{"status":429,"message":"usage limit"}}'
            raw = workers.run_cli(Path(tmp), {}, [sys.executable, "-c", f"print({output!r})", "run"], 5)
            self.assertEqual(workers.classify(raw), ("limit", 900))
            with self.assertRaisesRegex(workers.TemporaryFailure, "worker-exit exit=9"):
                workers.run_cli(Path(tmp), {}, [sys.executable, "-c", "raise SystemExit(9)", "run"], 5)
            with self.assertRaises(workers.TemporaryFailure) as error:
                workers.run_cli(Path(tmp), {}, [sys.executable, "-c",
                    "print('network unavailable credential=private');raise SystemExit(2)", "run"], 5)
            self.assertEqual(str(error.exception), "network exit=2")
            with self.assertRaises(subprocess.TimeoutExpired):
                workers.run_cli(Path(tmp), {}, [sys.executable, "-c",
                                 "import time; time.sleep(3)", "run"], .1)
            with self.assertRaises(workers.TemporaryFailure):
                workers.run_cli(Path(tmp), {}, [sys.executable, "-c",
                                 "print('x'*2200000)", "run"], 5)
            raw = workers.run_cli(Path(tmp), {}, [sys.executable, "-c", "print('ok')"], 5)
            self.assertEqual(raw, "ok\n")

    def test_malformed_and_refusal_results_fail_closed(self):
        for line in ('{"type":"error","error":null}', 'null\n{"type":"text","part":[]}',
                     'network unreachable', 'bad gateway 502', '{"type":"error","error":{"status":503}}'):
            self.assertEqual(workers.classify(line)[0], "transient")
        self.assertEqual(workers.classify('{"type":"error","error":{"status":"429"}}'),
                         ("limit", 900))
        self.assertEqual(workers.classify('{"type":"text","part":{"text":"I cannot do that"}}')[0],
                         "refused")

    def test_codex_text_protocol_and_git_safety_flag(self):
        message = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}})
        self.assertEqual(workers.codex.classify(message+'\n{"type":"turn.completed"}'), ("answer", "OK"))
        self.assertNotEqual(workers.codex.classify(message)[0], "answer")
        self.assertIn("--skip-git-repo-check", workers.codex.command(workers.CODEX[0], "prompt"))
        self.assertEqual(workers.codex.classify(message.replace("agent_message", "command_execution"))[0],
                         "disabled")
        self.assertEqual(workers.codex.classify("usage limit; try again in 42 seconds"), ("limit", 42))
