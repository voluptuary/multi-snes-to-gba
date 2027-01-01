import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.port import handoff


class HandoffTests(unittest.TestCase):
    def _write(self, text: str) -> Path:
        path = Path(self.dir.name) / "HANDOFF.md"
        path.write_text(text, encoding="utf-8")
        return path

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_idle_handoff_does_not_run_worker(self):
        path = self._write("# Manual handoff\n\n**Status:** IDLE\n**Target Agent:** astra\n")
        runner = mock.Mock()
        code = handoff.run_handoff(path=path, runner=runner)
        self.assertEqual(code, 1)
        runner.assert_not_called()

    def test_unknown_agent_is_refused(self):
        path = self._write("**Status:** PENDING\n**Target Agent:** astra\n")
        runner = mock.Mock()
        code = handoff.run_handoff(path=path, runner=runner)
        self.assertEqual(code, 1)
        runner.assert_not_called()

    def test_valid_agent_runs_once(self):
        path = self._write("**Status:** PENDING\n**Target Agent:** deepseek\n")
        runner = mock.Mock(return_value=subprocess.CompletedProcess(args=[], returncode=0))
        code = handoff.run_handoff(path=path, timeout=123, runner=runner)
        self.assertEqual(code, 0)
        runner.assert_any_call(
            ["opencode", "run", "--agent", "deepseek", "Finish your tasks."],
            cwd=handoff.ROOT,
            timeout=123,
        )

        self.assertEqual(runner.call_count, 6)
        self.assertEqual(runner.call_args.args[0], ["make", "collection-check"])
        self.assertEqual(handoff.run_handoff(path=path, runner=runner), 1)
        self.assertEqual(runner.call_count, 6)

    def test_timeout_is_reported(self):
        path = self._write("**Status:** PENDING\n**Target Agent:** iceman\n")
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired(cmd=["opencode"], timeout=5))
        code = handoff.run_handoff(path=path, timeout=5, runner=runner)
        self.assertEqual(code, 124)
        runner.assert_called_once()


if __name__ == "__main__":
    unittest.main()
