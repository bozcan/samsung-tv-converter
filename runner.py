# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Jobs: run ffmpeg (Job) or copy a file (CopyJob), with progress, pause/resume and cancel."""
from __future__ import annotations

import ctypes
import os
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

import tools

_PROCESS_SUSPEND_RESUME = 0x0800
# Qt tracks the supervisor so stopping FFmpeg cannot interfere with Qt's child-exit notification.
_MAC_SUPERVISOR = """
cancel() {
    if [ -n "$!" ]; then
        kill -KILL "$!" 2>/dev/null
        wait "$!" 2>/dev/null
    fi
    exit 1
}
trap cancel TERM
"$@" &
printf 'tvconverter_pid=%s\n' "$!"
wait "$!"
"""


def fmt_left(seconds: float) -> str:
    if seconds is None or seconds < 0 or seconds > 7 * 86400:
        return ""
    s = int(seconds)
    if s < 60:
        return f"{s}s left"
    if s < 3600:
        return f"{s // 60} min left"
    return f"{s // 3600}h {s % 3600 // 60:02d}m left"


def _suspend(pid: int, suspend: bool) -> bool:
    """Pause or resume FFmpeg at the operating-system level."""
    if not pid:
        return False
    if sys.platform == "darwin":
        try:
            os.kill(pid, signal.SIGSTOP if suspend else signal.SIGCONT)
        except OSError:
            return False
        return True
    if os.name != "nt":
        return False
    k32, ntdll = ctypes.windll.kernel32, ctypes.windll.ntdll
    h = k32.OpenProcess(_PROCESS_SUSPEND_RESUME, False, pid)
    if not h:
        return False
    try:
        fn = ntdll.NtSuspendProcess if suspend else ntdll.NtResumeProcess
        return fn(h) == 0
    finally:
        k32.CloseHandle(h)


class Job(QObject):
    progress = Signal(float, str)       # 0..1, "7.1x · 3 min left"
    finished = Signal(bool, str)        # ok, message

    def __init__(self, cmd: list[str], duration: float, out_path: str, parent=None):
        super().__init__(parent)
        self.cmd = cmd
        self.duration = max(duration, 0.001)
        self.out_path = out_path
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        self.proc.readyReadStandardOutput.connect(self._on_stdout)
        self.proc.readyReadStandardError.connect(self._on_stderr)
        self.proc.started.connect(self._on_started)
        self.proc.finished.connect(self._on_finished)
        self.proc.errorOccurred.connect(self._on_error)
        self._err_tail: list[str] = []
        self._cancelled = False
        self._buf = ""
        self._speed = 0.0
        self._child_pid = 0

    def start(self):
        Path(self.out_path).parent.mkdir(parents=True, exist_ok=True)
        manifest = tools.vulkan_driver(self.cmd[0])
        if manifest:
            environment = QProcessEnvironment.systemEnvironment()
            environment.remove("VK_ADD_DRIVER_FILES")
            environment.remove("VK_ICD_FILENAMES")
            environment.insert("VK_DRIVER_FILES", str(manifest))
            self.proc.setProcessEnvironment(environment)
        if sys.platform == "darwin":
            self.proc.start("/bin/sh", ["-c", _MAC_SUPERVISOR, "tvconverter", *self.cmd])
        else:
            self.proc.start(self.cmd[0], self.cmd[1:])

    def pause(self) -> bool:
        return self._set_paused(True)

    def resume(self) -> bool:
        return self._set_paused(False)

    def _set_paused(self, paused: bool) -> bool:
        if self.proc.state() != QProcess.Running:
            return False
        pid = self._child_pid if sys.platform == "darwin" else self.proc.processId()
        return _suspend(pid, paused)

    def _on_started(self):
        if self._cancelled:
            self.cancel()

    def cancel(self):
        self._cancelled = True
        if self.proc.state() == QProcess.NotRunning:
            return
        if sys.platform == "darwin":
            self.proc.terminate()  # The supervisor kills and reaps FFmpeg, even while paused.
        else:
            self.resume()
            self.proc.kill()

    def _on_stdout(self):
        self._buf += bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self._buf = self._buf.split("\n")
        for line in lines:
            key, _, val = line.strip().partition("=")
            if key == "tvconverter_pid" and val.isdigit() and not self._child_pid:
                self._child_pid = int(val)
            elif key == "speed" and val.endswith("x"):
                try:
                    self._speed = float(val[:-1])
                except ValueError:
                    pass
            elif key == "out_time_us" and val.isdigit():
                done = int(val) / 1e6
                info = ""
                if self._speed > 0:
                    info = f"{self._speed:.1f}x"
                    left = fmt_left((self.duration - done) / self._speed)
                    if left:
                        info += f" · {left}"
                self.progress.emit(min(done / self.duration, 1.0), info)

    # harmless decoder chatter (e.g. Dolby Vision files after seeking) that would hide the real error
    _NOISE = ("undecodable NALU", "PPS id out of range", "Multiple Dolby Vision RPUs", "Last message repeated")

    @property
    def err_tail(self) -> list[str]:
        return list(self._err_tail)

    def _on_stderr(self):
        text = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")
        lines = [l for l in text.splitlines() if not any(n in l for n in self._NOISE)]
        self._err_tail = (self._err_tail + lines)[-60:]

    def _on_error(self, err):
        if err == QProcess.FailedToStart:
            self.finished.emit(False, "Cancelled" if self._cancelled else "ffmpeg could not start")

    def _on_finished(self, code, _status):
        if self._cancelled:
            self._remove_partial()
            self.finished.emit(False, "Cancelled")
        elif code == 0:
            self.progress.emit(1.0, "")
            self.finished.emit(True, "Done")
        else:
            self._remove_partial()
            useful = [l for l in self._err_tail if l.strip() and not l.startswith(("frame=", "  "))]
            generic = ("Conversion failed", "Terminating thread", "Nothing was written")
            specific = [l for l in useful if not any(g in l for g in generic)
                        and any(k in l.lower() for k in ("error", "could not", "invalid", "fail", "unable"))]
            msg = specific[0] if specific else (useful[-1] if useful else f"ffmpeg exit code {code}")
            msg = msg.split("] ", 1)[-1] if msg.startswith("[") else msg   # drop "[out#0/matroska @ 0x..]"
            if code in (139, 3221225477, -1073741819):
                msg = f"ffmpeg crashed (code {code}). " + msg
            self.finished.emit(False, msg)

    def _remove_partial(self):
        try:
            os.remove(self.out_path)
        except OSError:
            pass


class CopyJob(QObject):
    """Copy an unchanged file to the destination folder in a background thread."""
    progress = Signal(float, str)
    finished = Signal(bool, str)
    CHUNK = 8 * 1024 * 1024

    def __init__(self, src: str, out_path: str, parent=None):
        super().__init__(parent)
        self.cmd: list[str] = []          # same interface as Job
        self.src, self.out_path = src, out_path
        self._run = threading.Event(); self._run.set()
        self._cancelled = False

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()

    def pause(self) -> bool:
        self._run.clear(); return True

    def resume(self) -> bool:
        self._run.set(); return True

    def cancel(self):
        self._cancelled = True
        self._run.set()

    def _work(self):
        tmp = self.out_path + ".part"
        try:
            Path(self.out_path).parent.mkdir(parents=True, exist_ok=True)
            total = max(os.path.getsize(self.src), 1)
            done = 0
            t0, active = time.monotonic(), 0.0
            with open(self.src, "rb") as fi, open(tmp, "wb") as fo:
                while True:
                    if not self._run.is_set():
                        active += time.monotonic() - t0      # don't count paused time
                        self._run.wait()
                        t0 = time.monotonic()
                    if self._cancelled:
                        break
                    buf = fi.read(self.CHUNK)
                    if not buf:
                        break
                    fo.write(buf)
                    done += len(buf)
                    el = active + time.monotonic() - t0
                    rate = done / el if el > 0.2 else 0
                    info = f"{rate / 1e6:.0f} MB/s · {fmt_left((total - done) / rate)}" if rate else ""
                    self.progress.emit(done / total, info)
            if self._cancelled:
                os.remove(tmp)
                self.finished.emit(False, "Cancelled")
                return
            shutil.copystat(self.src, tmp)
            os.replace(tmp, self.out_path)
            self.finished.emit(True, "Copied")
        except OSError as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.finished.emit(False, str(e))
