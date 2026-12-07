# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for Mac process control and shutdown safeguards."""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication

from app import MainWindow, SHUTDOWN_ACTION, ShutdownDialog
from runner import Job


class ShutdownTests(unittest.TestCase):
    def test_failed_queue_does_not_open_shutdown_countdown(self):
        window = SimpleNamespace(
            _set_busy=Mock(), summary=Mock(), run_mode="convert", items=[],
            queue_failed=True, _close_after_cancel=False, when_done=Mock(), _save_settings=Mock(), _shutdown=Mock(),
        )
        window.when_done.currentText.return_value = SHUTDOWN_ACTION
        with patch("app.ShutdownDialog") as dialog:
            MainWindow._all_done(window)
        dialog.assert_not_called()
        window._shutdown.assert_not_called()

    def test_successful_queue_requires_countdown_confirmation(self):
        window = SimpleNamespace(
            _set_busy=Mock(), summary=Mock(), run_mode="convert", items=[],
            queue_failed=False, _close_after_cancel=False, when_done=Mock(), _save_settings=Mock(), _shutdown=Mock(),
        )
        window.when_done.currentText.return_value = SHUTDOWN_ACTION
        with patch("app.ShutdownDialog") as dialog:
            dialog.return_value.exec.return_value = ShutdownDialog.Rejected
            MainWindow._all_done(window)
            window._shutdown.assert_not_called()
            dialog.return_value.exec.return_value = ShutdownDialog.Accepted
            MainWindow._all_done(window)
            window._shutdown.assert_called_once_with()


class VideoToolboxTests(unittest.TestCase):
    def test_encoder_failure_requeues_the_job_for_cpu_encoding(self):
        item = SimpleNamespace(cpu_encode=False)
        job = Mock()
        job.cmd = ["ffmpeg", "-c:v:0", "hevc_videotoolbox"]
        window = SimpleNamespace(items=[item], queue=[], _row=Mock(return_value=0), job=job,
                                 _bar=Mock(), _next=Mock())

        MainWindow._job_done(window, item, False, "Encoder failed", "output.mp4", "convert")

        self.assertTrue(item.cpu_encode)
        self.assertEqual(window.queue, [(item, "convert")])
        job.deleteLater.assert_called_once_with()
        window._next.assert_called_once_with()


@unittest.skipUnless(sys.platform == "darwin", "macOS process signals")
class MacProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_pause_resume_and_cancel_while_paused(self):
        with tempfile.TemporaryDirectory() as directory:
            partial = Path(directory) / "partial.mkv"
            partial.touch()
            job = Job([sys.executable, "-c", "import time; print('ready=1', flush=True); time.sleep(30)"],
                      30, str(partial))
            result = []
            job.finished.connect(lambda *args: result.append(args))
            job.start()
            try:
                self.assertTrue(job.proc.waitForStarted(5000))
                if not job._child_pid:
                    self.assertTrue(job.proc.waitForReadyRead(5000))
                pid = job._child_pid
                self.assertGreater(pid, 0)
                # Let the child complete interpreter startup before sending a stop signal.
                time.sleep(0.2)
                self.assertTrue(job.pause())
                self.wait_for_process_state(pid, stopped=True)
                self.assertTrue(job.resume())
                self.wait_for_process_state(pid, stopped=False)
                self.assertTrue(job.pause())
                self.wait_for_process_state(pid, stopped=True)
                job.cancel()
                self.assertTrue(job.proc.waitForFinished(5000))
                self.assertEqual(result, [(False, "Cancelled")])
                self.assertFalse(partial.exists())
            finally:
                if job.proc.processId():
                    job.cancel()
                    job.proc.waitForFinished(5000)

    def wait_for_process_state(self, pid, *, stopped):
        for _ in range(100):
            state = subprocess.check_output(["/bin/ps", "-o", "state=", "-p", str(pid)], text=True).strip()
            if state.startswith("T") == stopped:
                return
            time.sleep(0.01)
        self.fail(f"Process state {state!r} did not match stopped={stopped}")
