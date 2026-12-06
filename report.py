# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 bozcan
"""Library scan report: what plays on the TV as is, and what doesn't (and why)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

import rules
from probe import MediaInfo

PLAYS, AUDIO, PARTIAL, VIDEO, COLORS = "Plays fine", "No sound", "Some audio tracks silent", \
    "Won't play", "Wrong colors"
ORDER = [COLORS, VIDEO, AUDIO, PARTIAL, PLAYS]
COLOR = {PLAYS: "#2e7d32", AUDIO: "#c62828", PARTIAL: "#ef6c00", VIDEO: "#c62828", COLORS: "#6a1b9a"}


@dataclass
class Finding:
    path: str
    verdict: str
    details: str
    size: int


def assess(info: MediaInfo, container: str = "mkv") -> Finding:
    """TV compatibility only, independent of the size/language settings."""
    plan = rules.decide(info, rules.Settings(container=container, external_subs=False))
    details: list[str] = []
    verdict = PLAYS
    v = plan.video
    if v is not None:
        if v.encode:
            verdict = COLORS if v.apply_dv5 else VIDEO
            details.append(v.reason)
        elif v.stream.dv_profile is not None:
            details.append(f"Dolby Vision P{v.stream.dv_profile}: plays as HDR10 (DV ignored)")
    bad = [a for a in plan.audio if a.convert]
    if bad:
        for a in bad:
            lang = f"[{a.stream.language}] " if a.stream.language else ""
            details.append(f"Audio {lang}{a.reason}")
        if verdict == PLAYS:
            verdict = AUDIO if len(bad) == len(plan.audio) else PARTIAL
    for s in plan.subs:
        if s.action == "drop":
            details.append(f"Subtitle {s.reason}")
    return Finding(info.path, verdict, "; ".join(details) or "—", info.size)


class ReportDialog(QDialog):
    def __init__(self, infos: list[MediaInfo], pending: int, container: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Library scan report — Samsung QE75Q70")
        self.resize(1000, 560)
        self.findings = sorted((assess(i, container) for i in infos),
                               key=lambda f: (ORDER.index(f.verdict), f.path.lower()))
        counts = {k: sum(f.verdict == k for f in self.findings) for k in ORDER}
        parts = [f"<b>{len(self.findings)}</b> files"]
        for k in ORDER:
            if counts[k]:
                parts.append(f"<span style='color:{COLOR[k]}'><b>{counts[k]}</b> {k.lower()}</span>")
        if pending:
            parts.append(f"{pending} still being read")
        head = QLabel(" · ".join(parts))

        t = QTableWidget(len(self.findings), 3)
        t.setHorizontalHeaderLabels(["File", "On the TV", "Why"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSortingEnabled(False)
        h = t.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Interactive); t.setColumnWidth(0, 360)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        for r, f in enumerate(self.findings):
            name = QTableWidgetItem(Path(f.path).name); name.setToolTip(f.path)
            verdict = QTableWidgetItem(f.verdict); verdict.setForeground(QColor(COLOR[f.verdict]))
            why = QTableWidgetItem(f.details); why.setToolTip(f.details)
            for c, it in enumerate((name, verdict, why)):
                t.setItem(r, c, it)

        save = QPushButton("Save as CSV…"); save.clicked.connect(self._save)
        close = QPushButton("Close"); close.clicked.connect(self.accept)
        btns = QHBoxLayout(); btns.addStretch(); btns.addWidget(save); btns.addWidget(close)
        lay = QVBoxLayout(self); lay.addWidget(head); lay.addWidget(t, 1); lay.addLayout(btns)

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save report", "TV report.csv", "CSV (*.csv)")
        if path:
            self.write_csv(path)

    def write_csv(self, path: str):
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:   # BOM so Excel reads UTF-8
            w = csv.writer(fh)
            w.writerow(["File", "Folder", "On the TV", "Why", "Size (MB)"])
            for f in self.findings:
                p = Path(f.path)
                w.writerow([p.name, str(p.parent), f.verdict, f.details, round(f.size / 1e6)])
