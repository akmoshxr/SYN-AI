import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from syn.jobs import history, launch, result_path, state_of


class SavedJobs(unittest.TestCase):
    def test_reload_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            payload = "R-1: Минимальная сумма перевода — 50 KZT.".encode()
            entry = launch("example.md", payload, True, output)
            with patch("syn.jobs.run", side_effect=AssertionError("unexpected audit")):
                self.assertEqual(entry, launch("example.md", payload, True, output))
            self.assertEqual(history(output), [entry])
            self.assertTrue(result_path(entry).with_suffix(".md").is_file())

    def test_worker_failure_preserves_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("syn.jobs.subprocess.Popen", side_effect=OSError("unavailable")):
                # Allow git revision lookup used by the local audit.
                with patch("syn.analysis.subprocess.run") as git:
                    git.return_value.stdout = "test"
                    folder = launch(
                        "example.txt", b"R-1: amount = 42", False, Path(tmp)
                    )
            self.assertEqual(state_of(folder)["phase"], "failed")
            self.assertTrue(result_path(folder).with_suffix(".md").is_file())
