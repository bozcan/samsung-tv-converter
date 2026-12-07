# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Samsung TV Converter: drag-and-drop GUI."""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QProcess, QRunnable, QSettings, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu,
    QMessageBox, QProgressBar, QPushButton, QStyle, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

import build_cmd
import probe
import rules
import tools
from report import ReportDialog
from runner import CopyJob, Job

VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".mts", ".wmv",
             ".webm", ".flv", ".mpg", ".mpeg", ".vob", ".divx", ".3gp"}

COL_FILE, COL_SRC, COL_ACTION, COL_SIZE, COL_STATUS = range(5)
TEST_SECONDS = 30
SHUTDOWN_ACTION = "Shut down Mac" if sys.platform == "darwin" else "Shut down PC"
WHEN_DONE = ["Do nothing", "Notify me", SHUTDOWN_ACTION]


def human(n: int) -> str:
    if n <= 0:
        return "?"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit not in ("B", "KB") else f"{n:.0f} {unit}"
        n /= 1024
    return "?"


@dataclass
class Item:
    path: str
    info: Optional[probe.MediaInfo] = None
    error: str = ""
    res_override: Optional[str] = None
    q_override: Optional[str] = None
    plan: Optional[rules.Plan] = None
    state: str = "probing"     # probing / ready / skip / running / done / copied / failed / error
    cpu_decode: bool = False   # set after a GPU-decode attempt failed
    cpu_encode: bool = False   # set after a VideoToolbox attempt failed
    prev_state: str = ""       # restored after a test clip
    broken_subs: set = None    # input indices of subtitle tracks ffmpeg failed on

    def __post_init__(self):
        self.broken_subs = set()


class ProbeSignals(QObject):
    done = Signal(str, object, str)    # path, MediaInfo|None, error


class ProbeTask(QRunnable):
    def __init__(self, path: str, signals: ProbeSignals):
        super().__init__()
        self.path, self.signals = path, signals

    def run(self):
        try:
            self.signals.done.emit(self.path, probe.probe(self.path), "")
        except Exception as e:  # noqa: BLE001 - report any probe failure in the UI
            self.signals.done.emit(self.path, None, str(e).strip() or type(e).__name__)


class DropTable(QTableWidget):
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__(0, 5)
        self.setAcceptDrops(True)
        self.setHorizontalHeaderLabels(["File", "Source", "Action", "Est. size", "Status"])
        h = self.horizontalHeader()
        h.setSectionResizeMode(COL_FILE, QHeaderView.Stretch)
        for c in (COL_SRC, COL_ACTION, COL_SIZE):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(COL_STATUS, QHeaderView.Fixed)
        self.setColumnWidth(COL_STATUS, 260)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setWordWrap(False)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        self.files_dropped.emit(paths)
        e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.rowCount() == 0:
            p = QPainter(self.viewport())
            p.setPen(self.palette().placeholderText().color())
            p.drawText(self.viewport().rect(), Qt.AlignCenter,
                       "Drop video files or folders here\n\n"
                       "Supported video is copied untouched. Only the parts the TV can't play are converted.\n"
                       "Right-click a file to make a 30-second test clip first.")


class ShutdownDialog(QDialog):
    """60-second countdown before shutting the PC down; Cancel stops it."""

    def __init__(self, parent=None, seconds: int = 60):
        super().__init__(parent)
        self.setWindowTitle("Shutting down")
        self.left = seconds
        self.label = QLabel()
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addWidget(self.label); lay.addWidget(bb)
        self.timer = QTimer(self, interval=1000, timeout=self._tick)
        self._tick(first=True)
        self.timer.start()

    def _tick(self, first=False):
        if not first:
            self.left -= 1
        if self.left <= 0:
            self.timer.stop(); self.accept(); return
        self.label.setText(f"All conversions are finished.\nThis computer will shut down in {self.left} seconds.")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Samsung TV Converter (QE75Q70)")
        self.resize(1200, 640)
        self.items: list[Item] = []
        self.pool = QThreadPool.globalInstance()
        self.probe_signals = ProbeSignals()
        self.probe_signals.done.connect(self._on_probed)
        self.job: Optional[Job | CopyJob] = None
        self.queue: list[tuple[Item, str]] = []     # (item, mode) mode: convert / copy / test / test_encode
        self.run_mode = "convert"
        self.queue_failed = False
        self._close_after_cancel = False
        self.tray: Optional[QSystemTrayIcon] = None

        # ---- settings row 1: size + formats
        self.res = QComboBox(); self.res.addItems(list(rules.RESOLUTIONS))
        self.quality = QComboBox(); self.quality.addItems(rules.QUALITIES)
        self.custom = QDoubleSpinBox(); self.custom.setRange(0.5, 80); self.custom.setValue(5.0)
        self.custom.setSuffix(" Mbps"); self.custom.setEnabled(False)
        self.audio = QComboBox(); self.audio.addItems(["E-AC3 (Dolby Digital Plus)", "AC3 (Dolby Digital)"])
        self.container = QComboBox(); self.container.addItems(["MKV", "MP4"])
        row1 = QHBoxLayout()
        for label, w in (("Resolution:", self.res), ("Quality:", self.quality), (None, self.custom),
                         ("Audio fix:", self.audio), ("Container:", self.container)):
            if label:
                row1.addWidget(QLabel(label))
            row1.addWidget(w)
        row1.addStretch()

        # ---- row 2: tracks
        self.langs = QLineEdit(); self.langs.setPlaceholderText("all  (e.g.  en, tr)")
        self.langs.setFixedWidth(150)
        self.langs.setToolTip("Keep only these audio and subtitle languages (2- or 3-letter codes).\n"
                              "Empty = keep all. Tracks with no language tag are always kept,\n"
                              "and a file never loses all its audio.")
        self.ext_subs = QCheckBox("Add subtitle files (.srt/.ass) found next to the video")
        self.ext_subs.setChecked(True)
        self.ext_subs.setToolTip("Movie.srt, Movie.en.srt, Movie.tr.forced.srt … are embedded in the output.\n"
                                 "The text encoding is detected automatically (see Encoding).")
        self.sub_charset = QComboBox(); self.sub_charset.addItems(list(probe.SUB_CHARSETS))
        self.sub_charset.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.sub_charset.setToolTip("Text encoding of subtitle files that aren't UTF-8.\n"
                                    "Auto detects Turkish, Central European and Cyrillic files.\n"
                                    "Pick one if the letters on the TV look wrong.")
        self.strip_dv = QCheckBox("Strip Dolby Vision metadata (lossless)")
        self.strip_dv.setToolTip("For Dolby Vision profile 7/8 files: removes the DV layer without re-encoding.\n"
                                 "They play as plain HDR10. Profile 5 is always re-encoded.")
        self.dv5_bright = QComboBox(); self.dv5_bright.addItems(list(rules.DV5_BRIGHTNESS))
        self.dv5_bright.setToolTip("For Dolby Vision profile 5 files only (they show green/purple and get re-encoded).\n"
                                   "If the converted film looks too dark on the TV, pick Brighter or Brightest.\n"
                                   "Lifts shadows and mid-tones; black stays black. Other files are not affected.")
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Languages:")); row2.addWidget(self.langs)
        row2.addWidget(self.ext_subs); row2.addWidget(QLabel("Encoding:")); row2.addWidget(self.sub_charset)
        row2.addSpacing(12); row2.addWidget(self.strip_dv)
        row2.addSpacing(12); row2.addWidget(QLabel("DV5 brightness:")); row2.addWidget(self.dv5_bright)
        row2.addStretch()

        # ---- row 3: output
        self.copy_unchanged = QCheckBox("Copy files that need no changes to the output folder")
        self.copy_unchanged.setChecked(True)
        self.copy_unchanged.setToolTip("Files that already play on the TV are copied as they are,\n"
                                       "so the output folder ends up with every file.")
        self.out_dir = QLineEdit(); self.out_dir.setPlaceholderText("\"TV\" subfolder next to each file")
        self.out_dir.setMinimumWidth(320)
        browse = QPushButton("Browse…"); browse.clicked.connect(self._browse)
        row3 = QHBoxLayout()
        row3.addWidget(self.copy_unchanged); row3.addStretch()
        row3.addWidget(QLabel("Output folder:")); row3.addWidget(self.out_dir); row3.addWidget(browse)

        # ---- table
        self.table = DropTable()
        self.table.files_dropped.connect(self.add_paths)
        self.table.customContextMenuRequested.connect(self._context_menu)

        # ---- bottom buttons
        add = QPushButton("Add files…"); add.clicked.connect(self._add_dialog)
        report = QPushButton("Scan report…"); report.clicked.connect(self._show_report)
        report.setToolTip("Which files play on the TV as they are, and why the others don't")
        clear = QPushButton("Clear"); clear.clicked.connect(self._clear)
        self.when_done = QComboBox(); self.when_done.addItems(WHEN_DONE)
        self.convert_btn = QPushButton("Convert"); self.convert_btn.clicked.connect(self._start)
        self.convert_btn.setDefault(True)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.clicked.connect(self._cancel)
        self.pause_btn = QPushButton("Pause"); self.pause_btn.clicked.connect(self._toggle_pause)
        self.cancel_btn.setEnabled(False); self.pause_btn.setEnabled(False)
        self.paused = False
        self.summary = QLabel("")
        row4 = QHBoxLayout()
        for w in (add, report, clear):
            row4.addWidget(w)
        row4.addWidget(self.summary, 1)
        row4.addWidget(QLabel("When done:")); row4.addWidget(self.when_done)
        row4.addWidget(self.cancel_btn); row4.addWidget(self.pause_btn); row4.addWidget(self.convert_btn)

        root = QWidget(); lay = QVBoxLayout(root)
        for r in (row1, row2, row3):
            lay.addLayout(r)
        lay.addWidget(self.table, 1); lay.addLayout(row4)
        self.setCentralWidget(root)

        self._load_settings()
        for w in (self.res, self.quality, self.audio, self.container, self.sub_charset, self.dv5_bright):
            w.currentIndexChanged.connect(self._settings_changed)
        self.custom.valueChanged.connect(self._settings_changed)
        for cb in (self.strip_dv, self.copy_unchanged, self.ext_subs):
            cb.toggled.connect(self._settings_changed)
        self.langs.textChanged.connect(self._settings_changed)
        self.custom.setEnabled(self.quality.currentText() == "Custom")

        try:
            tools.ffmpeg(); tools.ffprobe()
        except FileNotFoundError as e:
            QMessageBox.warning(self, "FFmpeg missing", str(e))

    # ------------------------------------------------------------ remembered settings
    def _qs(self) -> QSettings:
        return QSettings("TVConverter", "TVConverter")

    def _load_settings(self):
        s = self._qs()

        def combo(w: QComboBox, key):
            v = s.value(key)
            if v is not None and w.findText(str(v)) >= 0:
                w.setCurrentText(str(v))

        def check(w: QCheckBox, key):
            v = s.value(key)
            if v is not None:
                w.setChecked(str(v).lower() in ("true", "1"))

        combo(self.res, "resolution"); combo(self.quality, "quality")
        combo(self.audio, "audio"); combo(self.container, "container"); combo(self.when_done, "when_done")
        combo(self.sub_charset, "sub_charset"); combo(self.dv5_bright, "dv5_brightness")
        try:
            self.custom.setValue(float(s.value("custom_mbps", 5.0)))
        except (TypeError, ValueError):
            pass
        check(self.strip_dv, "strip_dv"); check(self.copy_unchanged, "copy_unchanged")
        check(self.ext_subs, "ext_subs")
        self.langs.setText(str(s.value("languages", "") or ""))
        self.out_dir.setText(str(s.value("out_dir", "") or ""))
        geo = s.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    def _save_settings(self):
        s = self._qs()
        s.setValue("resolution", self.res.currentText()); s.setValue("quality", self.quality.currentText())
        s.setValue("custom_mbps", self.custom.value())
        s.setValue("audio", self.audio.currentText()); s.setValue("container", self.container.currentText())
        s.setValue("strip_dv", self.strip_dv.isChecked())
        s.setValue("copy_unchanged", self.copy_unchanged.isChecked())
        s.setValue("ext_subs", self.ext_subs.isChecked())
        s.setValue("sub_charset", self.sub_charset.currentText())
        s.setValue("dv5_brightness", self.dv5_bright.currentText())
        s.setValue("languages", self.langs.text()); s.setValue("out_dir", self.out_dir.text())
        # never remember "Shut down PC": it should be a deliberate choice each time
        s.setValue("when_done", self.when_done.currentText() if self.when_done.currentIndex() < 2 else WHEN_DONE[0])
        s.setValue("geometry", self.saveGeometry())

    # ------------------------------------------------------------ settings
    def settings_for(self, it: Item) -> rules.Settings:
        base = rules.Settings(
            resolution=self.res.currentText(),
            quality=self.quality.currentText(),
            custom_mbps=self.custom.value(),
            audio_codec="eac3" if self.audio.currentIndex() == 0 else "ac3",
            container=self.container.currentText().lower(),
            strip_dv=self.strip_dv.isChecked(),
            keep_langs=self.langs.text(),
            external_subs=self.ext_subs.isChecked(),
            sub_charset=probe.SUB_CHARSETS[self.sub_charset.currentText()],
            dv5_brightness=self.dv5_bright.currentText(),
        )
        if it.res_override:
            base = replace(base, resolution=it.res_override)
        if it.q_override:
            base = replace(base, quality=it.q_override)
        return base

    def _settings_changed(self, *_):
        self.custom.setEnabled(self.quality.currentText() == "Custom")
        for i, it in enumerate(self.items):
            if it.state in ("ready", "skip"):
                self._replan(i)
        self._update_summary()

    # ------------------------------------------------------------ adding files
    def add_paths(self, paths: list[str]):
        files: list[str] = []
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                files += sorted(str(f) for f in pp.rglob("*")
                                if f.suffix.lower() in VIDEO_EXT and ".tv." not in f.name
                                and ".test" not in f.name and f.parent.name != "TV")
            elif pp.is_file():
                files.append(str(pp))
        known = {it.path for it in self.items}
        for f in files:
            if f in known:
                continue
            it = Item(path=f)
            self.items.append(it)
            r = self.table.rowCount()
            self.table.insertRow(r)
            name = QTableWidgetItem(Path(f).name); name.setToolTip(f)
            self.table.setItem(r, COL_FILE, name)
            for c in (COL_SRC, COL_ACTION, COL_SIZE):
                self.table.setItem(r, c, QTableWidgetItem(""))
            bar = QProgressBar(); bar.setRange(0, 1000); bar.setValue(0); bar.setFormat("Reading…")
            bar.setTextVisible(True)
            self.table.setCellWidget(r, COL_STATUS, bar)
            self.pool.start(ProbeTask(f, self.probe_signals))

    def _add_dialog(self):
        exts = " ".join(f"*{e}" for e in sorted(VIDEO_EXT))
        files, _ = QFileDialog.getOpenFileNames(self, "Add videos", "", f"Videos ({exts});;All files (*)")
        self.add_paths(files)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.out_dir.text())
        if d:
            self.out_dir.setText(d)

    def _clear(self):
        if self.job:
            return
        self.items.clear()
        self.table.setRowCount(0)
        self._update_summary()

    def _row(self, it: Item) -> int:
        return self.items.index(it)

    def _bar(self, row: int) -> QProgressBar:
        return self.table.cellWidget(row, COL_STATUS)

    def _on_probed(self, path: str, info, err: str):
        it = next((x for x in self.items if x.path == path), None)
        if it is None:
            return
        row = self._row(it)
        if info is None or info.video is None and not info.audio:
            it.state, it.error = "error", err or "No video or audio found"
            self._bar(row).setFormat("Can't read file")
            self._bar(row).setToolTip(it.error)
            self.table.item(row, COL_SRC).setText("—")
        else:
            it.info = info
            it.state = "ready"
            src = [info.video.short()] if info.video else []
            src += [a.short() for a in info.audio]
            if info.external_subs:
                src.append(f"+{len(info.external_subs)} .srt")
            self.table.item(row, COL_SRC).setText(" | ".join(src))
            self._replan(row)
        self._update_summary()

    def _replan(self, row: int):
        it = self.items[row]
        if not it.info:
            return
        it.plan = rules.decide(it.info, self.settings_for(it))
        for sp in it.plan.subs:
            if sp.stream.index in it.broken_subs:
                sp.action, sp.reason = "drop", "broken subtitle track (ffmpeg could not convert it)"
        label = it.plan.action_label()
        if it.res_override or it.q_override:
            label += "  *"
        act = self.table.item(row, COL_ACTION)
        act.setText(label)
        tips = []
        if it.plan.video:
            v = it.plan.video
            if v.encode:
                extra = f", scale to {v.scale_width}px wide" if v.scale_width else ""
                tips.append(f"Video: re-encode to HEVC ~{v.target_mbps:g} Mbps{extra} ({v.reason})")
            else:
                tips.append("Video: copied untouched" + (" (DV metadata stripped)" if v.strip_dv else ""))
        for ap in it.plan.audio:
            lang = f"[{ap.stream.language}] " if ap.stream.language else ""
            if ap.convert:
                tips.append(f"Audio {lang}{ap.stream.short()} → {ap.codec.upper()} {ap.channels}ch "
                            f"{ap.bitrate_k}k ({ap.reason})")
            else:
                tips.append(f"Audio {lang}{ap.stream.short()}: copied")
        for sp in it.plan.subs:
            if sp.action != "copy":
                tips.append(f"Subtitle {sp.stream.codec}: {sp.action} {('— ' + sp.reason) if sp.reason else ''}")
        for es in it.plan.ext_subs:
            tips.append(f"Add subtitle {Path(es.sub.path).name} ({es.charset})")
        for d in it.plan.dropped_langs:
            tips.append(f"Remove {d}")
        tips += it.plan.notes
        if it.res_override or it.q_override:
            tips.append("* this file has its own size settings (right-click to change)")
        act.setToolTip("\n".join(tips))
        size = rules.estimate_size(it.info, it.plan)
        sz = self.table.item(row, COL_SIZE)
        sz.setText(f"{human(it.info.size)} → {human(size)}" if it.plan.needs_work else human(it.info.size))
        bar = self._bar(row)
        if it.plan.needs_work:
            it.state = "ready"; bar.setValue(0); bar.setFormat("Ready")
        else:
            it.state = "skip"
            if self.copy_unchanged.isChecked():
                bar.setValue(0); bar.setFormat("Copy as is")
            else:
                bar.setValue(1000); bar.setFormat("Nothing to do")

    def _wants_copy(self, it: Item) -> bool:
        return (self.copy_unchanged.isChecked() and it.plan is not None and not it.plan.needs_work
                and it.state in ("skip", "failed"))

    def _wants_convert(self, it: Item) -> bool:
        return it.plan is not None and it.plan.needs_work and it.state in ("ready", "failed")

    def _update_summary(self):
        if not self.items:
            self.summary.setText(""); return
        conv = sum(map(self._wants_convert, self.items))
        copy = sum(map(self._wants_copy, self.items))
        text = f"{len(self.items)} file(s), {conv} to convert"
        if copy:
            text += f", {copy} to copy"
        self.summary.setText(text)

    # ------------------------------------------------------------ report
    def _show_report(self):
        infos = [it.info for it in self.items if it.info]
        pending = sum(it.state == "probing" for it in self.items)
        if not infos:
            QMessageBox.information(self, "Scan report", "Drop some video files or folders first.")
            return
        ReportDialog(infos, pending, self.container.currentText().lower(), self).exec()

    # ------------------------------------------------------------ context menu
    def _context_menu(self, pos):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows or self.job:
            return
        ready = [r for r in rows if self.items[r].info]
        menu = QMenu(self)
        t1 = menu.addAction(f"Make {TEST_SECONDS}-second test clip")
        t1.setToolTip("Converts 30 seconds from about a quarter into the movie with the current settings")
        t1.triggered.connect(lambda: self._start_tests(ready, force_encode=False))
        t2 = menu.addAction(f"Make {TEST_SECONDS}-second test clip, re-encode video")
        t2.triggered.connect(lambda: self._start_tests(ready, force_encode=True))
        t1.setEnabled(bool(ready)); t2.setEnabled(bool(ready))
        menu.addSeparator()
        res_menu = menu.addMenu("Resolution for selected")
        q_menu = menu.addMenu("Quality for selected")
        for label in ["Use global setting"] + list(rules.RESOLUTIONS):
            a = QAction(label, res_menu)
            a.triggered.connect(lambda _=False, l=label: self._override(rows, "res", l))
            res_menu.addAction(a)
        for label in ["Use global setting"] + [q for q in rules.QUALITIES if q != "Custom"]:
            a = QAction(label, q_menu)
            a.triggered.connect(lambda _=False, l=label: self._override(rows, "q", l))
            q_menu.addAction(a)
        menu.addSeparator()
        rm = menu.addAction("Remove from list")
        rm.triggered.connect(lambda: self._remove(rows))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _override(self, rows, kind, label):
        val = None if label == "Use global setting" else label
        for r in rows:
            it = self.items[r]
            if kind == "res":
                it.res_override = val
            else:
                it.q_override = val
            if it.state in ("ready", "skip", "done", "copied", "failed"):
                self._replan(r)
        self._update_summary()

    def _remove(self, rows):
        for r in reversed(rows):
            self.items.pop(r)
            self.table.removeRow(r)
        self._update_summary()

    # ------------------------------------------------------------ running
    def _start(self):
        self.queue = [(it, "convert") for it in self.items if self._wants_convert(it)]
        self.queue += [(it, "copy") for it in self.items if self._wants_copy(it)]
        self.queue.sort(key=lambda q: self.items.index(q[0]))
        if not self.queue:
            QMessageBox.information(self, "Nothing to convert",
                                    "No files need converting. Files marked \"Nothing to do\" already play on the TV.")
            return
        self.run_mode = "convert"
        self.queue_failed = False
        for it, _ in self.queue:
            it.cpu_encode = False
        self._set_busy(True)
        self._next()

    def _start_tests(self, rows, force_encode: bool):
        mode = "test_encode" if force_encode else "test"
        self.queue = [(self.items[r], mode) for r in rows]
        for it, _ in self.queue:
            it.cpu_encode = False
        self.run_mode = "test"
        self._set_busy(True)
        self._next()

    def _set_busy(self, busy: bool):
        self.convert_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.pause_btn.setEnabled(busy)
        self.paused = False
        self.pause_btn.setText("Pause")
        for w in (self.res, self.quality, self.custom, self.audio, self.container, self.strip_dv,
                  self.copy_unchanged, self.out_dir, self.langs, self.ext_subs, self.sub_charset,
                  self.dv5_bright):
            w.setEnabled(not busy if w is not self.custom else (not busy and self.quality.currentText() == "Custom"))

    def _toggle_pause(self):
        if not self.job:
            return
        if not self.paused:
            if self.job.pause():
                self.paused = True
                self.pause_btn.setText("Resume")
                self.summary.setText("Paused")
        elif self.job.resume():
            self.paused = False
            self.pause_btn.setText("Pause")
            self._update_summary()

    def _out_folder(self, src: Path) -> Path:
        return Path(self.out_dir.text().strip()) if self.out_dir.text().strip() else src.parent / "TV"

    def _next(self):
        if not self.queue:
            self._all_done()
            return
        it, mode = self.queue.pop(0)
        row = self._row(it)
        if mode == "copy":
            self._start_copy(it, row)
            return
        plan = it.plan
        src = Path(it.path)
        start = length = None
        duration = it.info.duration
        if mode in ("test", "test_encode"):
            if mode == "test_encode":
                plan = rules.force_video_encode(plan, it.info)
            length = min(TEST_SECONDS, duration) if duration else TEST_SECONDS
            start = max(0.0, min(duration * 0.25, duration - length)) if duration else 0.0
            duration = length
            tag = ".test-reencode" if mode == "test_encode" else ".test"
            out = str(self._out_folder(src) / f"{src.stem}{tag}.{plan.container}")
            it.prev_state = it.state if it.state != "running" else it.prev_state
        else:
            out = build_cmd.output_path(it.path, self.out_dir.text().strip() or None, plan.container)
            if os.path.abspath(out) == os.path.abspath(it.path):
                out = out.replace(".tv.", ".tv2.")
        bar = self._bar(row)
        bar.setFormat("Starting…")
        try:
            cmd = build_cmd.build(it.path, plan, out, encoder="libx265" if it.cpu_encode else None,
                                  hw_decode=not it.cpu_decode, start=start, length=length)
        except FileNotFoundError as e:
            self.queue_failed = True
            QMessageBox.critical(self, "FFmpeg missing", str(e))
            self.queue.clear(); self._next(); return
        it.state = "running"
        enc = cmd[cmd.index("-c:v:0") + 1] if "-c:v:0" in cmd else "copy"
        enc = {"hevc_nvenc": "GPU", "hevc_qsv": "GPU", "hevc_amf": "GPU",
               "hevc_videotoolbox": "VideoToolbox", "libx265": "CPU"}.get(enc, enc)
        if "-hwaccel" in cmd:
            enc = "full GPU"
        prefix = "Test " if mode.startswith("test") else ""
        bar.setToolTip(" ".join(f'"{c}"' if " " in c else c for c in cmd))
        self.job = Job(cmd, duration, out, self)
        self.job.progress.connect(
            lambda f, info, b=bar, e=enc, p=prefix: (
                b.setValue(int(f * 1000)),
                b.setFormat(f"{p}{f * 100:.0f}% · {e}" + (f" · {info}" if info else ""))))
        self.job.finished.connect(lambda ok, msg, i=it, o=out, m=mode: self._job_done(i, ok, msg, o, m))
        self.job.start()

    def _start_copy(self, it: Item, row: int):
        src = Path(it.path)
        out = self._out_folder(src) / src.name
        bar = self._bar(row)
        if out.resolve() == src.resolve():
            it.state = "copied"; bar.setValue(1000); bar.setFormat("Already in output folder")
            self._next(); return
        if out.exists() and out.stat().st_size == src.stat().st_size:
            it.state = "copied"; bar.setValue(1000); bar.setFormat("Already copied"); bar.setToolTip(str(out))
            self._next(); return
        it.state = "running"
        bar.setFormat("Copying…")
        self.job = CopyJob(str(src), str(out), self)
        self.job.progress.connect(
            lambda f, info, b=bar: (b.setValue(int(f * 1000)),
                                    b.setFormat(f"Copying {f * 100:.0f}%" + (f" · {info}" if info else ""))))
        self.job.finished.connect(lambda ok, msg, i=it, o=str(out): self._job_done(i, ok, msg, o, "copy"))
        self.job.start()

    def _job_done(self, it: Item, ok: bool, msg: str, out: str, mode: str):
        row = self._row(it) if it in self.items else -1
        if not ok and msg != "Cancelled" and row >= 0 and isinstance(self.job, Job):
            bad = build_cmd.failed_subtitle(it.plan, self.job.err_tail)
            if bad is not None and not it.broken_subs:
                # ffmpeg blamed one subtitle track: drop just that track and try ONCE more
                it.broken_subs.add(bad)
                keep_state = it.state
                self._replan(row)
                it.state = keep_state
                self._bar(row).setFormat("Skipping a broken subtitle track, retrying…")
                self.queue.insert(0, (it, mode))
                self.job.deleteLater()
                self._next()
                return
            if bad is not None and it.broken_subs and bad not in it.broken_subs:
                # it failed again, blaming another track: the subtitles weren't the problem.
                # Put the dropped track back and report the real error.
                it.broken_subs.clear()
                keep_state = it.state
                self._replan(row)
                it.state = keep_state
                msg = "ffmpeg failed (not a subtitle problem): " + msg
        if not ok and msg != "Cancelled" and "-hwaccel" in self.job.cmd and not it.cpu_decode and row >= 0:
            # GPU decoding failed on this file: try once more with CPU decoding
            it.cpu_decode = True
            self._bar(row).setFormat("Retrying (CPU decode)…")
            self.queue.insert(0, (it, mode))
            self.job.deleteLater()
            self._next()
            return
        if (not ok and msg != "Cancelled" and "hevc_videotoolbox" in self.job.cmd
                and not it.cpu_encode and row >= 0):
            it.cpu_encode = True
            self._bar(row).setFormat("Retrying (CPU encode)…")
            self.queue.insert(0, (it, mode))
            self.job.deleteLater()
            self._next()
            return
        if not ok and self.run_mode == "convert":
            self.queue_failed = True
        if row >= 0:
            bar = self._bar(row)
            size = os.path.getsize(out) if ok and os.path.exists(out) else 0
            if mode.startswith("test"):
                it.state = it.prev_state or "ready"
                bar.setValue(1000 if ok else 0)
                bar.setFormat(f"Test clip saved ({human(size)})" if ok else
                              ("Cancelled" if msg == "Cancelled" else "Test clip failed — hover"))
                bar.setToolTip(out if ok else msg)
            elif ok:
                it.state = "copied" if mode == "copy" else "done"
                bar.setValue(1000)
                bar.setFormat(f"{'Copied' if mode == 'copy' else 'Done'} ({human(size)})")
                bar.setToolTip(out)
            else:
                it.state = "failed"
                bar.setValue(0)
                bar.setFormat("Cancelled" if msg == "Cancelled" else "Failed — hover for details")
                bar.setToolTip(msg)
        if msg == "Cancelled":
            self.queue.clear()
            self.run_mode = "cancelled"
        self.job.deleteLater()
        self._next()

    def _all_done(self):
        self.job = None
        self._set_busy(False)
        if self._close_after_cancel:
            QTimer.singleShot(0, self.close)
            return
        if self.run_mode == "test":
            self.summary.setText("Test clip(s) ready: hover the status to see where")
            return
        done = sum(1 for it in self.items if it.state == "done")
        copied = sum(1 for it in self.items if it.state == "copied")
        failed = sum(1 for it in self.items if it.state == "failed")
        text = f"Finished: {done} converted"
        if copied:
            text += f", {copied} copied"
        text += f", {failed} failed"
        self.summary.setText(text)
        if self.run_mode != "convert":          # cancelled: no notification / shutdown
            return
        action = self.when_done.currentText()
        if action == "Notify me":
            self._notify("Samsung TV Converter", text)
        elif action == SHUTDOWN_ACTION:
            self.when_done.setCurrentIndex(0)
            if self.queue_failed:
                return
            self._save_settings()
            if ShutdownDialog(self).exec() == QDialog.Accepted:
                self._shutdown()

    def _shutdown(self):
        if sys.platform != "darwin":
            subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=tools.CREATE_NO_WINDOW)
            return

        process = QProcess(self)

        def report_error(message):
            QMessageBox.warning(self, "Could not shut down", message)
            process.deleteLater()

        def finished(code, _status):
            if code == 0:
                process.deleteLater()
                return
            detail = bytes(process.readAllStandardError()).decode("utf-8", "replace").strip()
            report_error(detail or "macOS rejected the shutdown request.")

        process.finished.connect(finished)
        process.errorOccurred.connect(
            lambda error: report_error(process.errorString()) if error == QProcess.FailedToStart else None)
        process.start("/usr/bin/osascript", ["-e", 'tell application "System Events" to shut down'])

    def _notify(self, title: str, text: str):
        QApplication.alert(self)
        QApplication.beep()
        if QSystemTrayIcon.isSystemTrayAvailable():
            if self.tray is None:
                self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.SP_DialogApplyButton), self)
            self.tray.show()
            self.tray.showMessage(title, text, QSystemTrayIcon.Information, 10000)

    def _cancel(self):
        self.queue.clear()
        self.run_mode = "cancelled"
        if self.when_done.currentText() == SHUTDOWN_ACTION:
            self.when_done.setCurrentIndex(0)
        if self.job:
            self.job.cancel()

    def closeEvent(self, e):
        if self.job:
            e.ignore()
            if not self._close_after_cancel and QMessageBox.question(
                    self, "Quit", "A conversion is running. Stop it and quit?") == QMessageBox.Yes:
                self._close_after_cancel = True
                self._cancel()
            return
        self._save_settings()
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Samsung TV Converter")
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.add_paths(sys.argv[1:])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
