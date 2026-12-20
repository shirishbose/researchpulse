"""Native PyQt5 desktop application modeled on Communications Earth & Environment."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PyQt5.QtCore import QPoint, QRect, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .browser import open_url
from .collectors import CollectorService
from .config_manager import REPO_ROOT, ConfigManager
from .db import Database, generate_bibtex
from .query_engine import QueryEngine
from .summary import extract_key_finding

ICON_PATH = REPO_ROOT / "scripts" / "geopulse.svg"

LIGHT_QSS = """
QMainWindow, QDialog, QWidget#CentralRoot, QWidget#ScrollContent {
    background-color: #FAF9F6;
    color: #1E293B;
    font-family: "Inter", "Segoe UI", "Ubuntu", sans-serif;
}
QScrollArea {
    border: none;
    background-color: #FAF9F6;
}
QFrame#Masthead {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}
QFrame#GoalsBar {
    background-color: #F4F2ED;
    border-bottom: 1px solid #E2E8F0;
}
QLabel#BrandTitle {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 19px;
    font-weight: bold;
    color: #0F172A;
}
QLabel#BrandSub {
    font-size: 11.5px;
    color: #64748B;
}
QLabel#SectionHeading {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 16px;
    font-weight: bold;
    color: #0F172A;
}
QFrame#EditorialRule {
    background-color: #CBD5E1;
    max-height: 1px;
    min-height: 1px;
}
QFrame#HeroCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-top: 3px solid #991B1B;
    border-radius: 5px;
}
QFrame#FeatureCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-top: 2px solid #0F766E;
    border-radius: 5px;
}
QFrame#LatestCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 5px;
}
QFrame#LatestCardGoal {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-left: 3px solid #0F766E;
    border-radius: 5px;
}
QLabel#KickerLabel {
    font-size: 10.5px;
    font-weight: 700;
    color: #991B1B;
    letter-spacing: 0.4px;
}
QLabel#KickerLabelTeal {
    font-size: 10.5px;
    font-weight: 700;
    color: #0F766E;
    letter-spacing: 0.4px;
}
QLabel#HeroHeadline {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 16px;
    font-weight: bold;
    color: #0F172A;
}
QLabel#CardHeadline {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 13.5px;
    font-weight: bold;
    color: #0F172A;
}
QLabel#CardHeadlineRead {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 13.5px;
    font-weight: bold;
    color: #64748B;
}
QLabel#FindingText {
    font-size: 12.5px;
    color: #334155;
    line-height: 1.45;
}
QLabel#AuthorsText {
    font-size: 11.5px;
    color: #64748B;
}
QLabel#AbstractBox {
    font-size: 12px;
    color: #334155;
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    padding: 8px;
}
QPushButton#GoalChip {
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #CBD5E1;
    border-radius: 13px;
    padding: 3px 10px;
    font-size: 11.5px;
}
QPushButton#GoalChip:hover {
    border-color: #0F766E;
    color: #0F766E;
}
QPushButton#GoalChip:checked {
    background-color: #0F766E;
    color: #FFFFFF;
    border-color: #0F766E;
    font-weight: 600;
}
QPushButton#ToolBtn {
    background-color: #F8FAFC;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#ToolBtn:hover {
    border-color: #991B1B;
    color: #991B1B;
}
QPushButton#ToolBtn:checked {
    background-color: #FEF3C7;
    border-color: #D97706;
    color: #92400E;
}
QPushButton#LinkBtn {
    background: transparent;
    border: none;
    color: #64748B;
    font-size: 11px;
    padding: 2px 5px;
}
QPushButton#LinkBtn:hover {
    color: #991B1B;
    text-decoration: underline;
}
QPushButton#LinkBtnStarred {
    background: transparent;
    border: none;
    color: #B45309;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 5px;
}
QLineEdit, QComboBox, QSpinBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #0F766E;
}
"""

DARK_QSS = """
QMainWindow, QDialog, QWidget#CentralRoot, QWidget#ScrollContent {
    background-color: #0F172A;
    color: #E2E8F0;
    font-family: "Inter", "Segoe UI", "Ubuntu", sans-serif;
}
QScrollArea {
    border: none;
    background-color: #0F172A;
}
QFrame#Masthead {
    background-color: #1E293B;
    border-bottom: 1px solid #334155;
}
QFrame#GoalsBar {
    background-color: #131C2E;
    border-bottom: 1px solid #334155;
}
QLabel#BrandTitle {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 19px;
    font-weight: bold;
    color: #F8FAFC;
}
QLabel#BrandSub {
    font-size: 11.5px;
    color: #94A3B8;
}
QLabel#SectionHeading {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 16px;
    font-weight: bold;
    color: #F8FAFC;
}
QFrame#EditorialRule {
    background-color: #334155;
    max-height: 1px;
    min-height: 1px;
}
QFrame#HeroCard {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-top: 3px solid #F87171;
    border-radius: 5px;
}
QFrame#FeatureCard {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-top: 2px solid #2DD4BF;
    border-radius: 5px;
}
QFrame#LatestCard {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 5px;
}
QFrame#LatestCardGoal {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-left: 3px solid #2DD4BF;
    border-radius: 5px;
}
QLabel#KickerLabel {
    font-size: 10.5px;
    font-weight: 700;
    color: #FCA5A5;
    letter-spacing: 0.4px;
}
QLabel#KickerLabelTeal {
    font-size: 10.5px;
    font-weight: 700;
    color: #5EEAD4;
    letter-spacing: 0.4px;
}
QLabel#HeroHeadline {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 16px;
    font-weight: bold;
    color: #F8FAFC;
}
QLabel#CardHeadline {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 13.5px;
    font-weight: bold;
    color: #F8FAFC;
}
QLabel#CardHeadlineRead {
    font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
    font-size: 13.5px;
    font-weight: bold;
    color: #94A3B8;
}
QLabel#FindingText {
    font-size: 12.5px;
    color: #CBD5E1;
}
QLabel#AuthorsText {
    font-size: 11.5px;
    color: #94A3B8;
}
QLabel#AbstractBox {
    font-size: 12px;
    color: #CBD5E1;
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 8px;
}
QPushButton#GoalChip {
    background-color: #1E293B;
    color: #CBD5E1;
    border: 1px solid #475569;
    border-radius: 13px;
    padding: 3px 10px;
    font-size: 11.5px;
}
QPushButton#GoalChip:hover {
    border-color: #2DD4BF;
    color: #2DD4BF;
}
QPushButton#GoalChip:checked {
    background-color: #0D9488;
    color: #FFFFFF;
    border-color: #0D9488;
    font-weight: 600;
}
QPushButton#ToolBtn {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #475569;
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#ToolBtn:hover {
    border-color: #38BDF8;
    color: #38BDF8;
}
QPushButton#ToolBtn:checked {
    background-color: #78350F;
    border-color: #F59E0B;
    color: #FDE68A;
}
QPushButton#LinkBtn {
    background: transparent;
    border: none;
    color: #94A3B8;
    font-size: 11px;
    padding: 2px 5px;
}
QPushButton#LinkBtn:hover {
    color: #38BDF8;
    text-decoration: underline;
}
QPushButton#LinkBtnStarred {
    background: transparent;
    border: none;
    color: #FBBF24;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 5px;
}
QLineEdit, QComboBox, QSpinBox {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #475569;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #38BDF8;
}
"""


def _format_pub_date(iso_date: str) -> str:
    if not iso_date:
        return "Recent"
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            dt = datetime.strptime(iso_date[:10], fmt)
            if fmt == "%Y-%m-%d":
                return dt.strftime("%d %b %Y")
            if fmt == "%Y-%m":
                return dt.strftime("%b %Y")
            return dt.strftime("%Y")
        except ValueError:
            continue
    return iso_date


def _format_relative_sync(iso_ts: str | None) -> str:
    if not iso_ts:
        return "Not synced yet"
    try:
        dt = datetime.strptime(iso_ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        mins = max(0, int((datetime.now(timezone.utc) - dt).total_seconds() // 60))
        if mins < 1:
            return "Updated just now"
        if mins < 60:
            return f"Updated {mins}m ago"
        hrs = mins // 60
        if hrs < 24:
            return f"Updated {hrs}h ago"
        return f"Updated {hrs // 24}d ago"
    except ValueError:
        return iso_ts


class FlowLayout(QLayout):
    """Responsive wrapping layout for Research Goal chips."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[Any] = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def addItem(self, item: Any) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Any:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Any:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientations:
        return Qt.Orientations()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_height = 0
        sp = self.spacing()

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + sp
            if next_x - sp > eff.right() and line_height > 0:
                x = eff.x()
                y = y + line_height + sp
                next_x = x + hint.width() + sp
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + m.bottom()


class HeadlineLabel(QLabel):
    """Word-wrapped clickable article headline that opens in Brave/Chrome on click."""

    clicked = pyqtSignal()

    def __init__(self, text: str, object_name: str = "CardHeadline", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName(object_name)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, event: Any) -> None:
        f = self.font()
        f.setUnderline(True)
        self.setFont(f)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        f = self.font()
        f.setUnderline(False)
        self.setFont(f)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class SyncWorker(QThread):
    """Non-blocking background worker for multi-source RSS/OpenAlex/Crossref sync."""

    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, scope: str = "all") -> None:
        super().__init__()
        self.scope = scope

    def run(self) -> None:
        db = Database()
        try:
            cfg = ConfigManager()
            qe = QueryEngine(cfg)
            collector = CollectorService(db, cfg, qe)
            result = asyncio.run(collector.sync_all(scope=self.scope))
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            db.close()


class ManualAddWorker(QThread):
    """Background DOI/URL resolver for adding papers manually."""

    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__()
        self.payload = payload

    def run(self) -> None:
        db = Database()
        try:
            cfg = ConfigManager()
            qe = QueryEngine(cfg)
            collector = CollectorService(db, cfg, qe)
            paper = asyncio.run(collector.resolve_manual_paper(**self.payload))
            self.finished_ok.emit(paper)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            db.close()


class LookupWorker(QThread):
    """Background OpenAlex lookup for researchers or journals."""

    finished_ok = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, kind: str, query: str) -> None:
        super().__init__()
        self.kind = kind
        self.query = query

    def run(self) -> None:
        db = Database()
        try:
            cfg = ConfigManager()
            qe = QueryEngine(cfg)
            collector = CollectorService(db, cfg, qe)
            if self.kind == "authors":
                items = asyncio.run(collector.lookup_authors(self.query))
            else:
                items = asyncio.run(collector.lookup_journals(self.query))
            self.finished_ok.emit(items)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            db.close()


class ManualPaperDialog(QDialog):
    """Add paper manually by DOI, URL, or title."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Paper by DOI / URL or Title")
        self.setMinimumWidth(430)
        self._worker: ManualAddWorker | None = None
        self.added_paper: dict[str, Any] | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("DOI or Paper URL (arXiv / doi.org — auto-fetches metadata):"))
        self.doi_input = QLineEdit()
        self.doi_input.setPlaceholderText("e.g., 10.1029/2025JB032374")
        layout.addWidget(self.doi_input)

        layout.addWidget(QLabel("Or Manual Title (if no DOI):"))
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Paper title")
        layout.addWidget(self.title_input)

        layout.addWidget(QLabel("Journal (optional):"))
        self.journal_input = QLineEdit()
        self.journal_input.setPlaceholderText("e.g., JGR Solid Earth")
        layout.addWidget(self.journal_input)

        layout.addWidget(QLabel("Note (optional):"))
        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Relevance note")
        layout.addWidget(self.note_input)

        self.status_lbl = QLabel("")
        layout.addWidget(self.status_lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("Add & Save ★")
        self.save_btn.clicked.connect(self._submit)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.save_btn)
        layout.addLayout(btn_row)

    def _submit(self) -> None:
        doi_or_url = self.doi_input.text().strip()
        title = self.title_input.text().strip()
        if not doi_or_url and not title:
            self.status_lbl.setText("Enter a DOI/URL or a title.")
            return
        self.save_btn.setEnabled(False)
        self.status_lbl.setText("Resolving paper metadata…")
        self._worker = ManualAddWorker(
            {
                "doi_or_url": doi_or_url,
                "title": title,
                "journal": self.journal_input.text().strip(),
                "user_note": self.note_input.text().strip(),
            }
        )
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_err)
        self._worker.start()

    def _on_done(self, paper: dict[str, Any]) -> None:
        self.added_paper = paper
        self.accept()

    def _on_err(self, err: str) -> None:
        self.save_btn.setEnabled(True)
        self.status_lbl.setText(f"Could not add: {err}")


class ManageDialog(QDialog):
    """Unified dialog to manage Research Goals, Researchers, Journals, and Browser Preferences."""

    config_changed = pyqtSignal(bool)  # arg: needs_sync

    def __init__(self, config_manager: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("GeoPulse — Goals, Journals & Preferences")
        self.resize(620, 520)
        self._lookup_worker: LookupWorker | None = None
        self._needs_sync = False

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self._build_goals_tab()
        self._build_journals_tab()
        self._build_prefs_tab()

        bottom = QHBoxLayout()
        bottom.addStretch()
        close_btn = QPushButton("Done")
        close_btn.clicked.connect(self._finish)
        bottom.addWidget(close_btn)
        root.addLayout(bottom)

    def _finish(self) -> None:
        self.config_changed.emit(self._needs_sync)
        self.accept()

    def _build_goals_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)

        # Add topic goal
        add_row = QHBoxLayout()
        self.new_goal_input = QLineEdit()
        self.new_goal_input.setPlaceholderText("New topic goal (e.g., Slab tear evidences in Tibet)")
        add_goal_btn = QPushButton("+ Add Topic Goal")
        add_goal_btn.clicked.connect(self._add_topic_goal)
        add_row.addWidget(self.new_goal_input)
        add_row.addWidget(add_goal_btn)
        lay.addLayout(add_row)

        self.goals_scroll = QScrollArea()
        self.goals_scroll.setWidgetResizable(True)
        self.goals_list_widget = QWidget()
        self.goals_list_layout = QVBoxLayout(self.goals_list_widget)
        self.goals_list_layout.setAlignment(Qt.AlignTop)
        self.goals_scroll.setWidget(self.goals_list_widget)
        lay.addWidget(self.goals_scroll, 1)

        # Add researcher via OpenAlex lookup
        res_hdr = QLabel("Follow a Researcher (OpenAlex Lookup):")
        res_hdr.setStyleSheet("font-weight: 600; margin-top: 6px;")
        lay.addWidget(res_hdr)

        res_row = QHBoxLayout()
        self.author_search_input = QLineEdit()
        self.author_search_input.setPlaceholderText("Search researcher name (e.g., Louis Moresi)")
        self.author_search_btn = QPushButton("Search")
        self.author_search_btn.clicked.connect(self._search_author)
        res_row.addWidget(self.author_search_input)
        res_row.addWidget(self.author_search_btn)
        lay.addLayout(res_row)

        self.author_results_box = QVBoxLayout()
        lay.addLayout(self.author_results_box)

        self._reload_goals_list()
        self.tabs.addTab(tab, "Research Goals & People")

    def _reload_goals_list(self) -> None:
        while self.goals_list_layout.count():
            child = self.goals_list_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        cfg = self.config_manager.load_config()
        for plan in cfg.get("plans", []):
            row = QHBoxLayout()
            cb = QCheckBox(plan.get("title", ""))
            cb.setChecked(bool(plan.get("enabled", True)))
            cb.toggled.connect(lambda checked, pid=plan["id"]: self._toggle_item("plans", pid, checked))
            del_btn = QPushButton("Remove")
            del_btn.clicked.connect(lambda _, pid=plan["id"]: self._delete_item("plans", pid))
            row.addWidget(cb, 1)
            row.addWidget(del_btn)
            wrap = QWidget()
            wrap.setLayout(row)
            self.goals_list_layout.addWidget(wrap)

        for res in cfg.get("researchers", []):
            row = QHBoxLayout()
            aff = f" ({res['affiliation_hint']})" if res.get("affiliation_hint") else ""
            cb = QCheckBox(f"👤 {res.get('name', '')}{aff}")
            cb.setChecked(bool(res.get("enabled", True)))
            cb.toggled.connect(lambda checked, rid=res["id"]: self._toggle_item("researchers", rid, checked))
            del_btn = QPushButton("Unfollow")
            del_btn.clicked.connect(lambda _, rid=res["id"]: self._delete_item("researchers", rid))
            row.addWidget(cb, 1)
            row.addWidget(del_btn)
            wrap = QWidget()
            wrap.setLayout(row)
            self.goals_list_layout.addWidget(wrap)

    def _add_topic_goal(self) -> None:
        title = self.new_goal_input.text().strip()
        if not title:
            return
        self.config_manager.add_item(
            "plans",
            {"title": title, "enabled": True, "custom_query": "", "boost_terms": []},
            id_prefix="plan",
            label_key="title",
        )
        self.new_goal_input.clear()
        self._needs_sync = True
        self._reload_goals_list()

    def _toggle_item(self, section: str, item_id: str, enabled: bool) -> None:
        self.config_manager.update_item(section, item_id, {"enabled": enabled})
        self._needs_sync = True

    def _delete_item(self, section: str, item_id: str) -> None:
        self.config_manager.delete_item(section, item_id)
        self._needs_sync = True
        if section == "journals":
            self._reload_journals_list()
        else:
            self._reload_goals_list()

    def _search_author(self) -> None:
        q = self.author_search_input.text().strip()
        if len(q) < 2:
            return
        self.author_search_btn.setEnabled(False)
        self._clear_layout(self.author_results_box)
        self.author_results_box.addWidget(QLabel("Searching OpenAlex…"))
        self._lookup_worker = LookupWorker("authors", q)
        self._lookup_worker.finished_ok.connect(self._on_author_results)
        self._lookup_worker.failed.connect(lambda e: self._on_lookup_err(self.author_results_box, self.author_search_btn, e))
        self._lookup_worker.start()

    def _on_author_results(self, items: list[dict[str, Any]]) -> None:
        self.author_search_btn.setEnabled(True)
        self._clear_layout(self.author_results_box)
        for item in items[:4]:
            row = QHBoxLayout()
            aff = item.get("affiliation_hint") or "Unknown affiliation"
            lbl = QLabel(f"{item['name']} — {aff} ({item.get('works_count', 0)} works)")
            lbl.setWordWrap(True)
            btn = QPushButton("Follow")
            btn.clicked.connect(lambda _, a=item: self._follow_author(a))
            row.addWidget(lbl, 1)
            row.addWidget(btn)
            wrap = QWidget()
            wrap.setLayout(row)
            self.author_results_box.addWidget(wrap)

    def _follow_author(self, a: dict[str, Any]) -> None:
        self.config_manager.add_item(
            "researchers",
            {
                "name": a["name"],
                "openalex_ids": a.get("openalex_ids") or [],
                "affiliation_hint": a.get("affiliation_hint") or "",
                "earth_science_only": True,
                "orcid": a.get("orcid") or "",
                "enabled": True,
            },
            id_prefix="res",
            label_key="name",
        )
        self._needs_sync = True
        self._clear_layout(self.author_results_box)
        self._reload_goals_list()

    def _build_journals_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)

        search_row = QHBoxLayout()
        self.journal_search_input = QLineEdit()
        self.journal_search_input.setPlaceholderText("Add journal via OpenAlex search (e.g., Lithos)")
        self.journal_search_btn = QPushButton("Search")
        self.journal_search_btn.clicked.connect(self._search_journal)
        search_row.addWidget(self.journal_search_input)
        search_row.addWidget(self.journal_search_btn)
        lay.addLayout(search_row)

        self.journal_results_box = QVBoxLayout()
        lay.addLayout(self.journal_results_box)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.journals_list_widget = QWidget()
        self.journals_list_layout = QVBoxLayout(self.journals_list_widget)
        self.journals_list_layout.setAlignment(Qt.AlignTop)
        scroll.setWidget(self.journals_list_widget)
        lay.addWidget(scroll, 1)

        self._reload_journals_list()
        self.tabs.addTab(tab, "Watched Journals")

    def _reload_journals_list(self) -> None:
        self._clear_layout(self.journals_list_layout)
        cfg = self.config_manager.load_config()
        for j in cfg.get("journals", []):
            row = QHBoxLayout()
            cb = QCheckBox(f"{j.get('name', '')} ({j.get('short_name', '')})")
            cb.setChecked(bool(j.get("enabled", True)))
            cb.toggled.connect(lambda checked, jid=j["id"]: self._toggle_item("journals", jid, checked))
            row.addWidget(cb, 1)
            wrap = QWidget()
            wrap.setLayout(row)
            self.journals_list_layout.addWidget(wrap)

    def _search_journal(self) -> None:
        q = self.journal_search_input.text().strip()
        if len(q) < 2:
            return
        self.journal_search_btn.setEnabled(False)
        self._clear_layout(self.journal_results_box)
        self.journal_results_box.addWidget(QLabel("Searching OpenAlex journals…"))
        self._lookup_worker = LookupWorker("journals", q)
        self._lookup_worker.finished_ok.connect(self._on_journal_results)
        self._lookup_worker.failed.connect(lambda e: self._on_lookup_err(self.journal_results_box, self.journal_search_btn, e))
        self._lookup_worker.start()

    def _on_journal_results(self, items: list[dict[str, Any]]) -> None:
        self.journal_search_btn.setEnabled(True)
        self._clear_layout(self.journal_results_box)
        for item in items[:4]:
            row = QHBoxLayout()
            lbl = QLabel(f"{item['name']} (ISSN {item.get('issn') or 'N/A'})")
            lbl.setWordWrap(True)
            btn = QPushButton("Watch")
            btn.clicked.connect(lambda _, j=item: self._add_journal(j))
            row.addWidget(lbl, 1)
            row.addWidget(btn)
            wrap = QWidget()
            wrap.setLayout(row)
            self.journal_results_box.addWidget(wrap)

    def _add_journal(self, j: dict[str, Any]) -> None:
        self.config_manager.add_item(
            "journals",
            {
                "name": j["name"],
                "short_name": j["name"][:20],
                "rss_url": "",
                "issn": j.get("issn") or "",
                "openalex_source_id": j.get("openalex_source_id") or "",
                "tier": 1,
                "enabled": True,
            },
            id_prefix="j",
            label_key="name",
        )
        self._needs_sync = True
        self._clear_layout(self.journal_results_box)
        self._reload_journals_list()

    def _build_prefs_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setAlignment(Qt.AlignTop)
        s = self.config_manager.load_config().get("settings") or {}

        lay.addWidget(QLabel("Open Article Links In:"))
        brow_row = QHBoxLayout()
        self.browser_combo = QComboBox()
        self._browser_opts = [
            ("System Default (Brave / Chrome)", "system"),
            ("Brave Browser", "brave"),
            ("Google Chrome", "chrome"),
            ("Firefox", "firefox"),
            ("Microsoft Edge", "edge"),
        ]
        curr_pref = (s.get("preferred_browser") or "system").lower()
        curr_idx = 0
        for idx, (label, val) in enumerate(self._browser_opts):
            self.browser_combo.addItem(label, val)
            if val == curr_pref:
                curr_idx = idx
        self.browser_combo.setCurrentIndex(curr_idx)
        test_btn = QPushButton("Test Browser Link")
        test_btn.clicked.connect(
            lambda: open_url("https://www.nature.com/commsenv/", self.browser_combo.currentData())
        )
        brow_row.addWidget(self.browser_combo, 1)
        brow_row.addWidget(test_btn)
        lay.addLayout(brow_row)

        poll_row = QHBoxLayout()
        poll_row.addWidget(QLabel("RSS Refresh Interval (minutes):"))
        self.rss_spin = QSpinBox()
        self.rss_spin.setRange(15, 720)
        self.rss_spin.setValue(int(s.get("rss_poll_minutes") or 90))
        poll_row.addWidget(self.rss_spin)
        lay.addLayout(poll_row)

        self.notify_cb = QCheckBox("Enable desktop notifications for high-match new articles")
        self.notify_cb.setChecked(bool(s.get("desktop_notifications", True)))
        lay.addWidget(self.notify_cb)

        self.tray_cb = QCheckBox("Minimize to system tray when closing window")
        self.tray_cb.setChecked(bool(s.get("minimize_to_tray", True)))
        lay.addWidget(self.tray_cb)

        save_btn = QPushButton("Save Preferences")
        save_btn.clicked.connect(self._save_prefs)
        lay.addWidget(save_btn)

        paths_lbl = QLabel(
            f"Config: {self.config_manager.user_config_path}\n"
            f"Synonyms: {self.config_manager.synonyms_path}"
        )
        paths_lbl.setWordWrap(True)
        paths_lbl.setStyleSheet("color: #64748B; font-size: 11px; margin-top: 10px;")
        lay.addWidget(paths_lbl)

        self.tabs.addTab(tab, "Preferences")

    def _save_prefs(self) -> None:
        self.config_manager.update_settings(
            {
                "preferred_browser": self.browser_combo.currentData(),
                "rss_poll_minutes": self.rss_spin.value(),
                "desktop_notifications": self.notify_cb.isChecked(),
                "minimize_to_tray": self.tray_cb.isChecked(),
            }
        )
        QMessageBox.information(self, "GeoPulse", "Preferences saved.")

    @staticmethod
    def _on_lookup_err(box: QVBoxLayout, btn: QPushButton, err: str) -> None:
        btn.setEnabled(True)
        while box.count():
            c = box.takeAt(0)
            if c.widget():
                c.widget().deleteLater()
        box.addWidget(QLabel(f"Lookup error: {err}"))

    @staticmethod
    def _clear_layout(lay: QVBoxLayout) -> None:
        while lay.count():
            c = lay.takeAt(0)
            if c.widget():
                c.widget().deleteLater()


class GeoPulseWindow(QMainWindow):
    """Main GeoPulse editorial desktop window."""

    def __init__(self, start_minimized: bool = False) -> None:
        super().__init__()
        self.config_manager = ConfigManager()
        self.db = Database()
        self.query_engine = QueryEngine(self.config_manager)
        self.collector = CollectorService(self.db, self.config_manager, self.query_engine)

        self.cfg = self.config_manager.load_config()
        settings = self.cfg.get("settings") or {}
        self.theme = settings.get("theme") or "light"
        self.goal_filter = ""
        self.journal_id = ""
        self.days = 30
        self.sort_mode = "relevant"
        self.search_query = ""
        self.latest_limit = 35
        self._wide_grid = True
        self._force_quit = False
        self._sync_worker: SyncWorker | None = None
        self._current_featured: list[dict[str, Any]] = []
        self._current_latest: list[dict[str, Any]] = []
        self._latest_total = 0

        self.setWindowTitle("GeoPulse — Earth & Solid-Earth Research Brief")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.setMinimumSize(420, 560)
        self.resize(960, 780)

        self._build_ui()
        self._apply_theme()
        self._setup_tray()
        self._setup_timers()

        self._wide_grid = self.width() >= 760
        self.refresh_view()

        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.quit_app)
        QShortcut(QKeySequence("F5"), self).activated.connect(lambda: self.start_sync("all"))

        if not start_minimized:
            self.show()

        # Delay startup background sync slightly so cold window render stays < 0.5s
        QTimer.singleShot(2500, self.maybe_auto_sync)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Zone A1: Sticky Top Masthead
        masthead = QFrame()
        masthead.setObjectName("Masthead")
        mh_lay = QHBoxLayout(masthead)
        mh_lay.setContentsMargins(16, 10, 16, 10)
        mh_lay.setSpacing(10)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_title = QLabel("GeoPulse")
        brand_title.setObjectName("BrandTitle")
        self.sync_status_lbl = QLabel("Earth & Solid-Earth Research Brief")
        self.sync_status_lbl.setObjectName("BrandSub")
        brand_col.addWidget(brand_title)
        brand_col.addWidget(self.sync_status_lbl)
        mh_lay.addLayout(brand_col, 1)

        self.refresh_btn = QPushButton("↻ Refresh")
        self.refresh_btn.setObjectName("ToolBtn")
        self.refresh_btn.clicked.connect(lambda: self.start_sync("all"))

        self.saved_btn = QPushButton("Saved ★ (0)")
        self.saved_btn.setObjectName("ToolBtn")
        self.saved_btn.setCheckable(True)
        self.saved_btn.clicked.connect(self._toggle_saved_view)

        self.manage_btn = QPushButton("⚙ Goals & Journals")
        self.manage_btn.setObjectName("ToolBtn")
        self.manage_btn.clicked.connect(self._open_manage_dialog)

        self.theme_btn = QPushButton("☾" if self.theme == "light" else "☀")
        self.theme_btn.setObjectName("ToolBtn")
        self.theme_btn.setToolTip("Toggle Editorial Light / Dark Theme")
        self.theme_btn.clicked.connect(self._toggle_theme)

        for b in (self.refresh_btn, self.saved_btn, self.manage_btn, self.theme_btn):
            mh_lay.addWidget(b)
        main_lay.addWidget(masthead)

        # Zone A2: Research Goals Bar
        goals_bar = QFrame()
        goals_bar.setObjectName("GoalsBar")
        gb_lay = QVBoxLayout(goals_bar)
        gb_lay.setContentsMargins(16, 8, 16, 8)
        gb_lay.setSpacing(6)

        self.goals_flow = FlowLayout(spacing=6)
        self.quick_goal_input = QLineEdit()
        self.quick_goal_input.setPlaceholderText("+ Add research goal (e.g. Himalayan anisotropy) ↵")
        self.quick_goal_input.setMinimumWidth(230)
        self.quick_goal_input.setMaximumWidth(280)
        self.quick_goal_input.returnPressed.connect(self._quick_add_goal)
        gb_lay.addLayout(self.goals_flow)
        main_lay.addWidget(goals_bar)

        # Scroll Area containing Featured & Latest sections
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("ScrollContent")
        self.content_lay = QVBoxLayout(self.scroll_content)
        self.content_lay.setContentsMargins(18, 16, 18, 24)
        self.content_lay.setSpacing(14)

        # Zone B: Featured for Your Research
        feat_hdr = QLabel("Featured for Your Research")
        feat_hdr.setObjectName("SectionHeading")
        self.content_lay.addWidget(feat_hdr)
        rule1 = QFrame()
        rule1.setObjectName("EditorialRule")
        self.content_lay.addWidget(rule1)

        self.featured_container = QWidget()
        self.featured_lay = QVBoxLayout(self.featured_container)
        self.featured_lay.setContentsMargins(0, 0, 0, 0)
        self.featured_lay.setSpacing(10)
        self.content_lay.addWidget(self.featured_container)

        # Zone C: Latest Journal Articles + Filter Bar
        latest_hdr_row = QHBoxLayout()
        latest_hdr = QLabel("Latest Journal Articles")
        latest_hdr.setObjectName("SectionHeading")
        self.latest_count_lbl = QLabel("")
        self.latest_count_lbl.setObjectName("BrandSub")
        latest_hdr_row.addWidget(latest_hdr)
        latest_hdr_row.addWidget(self.latest_count_lbl)
        latest_hdr_row.addStretch()

        self.add_paper_btn = QPushButton("+ Add Paper / DOI")
        self.add_paper_btn.setObjectName("ToolBtn")
        self.add_paper_btn.clicked.connect(self._open_add_paper_dialog)
        self.export_bib_btn = QPushButton("Export .bib ↓")
        self.export_bib_btn.setObjectName("ToolBtn")
        self.export_bib_btn.clicked.connect(self._export_saved_bibtex)
        latest_hdr_row.addWidget(self.add_paper_btn)
        latest_hdr_row.addWidget(self.export_bib_btn)
        self.content_lay.addLayout(latest_hdr_row)

        rule2 = QFrame()
        rule2.setObjectName("EditorialRule")
        self.content_lay.addWidget(rule2)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Relevant & Recent", "relevant")
        self.sort_combo.addItem("Latest Published", "latest")
        self.sort_combo.currentIndexChanged.connect(self._on_filter_changed)

        self.days_combo = QComboBox()
        self.days_combo.addItem("This Week (7d)", 7)
        self.days_combo.addItem("Last 30 Days", 30)
        self.days_combo.addItem("Last 6 Months", 180)
        self.days_combo.addItem("All Time", 0)
        self.days_combo.setCurrentIndex(1)
        self.days_combo.currentIndexChanged.connect(self._on_filter_changed)

        self.journal_combo = QComboBox()
        self.journal_combo.currentIndexChanged.connect(self._on_filter_changed)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter titles, findings, authors…")
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._on_filter_changed)
        self.search_input.textChanged.connect(lambda: self._search_timer.start())

        filter_row.addWidget(self.sort_combo)
        filter_row.addWidget(self.days_combo)
        filter_row.addWidget(self.journal_combo)
        filter_row.addWidget(self.search_input, 1)
        self.content_lay.addLayout(filter_row)

        self.latest_container = QWidget()
        self.latest_lay = QVBoxLayout(self.latest_container)
        self.latest_lay.setContentsMargins(0, 0, 0, 0)
        self.latest_lay.setSpacing(8)
        self.content_lay.addWidget(self.latest_container)

        self.load_more_btn = QPushButton("Load 35 more articles")
        self.load_more_btn.setObjectName("ToolBtn")
        self.load_more_btn.clicked.connect(self._load_more)
        self.content_lay.addWidget(self.load_more_btn, alignment=Qt.AlignCenter)
        self.content_lay.addStretch()

        self.scroll.setWidget(self.scroll_content)
        main_lay.addWidget(self.scroll, 1)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(80)
        self._resize_timer.timeout.connect(self._check_responsive_grid)

        self._populate_journal_combo()
        self._rebuild_goal_chips()

    def _apply_theme(self) -> None:
        self.setStyleSheet(LIGHT_QSS if self.theme == "light" else DARK_QSS)
        self.theme_btn.setText("☾" if self.theme == "light" else "☀")

    def _toggle_theme(self) -> None:
        self.theme = "dark" if self.theme == "light" else "light"
        self.config_manager.update_settings({"theme": self.theme})
        self._apply_theme()

    def _setup_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(ICON_PATH)) if ICON_PATH.exists() else self.windowIcon()
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("GeoPulse Research Brief")
        menu = QMenu()
        show_act = QAction("Open GeoPulse", self)
        show_act.triggered.connect(self._raise_window)
        sync_act = QAction("Refresh Now", self)
        sync_act.triggered.connect(lambda: self.start_sync("all"))
        quit_act = QAction("Quit GeoPulse", self)
        quit_act.triggered.connect(self.quit_app)
        menu.addAction(show_act)
        menu.addAction(sync_act)
        menu.addSeparator()
        menu.addAction(quit_act)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._raise_window()

    def _raise_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        self._force_quit = True
        if self.tray:
            self.tray.hide()
        self.db.close()
        QApplication.quit()

    def closeEvent(self, event: Any) -> None:
        minimize = bool((self.cfg.get("settings") or {}).get("minimize_to_tray", True))
        if not self._force_quit and minimize and self.tray and self.tray.isVisible():
            event.ignore()
            self.hide()
            return
        self.db.close()
        super().closeEvent(event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._resize_timer.start()

    def _check_responsive_grid(self) -> None:
        now_wide = self.width() >= 760
        if now_wide != self._wide_grid:
            self._wide_grid = now_wide
            self._render_featured()

    def _setup_timers(self) -> None:
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(15 * 60 * 1000)  # Check every 15 min
        self._poll_timer.timeout.connect(self.maybe_auto_sync)
        self._poll_timer.start()

    def maybe_auto_sync(self) -> None:
        if self._sync_worker and self._sync_worker.isRunning():
            return
        last = self.db.get_last_sync()
        rss_mins = max(15, int((self.cfg.get("settings") or {}).get("rss_poll_minutes") or 90))
        if not last or not last.get("synced_at"):
            self.start_sync("all")
            return
        try:
            dt = datetime.strptime(last["synced_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            elapsed_min = (datetime.now(timezone.utc) - dt).total_seconds() / 60.0
            if elapsed_min >= rss_mins:
                self.start_sync("all")
        except ValueError:
            self.start_sync("all")

    def start_sync(self, scope: str = "all") -> None:
        if self._sync_worker and self._sync_worker.isRunning():
            return
        self.refresh_btn.setEnabled(False)
        self.sync_status_lbl.setText("Refreshing feeds in background…")
        self._sync_worker = SyncWorker(scope=scope)
        self._sync_worker.finished_ok.connect(self._on_sync_finished)
        self._sync_worker.failed.connect(self._on_sync_failed)
        self._sync_worker.start()

    def _on_sync_finished(self, res: dict[str, Any]) -> None:
        self.refresh_btn.setEnabled(True)
        self.cfg = self.config_manager.load_config()
        self.refresh_view()
        new_n = res.get("new", 0)
        if new_n > 0:
            self.sync_status_lbl.setText(f"Updated just now · +{new_n} new articles")
        else:
            self.sync_status_lbl.setText("Updated just now")

    def _on_sync_failed(self, err: str) -> None:
        self.refresh_btn.setEnabled(True)
        self.sync_status_lbl.setText(f"Sync warning: {err[:60]}")

    def _populate_journal_combo(self) -> None:
        curr = self.journal_combo.currentData() if self.journal_combo.count() else ""
        self.journal_combo.blockSignals(True)
        self.journal_combo.clear()
        enabled_j = [j for j in self.cfg.get("journals", []) if j.get("enabled", True)]
        self.journal_combo.addItem(f"All Top Journals ({len(enabled_j)})", "")
        for j in enabled_j:
            self.journal_combo.addItem(j.get("short_name") or j.get("name"), j["id"])
        idx = self.journal_combo.findData(curr)
        self.journal_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.journal_combo.blockSignals(False)

    def _rebuild_goal_chips(self) -> None:
        # Remove existing widgets from flow except quick_goal_input
        widgets_to_remove: list[QWidget] = []
        while self.goals_flow.count():
            item = self.goals_flow.takeAt(0)
            w = item.widget()
            if w and w is not self.quick_goal_input:
                widgets_to_remove.append(w)
        for w in widgets_to_remove:
            w.deleteLater()

        def make_chip(label: str, g_key: str) -> None:
            btn = QPushButton(label)
            btn.setObjectName("GoalChip")
            btn.setCheckable(True)
            btn.setChecked(self.goal_filter == g_key)
            btn.clicked.connect(lambda _, k=g_key: self._select_goal(k))
            self.goals_flow.addWidget(btn)

        make_chip("All Goals", "")
        for plan in self.cfg.get("plans", []):
            if plan.get("enabled", True):
                make_chip(plan["title"], f"plan:{plan['id']}")
        for res in self.cfg.get("researchers", []):
            if res.get("enabled", True):
                make_chip(f"👤 {res['name']}", f"res:{res['id']}")

        self.goals_flow.addWidget(self.quick_goal_input)

    def _select_goal(self, g_key: str) -> None:
        self.goal_filter = g_key
        self.saved_btn.setChecked(g_key == "saved")
        self.latest_limit = 35
        self._rebuild_goal_chips()
        self.refresh_view()

    def _toggle_saved_view(self, checked: bool) -> None:
        self.goal_filter = "saved" if checked else ""
        self.latest_limit = 35
        self._rebuild_goal_chips()
        self.refresh_view()

    def _quick_add_goal(self) -> None:
        title = self.quick_goal_input.text().strip()
        if not title:
            return
        new_plan = self.config_manager.add_item(
            "plans",
            {"title": title, "enabled": True, "custom_query": "", "boost_terms": []},
            id_prefix="plan",
            label_key="title",
        )
        self.quick_goal_input.clear()
        self.cfg = self.config_manager.load_config()
        self.collector.rescore_all_papers()
        self.goal_filter = f"plan:{new_plan['id']}"
        self._rebuild_goal_chips()
        self.refresh_view()
        self.start_sync("plans")

    def _on_filter_changed(self) -> None:
        self.sort_mode = self.sort_combo.currentData() or "relevant"
        self.days = int(self.days_combo.currentData() or 0)
        self.journal_id = self.journal_combo.currentData() or ""
        self.search_query = self.search_input.text().strip()
        self.latest_limit = 35
        self.refresh_view()

    def _load_more(self) -> None:
        self.latest_limit += 35
        self.refresh_view()

    def refresh_view(self) -> None:
        data = self.db.get_featured_and_latest(
            goal_filter=self.goal_filter,
            journal_id=self.journal_id,
            days=self.days,
            sort=self.sort_mode,
            q=self.search_query,
            limit=self.latest_limit,
            offset=0,
            max_featured=4,
        )
        # Auto-fallback to All Time if default 30d window returned empty on sparse DB
        if (
            data["latest_total"] == 0
            and data["all_total"] > 0
            and self.days == 30
            and not self.search_query
            and not self.journal_id
            and self.goal_filter != "saved"
        ):
            self.days_combo.blockSignals(True)
            self.days_combo.setCurrentIndex(3)  # All Time
            self.days_combo.blockSignals(False)
            self.days = 0
            data = self.db.get_featured_and_latest(
                goal_filter=self.goal_filter,
                journal_id=self.journal_id,
                days=0,
                sort=self.sort_mode,
                q=self.search_query,
                limit=self.latest_limit,
                offset=0,
                max_featured=4,
            )

        self._current_featured = data["featured"]
        self._current_latest = data["latest"]
        self._latest_total = data["latest_total"]

        self.saved_btn.setText(f"Saved ★ ({data['saved_count']})")
        self.latest_count_lbl.setText(f"· {self._latest_total} articles")
        last = self.db.get_last_sync()
        if last and not (self._sync_worker and self._sync_worker.isRunning()):
            self.sync_status_lbl.setText(
                f"{_format_relative_sync(last.get('synced_at'))} · {data['all_total']} articles indexed"
            )

        self._render_featured()
        self._render_latest()

    @staticmethod
    def _clear_widget_layout(lay: QLayout) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
            elif item.layout():
                GeoPulseWindow._clear_widget_layout(item.layout())

    def _build_article_card(self, paper: dict[str, Any], variant: str) -> QFrame:
        card = QFrame()
        reasons = paper.get("match_reasons") or []
        goal_labels = [
            r.get("label", "") for r in reasons if r.get("type") in ("plan", "researcher") and r.get("label")
        ]
        has_goal = bool(goal_labels)

        if variant == "hero":
            card.setObjectName("HeroCard")
        elif variant == "feature":
            card.setObjectName("FeatureCard")
        else:
            card.setObjectName("LatestCardGoal" if has_goal else "LatestCard")

        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 11, 14, 10)
        lay.setSpacing(6)

        # Kicker: JOURNAL · DATE · GOAL
        journal_txt = (paper.get("journal") or "Preprint").upper()
        date_txt = _format_pub_date(paper.get("pub_date") or "").upper()
        kicker_parts = [journal_txt, date_txt]
        if goal_labels:
            kicker_parts.append(goal_labels[0].upper())
        kicker = QLabel("  ·  ".join(kicker_parts))
        kicker.setObjectName("KickerLabel" if variant == "hero" else "KickerLabelTeal")
        kicker.setWordWrap(True)
        kicker.setMinimumWidth(0)
        kicker.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        lay.addWidget(kicker)

        # Clickable Headline
        head_obj = (
            "HeroHeadline"
            if variant == "hero"
            else ("CardHeadlineRead" if paper.get("is_read") else "CardHeadline")
        )
        headline = HeadlineLabel(paper.get("title") or "Untitled", object_name=head_obj)
        headline.clicked.connect(lambda p=paper: self._open_paper_link(p))
        lay.addWidget(headline)

        # Key Finding standfirst (visible immediately!)
        finding = extract_key_finding(
            paper.get("abstract") or "",
            matched_terms=paper.get("matched_terms") or [],
            max_chars=300 if variant == "hero" else (240 if variant == "feature" else 210),
        )
        if paper.get("llm_note"):
            finding = f"{paper['llm_note']}  {finding}".strip()
        if finding:
            finding_lbl = QLabel(finding)
            finding_lbl.setObjectName("FindingText")
            finding_lbl.setWordWrap(True)
            finding_lbl.setMinimumWidth(0)
            finding_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            lay.addWidget(finding_lbl)

        # Authors
        authors = paper.get("authors") or []
        if authors:
            auth_str = ", ".join(authors[:5]) + (" et al." if len(authors) > 5 else "")
            auth_lbl = QLabel(auth_str)
            auth_lbl.setObjectName("AuthorsText")
            auth_lbl.setWordWrap(True)
            auth_lbl.setMinimumWidth(0)
            auth_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            lay.addWidget(auth_lbl)

        # Hidden full abstract toggle
        abs_box: QLabel | None = None
        full_abs = (paper.get("abstract") or "").strip()
        if full_abs:
            abs_box = QLabel(full_abs)
            abs_box.setObjectName("AbstractBox")
            abs_box.setWordWrap(True)
            abs_box.setMinimumWidth(0)
            abs_box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            abs_box.setTextInteractionFlags(Qt.TextSelectableByMouse)
            abs_box.hide()
            lay.addWidget(abs_box)

        # Subtle editorial action links
        act_row = QHBoxLayout()
        act_row.setContentsMargins(0, 2, 0, 0)
        act_row.setSpacing(6)

        open_btn = QPushButton("Open ↗")
        open_btn.setObjectName("LinkBtn")
        open_btn.clicked.connect(lambda _, p=paper: self._open_paper_link(p))
        act_row.addWidget(open_btn)

        starred = bool(paper.get("is_starred"))
        star_btn = QPushButton("★ Saved" if starred else "☆ Save")
        star_btn.setObjectName("LinkBtnStarred" if starred else "LinkBtn")
        star_btn.clicked.connect(lambda _, p=paper: self._toggle_star(p))
        act_row.addWidget(star_btn)

        bib_btn = QPushButton("Copy BibTeX")
        bib_btn.setObjectName("LinkBtn")
        bib_btn.clicked.connect(lambda _, p=paper: self._copy_bibtex(p))
        act_row.addWidget(bib_btn)

        if abs_box is not None:
            abs_btn = QPushButton("Full Abstract")
            abs_btn.setObjectName("LinkBtn")
            abs_btn.clicked.connect(lambda _, box=abs_box, btn=abs_btn: self._toggle_abstract(box, btn))
            act_row.addWidget(abs_btn)

        scholar_btn = QPushButton("Scholar ↗")
        scholar_btn.setObjectName("LinkBtn")
        scholar_btn.clicked.connect(lambda _, p=paper: self._open_scholar(p))
        act_row.addWidget(scholar_btn)

        act_row.addStretch()

        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setObjectName("LinkBtn")
        dismiss_btn.clicked.connect(lambda _, p=paper: self._dismiss_paper(p))
        act_row.addWidget(dismiss_btn)

        lay.addLayout(act_row)
        return card

    def _render_featured(self) -> None:
        self._clear_widget_layout(self.featured_lay)
        if not self._current_featured:
            msg = QLabel(
                "No articles matched your active Research Goals yet. Click Refresh or add a Research Goal above."
            )
            msg.setObjectName("AuthorsText")
            msg.setWordWrap(True)
            self.featured_lay.addWidget(msg)
            return

        # Lead hero card
        self.featured_lay.addWidget(self._build_article_card(self._current_featured[0], variant="hero"))

        # Up to 3 secondary feature cards in responsive grid
        secondary = self._current_featured[1:4]
        if secondary:
            grid_wrap = QWidget()
            grid = QGridLayout(grid_wrap)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(10)
            if self._wide_grid:
                for col, p in enumerate(secondary):
                    grid.addWidget(self._build_article_card(p, variant="feature"), 0, col)
                    grid.setColumnStretch(col, 1)
            else:
                for row, p in enumerate(secondary):
                    grid.addWidget(self._build_article_card(p, variant="feature"), row, 0)
            self.featured_lay.addWidget(grid_wrap)

    def _render_latest(self) -> None:
        self._clear_widget_layout(self.latest_lay)
        if not self._current_latest:
            msg = QLabel("No articles match the current journal / time filters.")
            msg.setObjectName("AuthorsText")
            msg.setWordWrap(True)
            self.latest_lay.addWidget(msg)
        else:
            for p in self._current_latest:
                self.latest_lay.addWidget(self._build_article_card(p, variant="latest"))

        remaining = max(0, self._latest_total - len(self._current_latest))
        self.load_more_btn.setVisible(remaining > 0)
        if remaining > 0:
            self.load_more_btn.setText(f"Load {min(35, remaining)} more articles ({remaining} remaining)")

    def _open_paper_link(self, paper: dict[str, Any]) -> None:
        pref = (self.cfg.get("settings") or {}).get("preferred_browser") or "system"
        target = paper.get("url") or (f"https://doi.org/{paper['doi']}" if paper.get("doi") else "")
        if not target:
            from urllib.parse import quote_plus
            target = f"https://scholar.google.com/scholar?q={quote_plus(paper.get('title') or '')}"
        open_url(target, preferred_browser=pref)
        if not paper.get("is_read"):
            self.db.update_paper_flags(paper["canonical_id"], {"is_read": True})
            self.refresh_view()

    def _open_scholar(self, paper: dict[str, Any]) -> None:
        from urllib.parse import quote_plus
        pref = (self.cfg.get("settings") or {}).get("preferred_browser") or "system"
        url = f"https://scholar.google.com/scholar?q={quote_plus(paper.get('title') or '')}"
        open_url(url, preferred_browser=pref)

    def _toggle_star(self, paper: dict[str, Any]) -> None:
        next_val = not bool(paper.get("is_starred"))
        self.db.update_paper_flags(paper["canonical_id"], {"is_starred": next_val})
        self.refresh_view()

    def _dismiss_paper(self, paper: dict[str, Any]) -> None:
        self.db.update_paper_flags(paper["canonical_id"], {"is_dismissed": True})
        self.refresh_view()

    def _copy_bibtex(self, paper: dict[str, Any]) -> None:
        bib = generate_bibtex(paper)
        cb = QApplication.clipboard()
        if cb:
            cb.setText(bib)
        self.sync_status_lbl.setText("BibTeX copied to clipboard")

    @staticmethod
    def _toggle_abstract(box: QLabel, btn: QPushButton) -> None:
        showing = box.isVisible()
        box.setVisible(not showing)
        btn.setText("Full Abstract" if showing else "Hide Abstract")

    def _open_add_paper_dialog(self) -> None:
        dlg = ManualPaperDialog(self)
        if dlg.exec_() == QDialog.Accepted and dlg.added_paper:
            self.refresh_view()
            self.sync_status_lbl.setText(f"Added & saved: {dlg.added_paper['title'][:55]}")

    def _export_saved_bibtex(self) -> None:
        bib = self.db.export_starred_bibtex()
        if not bib.strip():
            QMessageBox.information(self, "GeoPulse", "No saved papers yet to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Saved Papers BibTeX", "geopulse_saved.bib", "BibTeX Files (*.bib)"
        )
        if path:
            Path(path).write_text(bib, encoding="utf-8")
            self.sync_status_lbl.setText(f"Exported BibTeX to {Path(path).name}")

    def _open_manage_dialog(self) -> None:
        dlg = ManageDialog(self.config_manager, self)
        dlg.config_changed.connect(self._on_config_managed)
        dlg.exec_()

    def _on_config_managed(self, needs_sync: bool) -> None:
        self.cfg = self.config_manager.load_config()
        self._populate_journal_combo()
        self._rebuild_goal_chips()
        self.collector.rescore_all_papers()
        self.refresh_view()
        if needs_sync:
            self.start_sync("all")


def run_desktop_app(start_minimized: bool = False, smoke_test: bool = False) -> int:
    """Launch the native PyQt5 GeoPulse desktop application."""
    t0 = time.perf_counter()
    app = QApplication(["GeoPulse"])
    app.setApplicationName("GeoPulse")
    app.setDesktopFileName("geopulse")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    win = GeoPulseWindow(start_minimized=start_minimized or smoke_test)
    if smoke_test:
        win.show()
        app.processEvents()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        featured_n = len(win._current_featured)
        latest_n = len(win._current_latest)
        win._force_quit = True
        win.close()
        print(
            f"SMOKE_TEST_OK startup_ms={elapsed_ms:.1f} "
            f"featured={featured_n} latest={latest_n}"
        )
        return 0

    return app.exec_()
