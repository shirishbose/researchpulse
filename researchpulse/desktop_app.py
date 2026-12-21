"""Native PyQt5 desktop application for ResearchPulse."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from PyQt5.QtCore import QPoint, QRect, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QIcon, QKeySequence, QPixmap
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
from .config_manager import FIELD_SCOPES, REPO_ROOT, ConfigManager
from .db import Database, generate_bibtex
from .journal_styles import get_journal_style
from .llm_provider import (
    AI_PROVIDERS,
    get_provider_config,
    rewrite_natural_query,
    test_provider_connection,
)
from .local_ai import LocalInterestAI
from .openalex import invalidate_cache as invalidate_openalex_cache
from .query_engine import QueryEngine
from .study_search import run_live_study_search
from .summary import extract_key_finding
from .thumbnails import cache_path_for_paper, fetch_and_cache_thumbnail, paint_journal_cover_pixmap

ICON_PATH = REPO_ROOT / "scripts" / "researchpulse.svg"

THEMES: dict[str, dict[str, Any]] = {
    "paper": {
        "label": "Editorial Paper (Day)",
        "dark": False,
        "bg": "#FAF9F6",
        "card": "#FFFFFF",
        "subbar": "#F3F1EC",
        "border": "#E2E8F0",
        "text": "#0F172A",
        "body": "#334155",
        "muted": "#64748B",
        "accent": "#991B1B",
        "btn_bg": "#F8FAFC",
    },
    "white": {
        "label": "Crisp Studio White (Day)",
        "dark": False,
        "bg": "#FFFFFF",
        "card": "#FFFFFF",
        "subbar": "#F8FAFC",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "body": "#334155",
        "muted": "#64748B",
        "accent": "#0F766E",
        "btn_bg": "#F1F5F9",
    },
    "sepia": {
        "label": "Warm Sepia Study (Day)",
        "dark": False,
        "bg": "#F4ECD8",
        "card": "#FBF7EC",
        "subbar": "#EDE2C9",
        "border": "#D6C9A9",
        "text": "#2C2218",
        "body": "#433424",
        "muted": "#705D47",
        "accent": "#8C3B1A",
        "btn_bg": "#F2E7CF",
    },
    "slate": {
        "label": "Midnight Slate (Night)",
        "dark": True,
        "bg": "#0F172A",
        "card": "#1E293B",
        "subbar": "#131C2E",
        "border": "#334155",
        "text": "#F8FAFC",
        "body": "#CBD5E1",
        "muted": "#94A3B8",
        "accent": "#38BDF8",
        "btn_bg": "#0F172A",
    },
    "obsidian": {
        "label": "OLED Obsidian (Night)",
        "dark": True,
        "bg": "#05070B",
        "card": "#111622",
        "subbar": "#0B0E16",
        "border": "#263044",
        "text": "#F8FAFC",
        "body": "#CBD5E1",
        "muted": "#94A3B8",
        "accent": "#F59E0B",
        "btn_bg": "#111622",
    },
}

FONT_SCALE_OPTIONS: list[tuple[str, int]] = [
    ("Small (90%)", 90),
    ("Normal (100%)", 100),
    ("Large (112%)", 112),
    ("Extra Large (125%)", 125),
]

FORMAT_OPTIONS: list[tuple[str, str]] = [
    ("Magazine Showcase (Visual Hero + Cards)", "showcase"),
    ("Visual Grid (Uniform Multi-Column Cards)", "grid"),
    ("Compact Headlines (Dense Text List)", "compact"),
]


def build_stylesheet(theme_key: str, font_scale: int) -> str:
    """Generate dynamic QSS stylesheet for the chosen Day/Night palette and font scale."""
    t = THEMES.get(theme_key, THEMES["paper"])
    s = max(0.85, min(1.35, font_scale / 100.0))

    def px(base: float) -> int:
        return max(9, round(base * s))

    return f"""
    QMainWindow, QDialog, QWidget#CentralRoot, QWidget#ScrollContent {{
        background-color: {t['bg']};
        color: {t['text']};
        font-family: "Inter", "Segoe UI", "Ubuntu", sans-serif;
        font-size: {px(12)}px;
    }}
    QScrollArea {{
        border: none;
        background-color: {t['bg']};
    }}
    QFrame#Masthead {{
        background-color: {t['card']};
        border-bottom: 1px solid {t['border']};
    }}
    QFrame#KeywordBar {{
        background-color: {t['subbar']};
        border-bottom: 1px solid {t['border']};
    }}
    QFrame#StudyBanner {{
        background-color: {t['subbar']};
        border: 1px solid {t['accent']};
        border-radius: 6px;
    }}
    QLabel#BrandTitle {{
        font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
        font-size: {px(19)}px;
        font-weight: bold;
        color: {t['text']};
    }}
    QLabel#BrandSub {{
        font-size: {px(11)}px;
        color: {t['muted']};
    }}
    QLabel#SectionHeading {{
        font-family: "Georgia", "Liberation Serif", "Noto Serif", serif;
        font-size: {px(16)}px;
        font-weight: bold;
        color: {t['text']};
    }}
    QFrame#EditorialRule {{
        background-color: {t['border']};
        max-height: 1px;
        min-height: 1px;
    }}
    QLabel#FindingText {{
        font-size: {px(12)}px;
        color: {t['body']};
    }}
    QLabel#AuthorsText {{
        font-size: {px(11)}px;
        color: {t['muted']};
    }}
    QLabel#CitePill {{
        font-size: {px(10)}px;
        font-weight: 600;
        color: {t['muted']};
    }}
    QLabel#RelevanceTag {{
        font-size: {px(10)}px;
        font-weight: 700;
        color: {t['accent']};
    }}
    QLabel#AbstractBox {{
        font-size: {px(11.5)}px;
        color: {t['body']};
        background-color: {t['subbar']};
        border: 1px solid {t['border']};
        border-radius: 4px;
        padding: 8px;
    }}
    QPushButton#KeywordChip {{
        background-color: {t['card']};
        color: {t['body']};
        border: 1px solid {t['border']};
        border-radius: 13px;
        padding: 3px 11px;
        font-size: {px(11)}px;
    }}
    QPushButton#KeywordChip:hover {{
        border-color: {t['accent']};
        color: {t['accent']};
    }}
    QPushButton#KeywordChip:checked {{
        background-color: {t['accent']};
        color: #FFFFFF;
        border-color: {t['accent']};
        font-weight: 600;
    }}
    QPushButton#ToolBtn {{
        background-color: {t['btn_bg']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 5px;
        padding: 4px 10px;
        font-size: {px(11.5)}px;
    }}
    QPushButton#ToolBtn:hover {{
        border-color: {t['accent']};
        color: {t['accent']};
    }}
    QPushButton#ToolBtn:checked {{
        background-color: {t['accent']};
        border-color: {t['accent']};
        color: #FFFFFF;
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn {{
        background-color: {t['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 5px;
        padding: 5px 12px;
        font-size: {px(11.5)}px;
        font-weight: 600;
    }}
    QPushButton#LinkBtn {{
        background: transparent;
        border: none;
        color: {t['muted']};
        font-size: {px(10.5)}px;
        padding: 2px 5px;
    }}
    QPushButton#LinkBtn:hover {{
        color: {t['accent']};
        text-decoration: underline;
    }}
    QPushButton#LinkBtnStarred {{
        background: transparent;
        border: none;
        color: #D97706;
        font-size: {px(10.5)}px;
        font-weight: 700;
        padding: 2px 5px;
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background-color: {t['card']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 5px;
        padding: 4px 8px;
        font-size: {px(11.5)}px;
    }}
    QLineEdit:focus, QComboBox:focus {{
        border-color: {t['accent']};
    }}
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
    """Responsive wrapping layout for keyword pills."""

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


class ClickableWidgetLabel(QLabel):
    """Word-wrapped clickable headline or visual thumbnail opening the paper in browser."""

    clicked = pyqtSignal()

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, event: Any) -> None:
        if self.text():
            f = self.font()
            f.setUnderline(True)
            self.setFont(f)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        if self.text():
            f = self.font()
            f.setUnderline(False)
            self.setFont(f)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class SyncWorker(QThread):
    """Background worker for multi-source RSS/OpenAlex/Crossref updates."""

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


class StudySearchWorker(QThread):
    """Background worker for dedicated paginated live literature Study Search."""

    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(
        self,
        query: str,
        sort: str,
        field_scope: str,
        page: int = 1,
        page_size: int = 24,
        extra_vocab: set[str] | None = None,
    ) -> None:
        super().__init__()
        self.query = query
        self.sort = sort
        self.field_scope = field_scope
        self.page = max(1, int(page or 1))
        self.page_size = max(6, int(page_size or 24))
        self.extra_vocab = extra_vocab

    def run(self) -> None:
        try:
            cfg = ConfigManager()
            settings = cfg.load_config().get("settings") or {}
            qe = QueryEngine(cfg)
            active_q = self.query
            ai_cfg = get_provider_config(settings)
            if ai_cfg["provider"] != "local" and len(self.query.split()) >= 5:
                rewritten = asyncio.run(rewrite_natural_query(self.query, settings))
                if rewritten and rewritten.lower() != self.query.lower():
                    active_q = rewritten
            res = asyncio.run(
                run_live_study_search(
                    query=active_q,
                    sort=self.sort,
                    field_scope=self.field_scope,
                    limit=self.page_size,
                    query_engine=qe,
                    page=self.page,
                    extra_vocab=self.extra_vocab,
                )
            )
            if not res.get("items") and ai_cfg["provider"] != "local" and active_q == self.query:
                rewritten = asyncio.run(rewrite_natural_query(self.query, settings))
                if rewritten and rewritten.lower() != self.query.lower():
                    res = asyncio.run(
                        run_live_study_search(
                            query=rewritten,
                            sort=self.sort,
                            field_scope=self.field_scope,
                            limit=self.page_size,
                            query_engine=qe,
                            page=self.page,
                            extra_vocab=self.extra_vocab,
                        )
                    )
                    res["was_corrected"] = True
                    res["query"] = self.query
            elif active_q != self.query:
                res["was_corrected"] = True
                res["query"] = self.query
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class AITestWorker(QThread):
    """Background connectivity test for BYOK / Ollama AI providers."""

    finished_ok = pyqtSignal(bool, str)

    def __init__(self, provider: str, api_key: str, model: str, base_url: str) -> None:
        super().__init__()
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    def run(self) -> None:
        ok, msg = asyncio.run(
            test_provider_connection(self.provider, self.api_key, self.model, self.base_url)
        )
        self.finished_ok.emit(ok, msg)


class ThumbnailWorker(QThread):
    """Background worker that downloads Figure 1 / graphical abstracts in parallel."""

    thumbnail_ready = pyqtSignal(str, str)

    def __init__(self, papers: list[dict[str, Any]]) -> None:
        super().__init__()
        self.papers = papers

    def run(self) -> None:
        def _fetch_one(idx_paper: tuple[int, dict[str, Any]]) -> tuple[str, str]:
            idx, p = idx_paper
            if self.isInterruptionRequested():
                return "", ""
            cid = p.get("canonical_id") or ""
            if not cid:
                return "", ""
            path = fetch_and_cache_thumbnail(p, allow_pdf=(idx < 6))
            return (cid, str(path)) if path else ("", "")

        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(_fetch_one, (i, p)) for i, p in enumerate(self.papers)]
            for fut in as_completed(futures):
                if self.isInterruptionRequested():
                    return
                try:
                    cid, path_str = fut.result()
                    if cid and path_str:
                        self.thumbnail_ready.emit(cid, path_str)
                except Exception:
                    continue


class ManualAddWorker(QThread):
    """Background DOI/URL resolver for manually added papers."""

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


class AppearanceDialog(QDialog):
    """Live Appearance & Format Studio (theme, layout format, text scale, journal color mode)."""

    appearance_changed = pyqtSignal(dict)

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ResearchPulse — Appearance & Layout")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        lay.addWidget(QLabel("Color Palette (Day / Night):"))
        self.theme_combo = QComboBox()
        curr_theme = settings.get("theme") or "paper"
        t_idx = 0
        for idx, (k, meta) in enumerate(THEMES.items()):
            self.theme_combo.addItem(meta["label"], k)
            if k == curr_theme:
                t_idx = idx
        self.theme_combo.setCurrentIndex(t_idx)
        self.theme_combo.currentIndexChanged.connect(self._emit_update)
        lay.addWidget(self.theme_combo)

        lay.addWidget(QLabel("Card Layout Format:"))
        self.format_combo = QComboBox()
        curr_fmt = settings.get("card_format") or "showcase"
        f_idx = 0
        for idx, (label, val) in enumerate(FORMAT_OPTIONS):
            self.format_combo.addItem(label, val)
            if val == curr_fmt:
                f_idx = idx
        self.format_combo.setCurrentIndex(f_idx)
        self.format_combo.currentIndexChanged.connect(self._emit_update)
        lay.addWidget(self.format_combo)

        lay.addWidget(QLabel("Text & Card Size:"))
        self.scale_combo = QComboBox()
        curr_scale = int(settings.get("font_scale") or 100)
        s_idx = 1
        for idx, (label, val) in enumerate(FONT_SCALE_OPTIONS):
            self.scale_combo.addItem(label, val)
            if val == curr_scale:
                s_idx = idx
        self.scale_combo.setCurrentIndex(s_idx)
        self.scale_combo.currentIndexChanged.connect(self._emit_update)
        lay.addWidget(self.scale_combo)

        self.thumb_cb = QCheckBox("Show Graphical Abstracts & Journal Cover Visuals")
        self.thumb_cb.setChecked(bool(settings.get("show_thumbnails", True)))
        self.thumb_cb.toggled.connect(self._emit_update)
        lay.addWidget(self.thumb_cb)

        bottom = QHBoxLayout()
        bottom.addStretch()
        done_btn = QPushButton("Done")
        done_btn.clicked.connect(self.accept)
        bottom.addWidget(done_btn)
        lay.addLayout(bottom)

    def _emit_update(self) -> None:
        theme_key = self.theme_combo.currentData()
        is_dark = THEMES.get(theme_key, THEMES["paper"])["dark"]
        payload = {
            "theme": theme_key,
            "card_format": self.format_combo.currentData(),
            "font_scale": int(self.scale_combo.currentData()),
            "color_style": "minimal",
            "show_thumbnails": self.thumb_cb.isChecked(),
        }
        if is_dark:
            payload["last_night_theme"] = theme_key
        else:
            payload["last_day_theme"] = theme_key
        self.appearance_changed.emit(payload)


class ManageDialog(QDialog):
    """Back-panel dialog for Private Research Profile, Journals, Field Scope, and Browser."""

    config_changed = pyqtSignal(bool)

    def __init__(self, config_manager: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("ResearchPulse — Private Research Profile & Journals")
        self.resize(650, 560)
        self._lookup_worker: LookupWorker | None = None
        self._ai_test_worker: AITestWorker | None = None
        self._needs_sync = False

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self._build_profile_tab()
        self._build_journals_tab()
        self._build_ai_tab()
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

    def _build_profile_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)

        info = QLabel(
            "Private Research Goals & Followed Researchers silently rank your daily feed and remain hidden from the main screen."
        )
        info.setWordWrap(True)
        info.setObjectName("BrandSub")
        lay.addWidget(info)

        # Front bar quick keywords editor
        kw_lbl = QLabel("Front Bar Quick Keywords (comma-separated, neutral tags shown on main screen):")
        kw_lbl.setStyleSheet("font-weight: 600;")
        lay.addWidget(kw_lbl)

        kw_row = QHBoxLayout()
        cfg = self.config_manager.load_config()
        self.qk_input = QLineEdit(", ".join(cfg.get("quick_keywords", [])))
        save_qk_btn = QPushButton("Save Keywords")
        save_qk_btn.clicked.connect(self._save_quick_keywords)
        kw_row.addWidget(self.qk_input, 1)
        kw_row.addWidget(save_qk_btn)
        lay.addLayout(kw_row)

        # Add private topic goal
        add_row = QHBoxLayout()
        self.new_goal_input = QLineEdit()
        self.new_goal_input.setPlaceholderText("Add private research goal (e.g., Slab tear evidences in Tibet)")
        add_goal_btn = QPushButton("+ Add Goal")
        add_goal_btn.clicked.connect(self._add_topic_goal)
        add_row.addWidget(self.new_goal_input, 1)
        add_row.addWidget(add_goal_btn)
        lay.addLayout(add_row)

        self.goals_scroll = QScrollArea()
        self.goals_scroll.setWidgetResizable(True)
        self.goals_list_widget = QWidget()
        self.goals_list_layout = QVBoxLayout(self.goals_list_widget)
        self.goals_list_layout.setAlignment(Qt.AlignTop)
        self.goals_scroll.setWidget(self.goals_list_widget)
        lay.addWidget(self.goals_scroll, 1)

        # Follow researcher via OpenAlex
        res_hdr = QLabel("Follow a Researcher (OpenAlex Lookup):")
        res_hdr.setStyleSheet("font-weight: 600; margin-top: 4px;")
        lay.addWidget(res_hdr)

        res_row = QHBoxLayout()
        self.author_search_input = QLineEdit()
        self.author_search_input.setPlaceholderText("Search researcher name (e.g., Louis Moresi)")
        self.author_search_btn = QPushButton("Search")
        self.author_search_btn.clicked.connect(self._search_author)
        res_row.addWidget(self.author_search_input, 1)
        res_row.addWidget(self.author_search_btn)
        lay.addLayout(res_row)

        self.author_results_box = QVBoxLayout()
        lay.addLayout(self.author_results_box)

        self._reload_goals_list()
        self.tabs.addTab(tab, "Private Research Profile")

    def _save_quick_keywords(self) -> None:
        raw = [s.strip() for s in self.qk_input.text().split(",") if s.strip()]
        self.config_manager.set_quick_keywords(raw)
        QMessageBox.information(self, "ResearchPulse", "Front bar keywords updated.")

    def _reload_goals_list(self) -> None:
        self._clear_layout(self.goals_list_layout)
        cfg = self.config_manager.load_config()
        for plan in cfg.get("plans", []):
            row = QHBoxLayout()
            cb = QCheckBox(f"Topic: {plan.get('title', '')}")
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
            cb = QCheckBox(f"Author: {res.get('name', '')}{aff}")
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

        scope_row = QHBoxLayout()
        scope_row.addWidget(QLabel("Primary Academic Field Scope:"))
        self.scope_combo = QComboBox()
        curr_scope = str((self.config_manager.load_config().get("settings") or {}).get("field_scope") or "19")
        s_idx = 0
        for idx, (fid, fname) in enumerate(FIELD_SCOPES):
            self.scope_combo.addItem(fname, fid)
            if fid == curr_scope:
                s_idx = idx
        self.scope_combo.setCurrentIndex(s_idx)
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        scope_row.addWidget(self.scope_combo, 1)
        lay.addLayout(scope_row)

        search_row = QHBoxLayout()
        self.journal_search_input = QLineEdit()
        self.journal_search_input.setPlaceholderText("Add any journal via OpenAlex search (e.g., Nature, Lithos, PNAS)")
        self.journal_search_btn = QPushButton("Search")
        self.journal_search_btn.clicked.connect(self._search_journal)
        search_row.addWidget(self.journal_search_input, 1)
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
        self.tabs.addTab(tab, "Journals & Field")

    def _on_scope_changed(self) -> None:
        self.config_manager.update_settings({"field_scope": self.scope_combo.currentData()})
        self._needs_sync = True

    def _reload_journals_list(self) -> None:
        self._clear_layout(self.journals_list_layout)
        cfg = self.config_manager.load_config()
        for j in cfg.get("journals", []):
            row = QHBoxLayout()
            cb = QCheckBox(f"{j.get('name', '')} ({j.get('short_name', '')})")
            cb.setChecked(bool(j.get("enabled", True)))
            cb.toggled.connect(lambda checked, jid=j["id"]: self._toggle_item("journals", jid, checked))
            del_btn = QPushButton("Remove")
            del_btn.clicked.connect(lambda _, jid=j["id"]: self._delete_item("journals", jid))
            row.addWidget(cb, 1)
            row.addWidget(del_btn)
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
        opts = [
            ("System Default (Brave / Chrome)", "system"),
            ("Brave Browser", "brave"),
            ("Google Chrome", "chrome"),
            ("Firefox", "firefox"),
            ("Microsoft Edge", "edge"),
        ]
        curr_pref = (s.get("preferred_browser") or "system").lower()
        curr_idx = 0
        for idx, (label, val) in enumerate(opts):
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

        self.use_openalex_cb = QCheckBox(
            "Use OpenAlex (uncheck for Crossref + RSS only — zero OpenAlex daily quota)"
        )
        self.use_openalex_cb.setChecked(bool(s.get("use_openalex", True)))
        lay.addWidget(self.use_openalex_cb)

        lay.addWidget(QLabel("OpenAlex API key (optional — free 10x quota at openalex.org/settings/api):"))
        self.oa_key_input = QLineEdit(str(s.get("openalex_api_key") or ""))
        self.oa_key_input.setPlaceholderText("paste key here (optional)")
        lay.addWidget(self.oa_key_input)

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

        self.tabs.addTab(tab, "Browser & Sync")

    def _build_ai_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setAlignment(Qt.AlignTop)
        lay.setSpacing(8)
        s = self.config_manager.load_config().get("settings") or {}
        ai_cfg = get_provider_config(s)

        lay.addWidget(QLabel("AI Provider (for smart query understanding & reading assistance):"))
        prov_row = QHBoxLayout()
        self.ai_provider_combo = QComboBox()
        curr_idx = 0
        for idx, (key, meta) in enumerate(AI_PROVIDERS.items()):
            self.ai_provider_combo.addItem(meta["label"], key)
            if key == ai_cfg["provider"]:
                curr_idx = idx
        self.ai_provider_combo.setCurrentIndex(curr_idx)
        self.ai_provider_combo.currentIndexChanged.connect(self._on_ai_provider_changed)
        self.ai_get_key_btn = QPushButton("Get Key ↗")
        self.ai_get_key_btn.clicked.connect(self._open_ai_key_url)
        prov_row.addWidget(self.ai_provider_combo, 1)
        prov_row.addWidget(self.ai_get_key_btn)
        lay.addLayout(prov_row)

        self.ai_help_lbl = QLabel("")
        self.ai_help_lbl.setWordWrap(True)
        self.ai_help_lbl.setStyleSheet("color: #64748B; font-size: 11.5px;")
        lay.addWidget(self.ai_help_lbl)

        self.ai_key_lbl = QLabel("API Key (stored locally in data/user_config.yaml, never synced to Git):")
        lay.addWidget(self.ai_key_lbl)
        key_row = QHBoxLayout()
        self.ai_key_input = QLineEdit(ai_cfg["api_key"])
        self.ai_key_input.setEchoMode(QLineEdit.Password)
        self.ai_key_input.setPlaceholderText("Paste your personal API key here")
        self.ai_show_key_cb = QCheckBox("Show")
        self.ai_show_key_cb.toggled.connect(
            lambda ch: self.ai_key_input.setEchoMode(QLineEdit.Normal if ch else QLineEdit.Password)
        )
        key_row.addWidget(self.ai_key_input, 1)
        key_row.addWidget(self.ai_show_key_cb)
        lay.addLayout(key_row)

        self.ai_model_lbl = QLabel("Model Name (pick from list or type custom):")
        lay.addWidget(self.ai_model_lbl)
        self.ai_model_input = QComboBox()
        self.ai_model_input.setEditable(True)
        lay.addWidget(self.ai_model_input)

        self.ai_base_lbl = QLabel("Ollama Base URL:")
        lay.addWidget(self.ai_base_lbl)
        self.ai_base_input = QLineEdit(ai_cfg["base_url"])
        self.ai_base_input.setPlaceholderText("http://localhost:11434")
        lay.addWidget(self.ai_base_input)

        btn_row = QHBoxLayout()
        self.ai_test_btn = QPushButton("Test Connection")
        self.ai_test_btn.clicked.connect(self._test_ai_connection)
        save_ai_btn = QPushButton("Save AI Settings")
        save_ai_btn.clicked.connect(self._save_ai_settings)
        btn_row.addWidget(self.ai_test_btn)
        btn_row.addWidget(save_ai_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.ai_status_lbl = QLabel("")
        self.ai_status_lbl.setWordWrap(True)
        lay.addWidget(self.ai_status_lbl)

        self._on_ai_provider_changed(initial=True)
        self.tabs.addTab(tab, "AI Provider")

    def _on_ai_provider_changed(self, _idx: int = 0, initial: bool = False) -> None:
        prov = str(self.ai_provider_combo.currentData() or "local")
        meta = AI_PROVIDERS.get(prov, AI_PROVIDERS["local"])
        self.ai_help_lbl.setText(meta["help"])
        self.ai_get_key_btn.setVisible(bool(meta["key_url"]))
        self.ai_get_key_btn.setText("Install Ollama ↗" if prov == "ollama" else "Get Key ↗")

        needs_key = prov not in ("local", "ollama")
        self.ai_key_lbl.setVisible(needs_key)
        self.ai_key_input.setVisible(needs_key)
        self.ai_show_key_cb.setVisible(needs_key)

        show_model = prov != "local"
        self.ai_model_lbl.setVisible(show_model)
        self.ai_model_input.setVisible(show_model)
        presets = list(meta.get("models") or [meta["default_model"]])
        self.ai_model_input.clear()
        for m in presets:
            self.ai_model_input.addItem(m)
        if initial:
            saved_m = get_provider_config(self.config_manager.load_config().get("settings") or {})["model"]
            self.ai_model_input.setCurrentText(saved_m or meta["default_model"])
        else:
            self.ai_model_input.setCurrentText(meta["default_model"])

        is_ollama = prov == "ollama"
        self.ai_base_lbl.setVisible(is_ollama)
        self.ai_base_input.setVisible(is_ollama)

    def _open_ai_key_url(self) -> None:
        prov = str(self.ai_provider_combo.currentData() or "local")
        url = (AI_PROVIDERS.get(prov) or {}).get("key_url") or ""
        if url:
            pref = (self.config_manager.load_config().get("settings") or {}).get("preferred_browser") or "system"
            open_url(url, preferred_browser=pref)

    def _test_ai_connection(self) -> None:
        prov = str(self.ai_provider_combo.currentData() or "local")
        self.ai_test_btn.setEnabled(False)
        self.ai_status_lbl.setText("Testing connection…")
        self._ai_test_worker = AITestWorker(
            prov,
            self.ai_key_input.text().strip(),
            self.ai_model_input.currentText().strip(),
            self.ai_base_input.text().strip(),
        )
        self._ai_test_worker.finished_ok.connect(self._on_ai_test_done)
        self._ai_test_worker.start()

    def _on_ai_test_done(self, ok: bool, msg: str) -> None:
        self.ai_test_btn.setEnabled(True)
        color = "#15803D" if ok else "#B91C1C"
        self.ai_status_lbl.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.ai_status_lbl.setText(msg)
        if ok:
            # If auto-discovery resolved a working model name like "[gemini-2.5-flash]", reflect it in the box
            import re as _re

            m = _re.search(r"\[([A-Za-z0-9._:-]+)\]", msg)
            if m:
                self.ai_model_input.setCurrentText(m.group(1))

    def _save_ai_settings(self) -> None:
        prov = str(self.ai_provider_combo.currentData() or "local")
        self.config_manager.update_settings(
            {
                "ai_provider": prov,
                "ai_api_key": self.ai_key_input.text().strip(),
                "ai_model": self.ai_model_input.currentText().strip(),
                "ai_base_url": self.ai_base_input.text().strip() or "http://localhost:11434",
            }
        )
        QMessageBox.information(self, "ResearchPulse", f"AI provider saved ({AI_PROVIDERS[prov]['label']}).")

    def _save_prefs(self) -> None:
        self.config_manager.update_settings(
            {
                "preferred_browser": self.browser_combo.currentData(),
                "rss_poll_minutes": self.rss_spin.value(),
                "use_openalex": self.use_openalex_cb.isChecked(),
                "openalex_api_key": self.oa_key_input.text().strip(),
                "desktop_notifications": self.notify_cb.isChecked(),
                "minimize_to_tray": self.tray_cb.isChecked(),
            }
        )
        invalidate_openalex_cache()
        QMessageBox.information(self, "ResearchPulse", "Preferences saved.")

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


class ResearchPulseWindow(QMainWindow):
    """Main ResearchPulse visual research brief and live study dashboard."""

    def __init__(self, start_minimized: bool = False) -> None:
        super().__init__()
        self.config_manager = ConfigManager()
        self.db = Database()
        self.query_engine = QueryEngine(self.config_manager)
        self.collector = CollectorService(self.db, self.config_manager, self.query_engine)

        self.cfg = self.config_manager.load_config()
        settings = self.cfg.get("settings") or {}
        self.theme = settings.get("theme") or "paper"
        if self.theme not in THEMES:
            self.theme = "paper"
        self.card_format = settings.get("card_format") or "showcase"
        self.font_scale = int(settings.get("font_scale") or 100)
        self.color_style = settings.get("color_style") or "journal"
        self.show_thumbnails = bool(settings.get("show_thumbnails", True))
        self.field_scope = str(settings.get("field_scope") or "19")

        self.saved_only = False
        self.active_keyword = ""
        self.journal_id = ""
        self.days = 30
        self.sort_mode = "relevant"
        self.local_filter_q = ""
        self.page_size = 24
        self.feed_page = 1
        self._wide_grid = True
        self._force_quit = False

        # Study Search mode state
        self.study_mode = False
        self.study_data: dict[str, Any] | None = None
        self.study_sort = "relevance"
        self.study_page = 1

        self._sync_worker: SyncWorker | None = None
        self._study_worker: StudySearchWorker | None = None
        self._thumb_worker: ThumbnailWorker | None = None
        self._retired_thumb_workers: list[ThumbnailWorker] = []
        self._hot_reading_cache: list[str] | None = None
        self._vocab_cache: set[str] | None = None
        self._thumb_labels: dict[str, tuple[ClickableWidgetLabel, int, int]] = {}
        self._current_featured: list[dict[str, Any]] = []
        self._current_latest: list[dict[str, Any]] = []
        self._latest_total = 0

        self.setWindowTitle("ResearchPulse — Scientific Literature & Study Brief")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.setMinimumSize(440, 560)
        self.resize(1040, 820)

        self._build_ui()
        self._apply_appearance()
        self._setup_tray()
        self._setup_timers()

        self._wide_grid = self.width() >= 760
        self.refresh_view()

        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.quit_app)
        QShortcut(QKeySequence("F5"), self).activated.connect(lambda: self.start_sync("all"))
        QShortcut(QKeySequence("Ctrl+="), self).activated.connect(lambda: self._step_font_scale(1))
        QShortcut(QKeySequence("Ctrl+-"), self).activated.connect(lambda: self._step_font_scale(-1))

        if not start_minimized:
            self.show()

        QTimer.singleShot(2500, self.maybe_auto_sync)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Zone A1: Top Masthead
        masthead = QFrame()
        masthead.setObjectName("Masthead")
        mh_lay = QHBoxLayout(masthead)
        mh_lay.setContentsMargins(16, 9, 16, 9)
        mh_lay.setSpacing(8)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_title = QLabel("ResearchPulse")
        brand_title.setObjectName("BrandTitle")
        self.sync_status_lbl = QLabel("Visual Literature & Study Brief")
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

        self.appear_btn = QPushButton("🎨 Appearance")
        self.appear_btn.setObjectName("ToolBtn")
        self.appear_btn.clicked.connect(self._open_appearance_dialog)

        self.theme_btn = QPushButton("☾")
        self.theme_btn.setObjectName("ToolBtn")
        self.theme_btn.setToolTip("Toggle Day / Night Theme")
        self.theme_btn.clicked.connect(self._toggle_day_night)

        self.manage_btn = QPushButton("⚙ Setup")
        self.manage_btn.setObjectName("ToolBtn")
        self.manage_btn.setToolTip("Private Research Profile, Journals & Browser")
        self.manage_btn.clicked.connect(self._open_manage_dialog)

        for b in (self.refresh_btn, self.saved_btn, self.appear_btn, self.theme_btn, self.manage_btn):
            mh_lay.addWidget(b)
        main_lay.addWidget(masthead)

        # Zone A2: Neutral Keyword & Dedicated Study Search Bar (Zero Personal Goals/People)
        kw_bar = QFrame()
        kw_bar.setObjectName("KeywordBar")
        kb_lay = QVBoxLayout(kw_bar)
        kb_lay.setContentsMargins(16, 8, 16, 8)
        kb_lay.setSpacing(7)

        study_row = QHBoxLayout()
        study_row.setSpacing(6)
        self.study_input = QLineEdit()
        self.study_input.setPlaceholderText(
            "Study any topic (e.g., slab tear Myanmar, crustal thickening Arunachal) and press Enter ↵"
        )
        self.study_input.returnPressed.connect(self._trigger_study_from_input)

        self.study_scope_combo = QComboBox()
        self.study_scope_combo.addItem("My Field", "field")
        self.study_scope_combo.addItem("All Fields", "all")

        self.study_btn = QPushButton("Study Search")
        self.study_btn.setObjectName("PrimaryBtn")
        self.study_btn.clicked.connect(self._trigger_study_from_input)

        study_row.addWidget(self.study_input, 1)
        study_row.addWidget(self.study_scope_combo)
        study_row.addWidget(self.study_btn)
        kb_lay.addLayout(study_row)

        self.keywords_flow = FlowLayout(spacing=6)
        kb_lay.addLayout(self.keywords_flow)
        main_lay.addWidget(kw_bar)

        # Scroll Area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("ScrollContent")
        self.content_lay = QVBoxLayout(self.scroll_content)
        self.content_lay.setContentsMargins(18, 14, 18, 24)
        self.content_lay.setSpacing(13)

        # Live Study Banner (visible only in Study Search mode)
        self.study_banner = QFrame()
        self.study_banner.setObjectName("StudyBanner")
        sb_lay = QHBoxLayout(self.study_banner)
        sb_lay.setContentsMargins(12, 8, 12, 8)
        sb_lay.setSpacing(8)
        self.study_banner_lbl = QLabel("")
        self.study_banner_lbl.setWordWrap(True)
        sb_lay.addWidget(self.study_banner_lbl, 1)

        self.study_sort_combo = QComboBox()
        self.study_sort_combo.addItem("Best Match (Relevance)", "relevance")
        self.study_sort_combo.addItem("Year ↓ (Newest First)", "newest")
        self.study_sort_combo.addItem("Year ↑ (Oldest First)", "oldest")
        self.study_sort_combo.addItem("Most Cited Classics", "cited")
        self.study_sort_combo.currentIndexChanged.connect(self._on_study_sort_changed)
        sb_lay.addWidget(self.study_sort_combo)

        self.pin_kw_btn = QPushButton("+ Pin Keyword")
        self.pin_kw_btn.setObjectName("ToolBtn")
        self.pin_kw_btn.clicked.connect(self._toggle_pin_current_keyword)
        sb_lay.addWidget(self.pin_kw_btn)

        self.study_scholar_btn = QPushButton("Scholar ↗")
        self.study_scholar_btn.setObjectName("ToolBtn")
        self.study_scholar_btn.clicked.connect(self._open_study_scholar)
        sb_lay.addWidget(self.study_scholar_btn)

        self.back_feed_btn = QPushButton("✕ Back to Feed")
        self.back_feed_btn.setObjectName("ToolBtn")
        self.back_feed_btn.clicked.connect(self._exit_study_mode)
        sb_lay.addWidget(self.back_feed_btn)

        self.study_banner.hide()
        self.content_lay.addWidget(self.study_banner)

        # Local AI related-concept chips (shown in Study Search mode)
        self.study_related_wrap = QWidget()
        sr_lay = QHBoxLayout(self.study_related_wrap)
        sr_lay.setContentsMargins(2, 0, 2, 0)
        sr_lay.setSpacing(6)
        sr_lbl = QLabel("Related:")
        sr_lbl.setObjectName("BrandSub")
        sr_lay.addWidget(sr_lbl)
        self.study_related_flow = FlowLayout(spacing=6)
        sr_lay.addLayout(self.study_related_flow, 1)
        self.study_related_wrap.hide()
        self.content_lay.addWidget(self.study_related_wrap)

        # Zone B: Featured Section
        self.feat_section_wrap = QWidget()
        fsw_lay = QVBoxLayout(self.feat_section_wrap)
        fsw_lay.setContentsMargins(0, 0, 0, 0)
        fsw_lay.setSpacing(9)
        feat_hdr = QLabel("Featured Highlights")
        feat_hdr.setObjectName("SectionHeading")
        fsw_lay.addWidget(feat_hdr)
        rule1 = QFrame()
        rule1.setObjectName("EditorialRule")
        fsw_lay.addWidget(rule1)

        self.featured_container = QWidget()
        self.featured_lay = QVBoxLayout(self.featured_container)
        self.featured_lay.setContentsMargins(0, 0, 0, 0)
        self.featured_lay.setSpacing(10)
        fsw_lay.addWidget(self.featured_container)
        self.content_lay.addWidget(self.feat_section_wrap)

        # Zone C: Latest Journal Articles (or Study Results)
        latest_hdr_row = QHBoxLayout()
        self.latest_hdr_lbl = QLabel("Latest Journal Articles")
        self.latest_hdr_lbl.setObjectName("SectionHeading")
        self.latest_count_lbl = QLabel("")
        self.latest_count_lbl.setObjectName("BrandSub")
        latest_hdr_row.addWidget(self.latest_hdr_lbl)
        latest_hdr_row.addWidget(self.latest_count_lbl)
        latest_hdr_row.addStretch()

        self.top_prev_btn = QPushButton("← Prev")
        self.top_prev_btn.setObjectName("ToolBtn")
        self.top_prev_btn.clicked.connect(lambda: self._change_page(-1))
        self.top_prev_btn.hide()
        self.top_page_nums_lay = QHBoxLayout()
        self.top_page_nums_lay.setContentsMargins(0, 0, 0, 0)
        self.top_page_nums_lay.setSpacing(4)
        self.top_next_btn = QPushButton("Next →")
        self.top_next_btn.setObjectName("ToolBtn")
        self.top_next_btn.clicked.connect(lambda: self._change_page(1))
        self.top_next_btn.hide()
        latest_hdr_row.addWidget(self.top_prev_btn)
        latest_hdr_row.addLayout(self.top_page_nums_lay)
        latest_hdr_row.addWidget(self.top_next_btn)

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

        self.filter_bar_widget = QWidget()
        filter_row = QHBoxLayout(self.filter_bar_widget)
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(8)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Relevant & Recent", "relevant")
        self.sort_combo.addItem("For You (Local AI)", "for_you")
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

        self.local_filter_input = QLineEdit()
        self.local_filter_input.setPlaceholderText("Filter loaded articles…")
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._on_filter_changed)
        self.local_filter_input.textChanged.connect(lambda: self._filter_timer.start())

        filter_row.addWidget(self.sort_combo)
        filter_row.addWidget(self.days_combo)
        filter_row.addWidget(self.journal_combo)
        filter_row.addWidget(self.local_filter_input, 1)
        self.content_lay.addWidget(self.filter_bar_widget)

        self.latest_container = QWidget()
        self.latest_lay = QVBoxLayout(self.latest_container)
        self.latest_lay.setContentsMargins(0, 0, 0, 0)
        self.latest_lay.setSpacing(10)
        self.content_lay.addWidget(self.latest_container)

        # Pagination bar (shared across Daily Feed, Saved, and Study Search)
        self.pagination_bar = QWidget()
        pg_lay = QHBoxLayout(self.pagination_bar)
        pg_lay.setContentsMargins(0, 6, 0, 4)
        pg_lay.setSpacing(6)
        pg_lay.addStretch()
        self.prev_page_btn = QPushButton("← Prev")
        self.prev_page_btn.setObjectName("ToolBtn")
        self.prev_page_btn.clicked.connect(lambda: self._change_page(-1))
        self.page_nums_lay = QHBoxLayout()
        self.page_nums_lay.setContentsMargins(0, 0, 0, 0)
        self.page_nums_lay.setSpacing(4)
        self.page_info_lbl = QLabel("")
        self.page_info_lbl.setObjectName("BrandSub")
        self.next_page_btn = QPushButton("Next →")
        self.next_page_btn.setObjectName("ToolBtn")
        self.next_page_btn.clicked.connect(lambda: self._change_page(1))
        pg_lay.addWidget(self.prev_page_btn)
        pg_lay.addLayout(self.page_nums_lay)
        pg_lay.addWidget(self.next_page_btn)
        pg_lay.addWidget(self.page_info_lbl)
        pg_lay.addStretch()
        self.pagination_bar.hide()
        self.content_lay.addWidget(self.pagination_bar)
        self.content_lay.addStretch()

        self.scroll.setWidget(self.scroll_content)
        main_lay.addWidget(self.scroll, 1)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(80)
        self._resize_timer.timeout.connect(self._check_responsive_grid)

        self._populate_journal_combo()
        self._rebuild_keyword_chips()

    def _is_dark(self) -> bool:
        return bool(THEMES.get(self.theme, THEMES["paper"])["dark"])

    def _apply_appearance(self) -> None:
        self.setStyleSheet(build_stylesheet(self.theme, self.font_scale))
        self.theme_btn.setText("☀" if self._is_dark() else "☾")

    def _toggle_day_night(self) -> None:
        s = self.cfg.get("settings") or {}
        if self._is_dark():
            next_theme = s.get("last_day_theme") or "paper"
            if THEMES.get(next_theme, THEMES["paper"])["dark"]:
                next_theme = "paper"
        else:
            next_theme = s.get("last_night_theme") or "slate"
            if not THEMES.get(next_theme, THEMES["slate"])["dark"]:
                next_theme = "slate"
        self.theme = next_theme
        self.config_manager.update_settings({"theme": self.theme})
        self.cfg = self.config_manager.load_config()
        self._apply_appearance()
        self.refresh_view()

    def _step_font_scale(self, delta: int) -> None:
        scales = [v for _, v in FONT_SCALE_OPTIONS]
        idx = scales.index(self.font_scale) if self.font_scale in scales else 1
        new_idx = max(0, min(len(scales) - 1, idx + delta))
        if new_idx != idx:
            self.font_scale = scales[new_idx]
            self.config_manager.update_settings({"font_scale": self.font_scale})
            self._apply_appearance()
            self.refresh_view()

    def _setup_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(ICON_PATH)) if ICON_PATH.exists() else self.windowIcon()
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("ResearchPulse")
        menu = QMenu()
        show_act = QAction("Open ResearchPulse", self)
        show_act.triggered.connect(self._raise_window)
        sync_act = QAction("Refresh Feeds", self)
        sync_act.triggered.connect(lambda: self.start_sync("all"))
        quit_act = QAction("Quit ResearchPulse", self)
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
        if self._thumb_worker and self._thumb_worker.isRunning():
            self._thumb_worker.requestInterruption()
            self._thumb_worker.wait(500)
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
        self.quit_app()
        super().closeEvent(event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._resize_timer.start()

    def _check_responsive_grid(self) -> None:
        cols = self._grid_columns()
        if cols != getattr(self, "_cols", 0):
            self._cols = cols
            self._render_current_sections()

    def _setup_timers(self) -> None:
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(15 * 60 * 1000)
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
            if (datetime.now(timezone.utc) - dt).total_seconds() / 60.0 >= rss_mins:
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
        if not self.study_mode:
            self.refresh_view()
        new_n = res.get("new", 0)
        self.sync_status_lbl.setText(
            f"Updated just now · +{new_n} new" if new_n > 0 else "Updated just now"
        )

    def _on_sync_failed(self, err: str) -> None:
        self.refresh_btn.setEnabled(True)
        self.sync_status_lbl.setText(f"Sync warning: {err[:55]}")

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

    def _rebuild_keyword_chips(self) -> None:
        while self.keywords_flow.count():
            item = self.keywords_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        feed_btn = QPushButton("Daily Feed")
        feed_btn.setObjectName("KeywordChip")
        feed_btn.setCheckable(True)
        feed_btn.setChecked(not self.study_mode and not self.saved_only)
        feed_btn.clicked.connect(self._exit_study_mode)
        self.keywords_flow.addWidget(feed_btn)

        pinned_kws = list(self.cfg.get("quick_keywords", []))
        for kw in pinned_kws:
            btn = QPushButton(kw)
            btn.setObjectName("KeywordChip")
            btn.setCheckable(True)
            btn.setChecked(self.study_mode and self.active_keyword.lower() == kw.lower())
            btn.clicked.connect(lambda _, k=kw: self.start_study_search(k))
            self.keywords_flow.addWidget(btn)

        # Auto-inferred "Hot Reading" chips from local zero-API behavioral history (cached in memory)
        if self._hot_reading_cache is None:
            self._hot_reading_cache = LocalInterestAI.infer_hot_reading(
                self.db.get_recent_activity(limit=120),
                top_k=4,
                exclude={k.lower() for k in pinned_kws},
            )
        for topic in self._hot_reading_cache:
            if topic.lower() in {k.lower() for k in pinned_kws}:
                continue
            btn = QPushButton(f"🔥 {topic}")
            btn.setObjectName("KeywordChip")
            btn.setToolTip("Hot Reading — inferred locally from your recent searches & reading")
            btn.setCheckable(True)
            btn.setChecked(self.study_mode and self.active_keyword.lower() == topic.lower())
            btn.clicked.connect(lambda _, k=topic: self.start_study_search(k))
            self.keywords_flow.addWidget(btn)

    def _trigger_study_from_input(self) -> None:
        q = self.study_input.text().strip()
        if q:
            self.start_study_search(q, page=1)

    def start_study_search(self, query: str, page: int = 1) -> None:
        q = (query or "").strip()
        if not q:
            return
        page = max(1, int(page or 1))
        self.study_mode = True
        self.saved_only = False
        self.saved_btn.setChecked(False)
        self.active_keyword = q
        self.study_page = page
        self.study_input.setText(q)
        if page == 1:
            self.db.log_activity("search", query_text=q)
            self._hot_reading_cache = None
        self._rebuild_keyword_chips()

        self.study_btn.setEnabled(False)
        self.study_banner.show()
        self.study_related_wrap.hide()
        self.study_banner_lbl.setText(f'Searching live literature for "{q}" (Page {page})…')
        self.feat_section_wrap.hide()
        self.filter_bar_widget.hide()
        self.pagination_bar.hide()
        self.latest_hdr_lbl.setText("Study Results")
        self.latest_count_lbl.setText("")

        scope_choice = self.study_scope_combo.currentData()
        eff_scope = self.field_scope if scope_choice == "field" else "all"
        if self._vocab_cache is None:
            self._vocab_cache = self.db.get_vocabulary_terms(limit=1000)
        extra_vocab = self._vocab_cache
        self._study_worker = StudySearchWorker(
            q, self.study_sort, eff_scope, page=page, page_size=self.page_size, extra_vocab=extra_vocab
        )
        self._study_worker.finished_ok.connect(self._on_study_results)
        self._study_worker.failed.connect(self._on_study_failed)
        self._study_worker.start()

    def _on_study_results(self, data: dict[str, Any]) -> None:
        self.study_btn.setEnabled(True)
        self.study_data = data
        eff_q = data.get("effective_query") or self.active_keyword
        items = data.get("items") or []
        page = int(data.get("page") or 1)
        total_est = int(data.get("total_count") or len(items))
        self.study_page = page
        if data.get("error"):
            self.study_banner_lbl.setText(data["error"])
            self._current_latest = []
            self._latest_total = 0
            self._render_current_sections()
            return
        if data.get("interpretation"):
            self.study_banner_lbl.setText(f"Interpreted as: {data['interpretation']} · Page {page}")
        elif data.get("was_corrected"):
            self.study_banner_lbl.setText(
                f'Showing results for "{eff_q}" (corrected from "{data.get("query")}") · Page {page}'
            )
        else:
            self.study_banner_lbl.setText(f'Study topic: "{eff_q}" · Page {page}')

        pinned = any(k.lower() == eff_q.lower() for k in self.cfg.get("quick_keywords", []))
        self.pin_kw_btn.setText("✓ Pinned" if pinned else "+ Pin Keyword")
        if total_est > len(items) and total_est <= 25000:
            self.latest_count_lbl.setText(f"· {len(items)} shown (Page {page} · ~{total_est:,} matches)")
        else:
            self.latest_count_lbl.setText(f"· {len(items)} manuscripts on Page {page}")

        # Populate Local AI related-concept chips from returned papers
        while self.study_related_flow.count():
            it = self.study_related_flow.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        related = LocalInterestAI.suggest_related_keywords(eff_q, items, top_k=4)
        for rel in related:
            rbtn = QPushButton(rel)
            rbtn.setObjectName("KeywordChip")
            rbtn.clicked.connect(lambda _, k=rel: self.start_study_search(k, page=1))
            self.study_related_flow.addWidget(rbtn)
        self.study_related_wrap.setVisible(bool(related))

        self._current_latest = items
        self._latest_total = total_est
        self._render_current_sections()
        self.scroll.verticalScrollBar().setValue(0)

    def _on_study_failed(self, err: str) -> None:
        self.study_btn.setEnabled(True)
        self.study_banner_lbl.setText(f"Study search error: {err}")

    def _on_study_sort_changed(self) -> None:
        self.study_sort = self.study_sort_combo.currentData() or "relevance"
        if self.study_mode and self.active_keyword:
            self.start_study_search(self.active_keyword, page=1)

    def _toggle_pin_current_keyword(self) -> None:
        eff_q = (self.study_data or {}).get("effective_query") or self.active_keyword
        if not eff_q:
            return
        curr = list(self.cfg.get("quick_keywords", []))
        exists = [k for k in curr if k.lower() == eff_q.lower()]
        if exists:
            updated = [k for k in curr if k.lower() != eff_q.lower()]
        else:
            updated = curr + [eff_q]
        self.config_manager.set_quick_keywords(updated)
        self.cfg = self.config_manager.load_config()
        self.pin_kw_btn.setText("✓ Pinned" if not exists else "+ Pin Keyword")
        self._rebuild_keyword_chips()

    def _open_study_scholar(self) -> None:
        url = (self.study_data or {}).get("scholar_url") or (
            f"https://scholar.google.com/scholar?q={quote_plus(self.active_keyword)}"
        )
        pref = (self.cfg.get("settings") or {}).get("preferred_browser") or "system"
        open_url(url, preferred_browser=pref)

    def _exit_study_mode(self) -> None:
        self.study_mode = False
        self.saved_only = False
        self.saved_btn.setChecked(False)
        self.active_keyword = ""
        self.feed_page = 1
        self.study_banner.hide()
        self.study_related_wrap.hide()
        self.filter_bar_widget.show()
        self.latest_hdr_lbl.setText("Latest Journal Articles")
        self._rebuild_keyword_chips()
        self.refresh_view()

    def _toggle_saved_view(self, checked: bool) -> None:
        self.study_mode = False
        self.study_banner.hide()
        self.study_related_wrap.hide()
        self.saved_only = checked
        self.feed_page = 1
        self._rebuild_keyword_chips()
        self.refresh_view()

    def _on_filter_changed(self) -> None:
        self.sort_mode = self.sort_combo.currentData() or "relevant"
        self.days = int(self.days_combo.currentData() or 0)
        self.journal_id = self.journal_combo.currentData() or ""
        self.local_filter_q = self.local_filter_input.text().strip()
        self.feed_page = 1
        self.refresh_view()

    def _goto_page(self, target_page: int) -> None:
        target = max(1, min(25, int(target_page or 1)))
        if self.study_mode:
            if target != self.study_page and self.active_keyword:
                self.start_study_search(self.active_keyword, page=target)
        else:
            total_pages = max(1, math.ceil(self._latest_total / self.page_size))
            target = max(1, min(total_pages, target))
            if target != self.feed_page:
                self.feed_page = target
                self.refresh_view()
                self.scroll.verticalScrollBar().setValue(0)

    def _change_page(self, delta: int) -> None:
        cur = self.study_page if self.study_mode else self.feed_page
        self._goto_page(cur + delta)

    def _rebuild_page_buttons(self, cur_page: int, max_page: int, show: bool) -> None:
        for lay in (self.top_page_nums_lay, self.page_nums_lay):
            while lay.count():
                it = lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
        if not show:
            return
        # Show a 5-page sliding window (e.g. 1 2 3 4 5, then 3 4 5 6 7, ...)
        window = 5
        start = max(1, cur_page - 2)
        end = min(max_page, start + window - 1)
        start = max(1, end - window + 1)
        for lay in (self.top_page_nums_lay, self.page_nums_lay):
            for pnum in range(start, end + 1):
                btn = QPushButton(str(pnum))
                btn.setObjectName("PrimaryBtn" if pnum == cur_page else "ToolBtn")
                btn.setFixedWidth(34)
                btn.setEnabled(pnum != cur_page)
                btn.clicked.connect(lambda _, n=pnum: self._goto_page(n))
                lay.addWidget(btn)

    def refresh_view(self) -> None:
        if self.study_mode:
            self._render_current_sections()
            return

        goal_arg = "saved" if self.saved_only else ""
        offset = (self.feed_page - 1) * self.page_size
        data = self.db.get_featured_and_latest(
            goal_filter=goal_arg,
            journal_id=self.journal_id,
            days=self.days,
            sort=self.sort_mode,
            q=self.local_filter_q,
            limit=self.page_size,
            offset=offset,
            max_featured=4,
        )
        if (
            data["latest_total"] == 0
            and data["all_total"] > 0
            and self.days == 30
            and not self.local_filter_q
            and not self.journal_id
            and not self.saved_only
        ):
            self.days_combo.blockSignals(True)
            self.days_combo.setCurrentIndex(3)
            self.days_combo.blockSignals(False)
            self.days = 0
            self.feed_page = 1
            data = self.db.get_featured_and_latest(
                goal_filter=goal_arg,
                journal_id=self.journal_id,
                days=0,
                sort=self.sort_mode,
                q=self.local_filter_q,
                limit=self.page_size,
                offset=0,
                max_featured=4,
            )

        self._current_featured = data["featured"]
        self._current_latest = data["latest"]
        self._latest_total = data["latest_total"]

        self.saved_btn.setText(f"Saved ★ ({data['saved_count']})")
        self.latest_hdr_lbl.setText("Saved Papers ★" if self.saved_only else "Latest Journal Articles")
        self.latest_count_lbl.setText(f"· {self._latest_total} articles")
        last = self.db.get_last_sync()
        if last and not (self._sync_worker and self._sync_worker.isRunning()):
            self.sync_status_lbl.setText(
                f"{_format_relative_sync(last.get('synced_at'))} · {data['all_total']} articles indexed"
            )

        self.feat_section_wrap.setVisible(
            not self.saved_only and self.card_format == "showcase" and bool(self._current_featured)
        )
        self._render_current_sections()

    def _render_current_sections(self) -> None:
        self._thumb_labels.clear()
        if self.feat_section_wrap.isVisible():
            self._render_featured()
        self._render_latest()
        self._schedule_thumbnail_fetches()

    def _schedule_thumbnail_fetches(self) -> None:
        if not self.show_thumbnails or self.card_format == "compact":
            return
        if self._thumb_worker and self._thumb_worker.isRunning():
            self._thumb_worker.requestInterruption()
            self._retired_thumb_workers = [w for w in self._retired_thumb_workers if w.isRunning()]
            self._retired_thumb_workers.append(self._thumb_worker)

        need_fetch: list[dict[str, Any]] = []
        seen: set[str] = set()
        pool = (self._current_featured if self.feat_section_wrap.isVisible() else []) + self._current_latest
        for p in pool:
            cid = p.get("canonical_id") or ""
            if not cid or cid in seen or cid not in self._thumb_labels:
                continue
            seen.add(cid)
            cp = cache_path_for_paper(cid)
            if not cp.exists():
                need_fetch.append(p)
            if len(need_fetch) >= 24:
                break

        if need_fetch:
            self._thumb_worker = ThumbnailWorker(need_fetch)
            self._thumb_worker.thumbnail_ready.connect(self._on_thumbnail_ready)
            self._thumb_worker.start()

    def _on_thumbnail_ready(self, cid: str, path_str: str) -> None:
        entry = self._thumb_labels.get(cid)
        if not entry:
            return
        lbl, tw, th = entry
        pm = QPixmap(path_str)
        if not pm.isNull():
            lbl.setPixmap(pm.scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    @staticmethod
    def _clear_widget_layout(lay: QLayout) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
            elif item.layout():
                ResearchPulseWindow._clear_widget_layout(item.layout())

    def _card_font(self, base_px: float, serif: bool, bold: bool = True) -> QFont:
        scaled = max(10, round(base_px * self.font_scale / 100.0))
        family = "Georgia" if serif else "Inter"
        f = QFont(family)
        f.setPixelSize(scaled)
        f.setBold(bold)
        return f

    def _grid_columns(self) -> int:
        w = self.width()
        if self.card_format == "compact":
            return 1
        if self.card_format == "grid":
            return 2 if w >= 760 else 1
        return 3 if w >= 1000 else (2 if w >= 680 else 1)

    def _card_image_size(self, cols: int) -> tuple[int, int]:
        avail = (self.width() - 36 - 12 * (cols - 1)) // max(1, cols) - 28
        height = 200 if self.card_format == "grid" else 150
        return max(170, avail), height

    def _build_article_card(self, paper: dict[str, Any], tw: int, th: int) -> QFrame:
        t = THEMES.get(self.theme, THEMES["paper"])
        style = get_journal_style(paper.get("journal") or "", paper.get("issn") or "", color_style="minimal")
        compact = self.card_format == "compact"

        card = QFrame()
        card.setObjectName("PaperCard")
        card.setStyleSheet(
            f"QFrame#PaperCard {{ background-color: {t['card']}; border: 1px solid {t['border']}; "
            f"border-radius: 4px; }} QLabel {{ border: none; background: transparent; }}"
        )
        outer = QVBoxLayout(card)
        outer.setContentsMargins(14, 14, 14, 10)
        outer.setSpacing(8)

        finding = extract_key_finding(
            paper.get("abstract") or "", matched_terms=paper.get("matched_terms") or [], max_chars=260
        )

        # Image (graphical abstract / Figure 1 / cover tile) - clicking opens the paper
        if self.show_thumbnails and not compact:
            thumb = ClickableWidgetLabel()
            thumb.setFixedHeight(th)
            thumb.setMinimumWidth(0)
            thumb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            thumb.setAlignment(Qt.AlignCenter)
            thumb.clicked.connect(lambda p=paper: self._open_paper_link(p))
            if finding:
                thumb.setToolTip(finding)
            cid = paper.get("canonical_id") or ""
            cached = cache_path_for_paper(cid) if cid else None
            pm = QPixmap(str(cached)) if cached and cached.exists() else QPixmap()
            if not pm.isNull():
                thumb.setPixmap(pm.scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                thumb.setPixmap(paint_journal_cover_pixmap(paper, style, tw, th, dark_mode=self._is_dark()))
                if cid:
                    self._thumb_labels[cid] = (thumb, tw, th)
            outer.addWidget(thumb)

        # Bold underlined title - clicking the name opens the paper
        title = ClickableWidgetLabel(paper.get("title") or "Untitled")
        title.setWordWrap(True)
        title.setMinimumWidth(0)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        f = self._card_font(14.5, serif=False, bold=True)
        f.setUnderline(True)
        title.setFont(f)
        colour = t["muted"] if paper.get("is_read") else t["text"]
        title.setStyleSheet(f"color: {colour};")
        if finding:
            title.setToolTip(finding)
        title.clicked.connect(lambda p=paper: self._open_paper_link(p))
        outer.addWidget(title)

        # Authors
        authors = paper.get("authors") or []
        if authors:
            auth = QLabel(", ".join(authors[:6]) + (" et al." if len(authors) > 6 else ""))
            auth.setObjectName("AuthorsText")
            auth.setWordWrap(True)
            auth.setMinimumWidth(0)
            auth.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            outer.addWidget(auth)

        # Meta line: Journal | date | citations      Save
        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        bits = [(paper.get("journal") or "Preprint"), _format_pub_date(paper.get("pub_date") or "")]
        cites = int(paper.get("cited_by_count") or 0)
        if cites > 0:
            bits.append(f"Cited {cites}")
        meta = QLabel("  |  ".join(bits))
        meta.setObjectName("CitePill")
        meta.setWordWrap(True)
        meta.setMinimumWidth(0)
        meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        meta_row.addWidget(meta, 1)

        starred = bool(paper.get("is_starred"))
        star_btn = QPushButton("★ Saved" if starred else "☆ Save")
        star_btn.setObjectName("LinkBtnStarred" if starred else "LinkBtn")
        star_btn.clicked.connect(lambda _, p=paper: self._toggle_star(p))
        meta_row.addWidget(star_btn, 0, Qt.AlignRight)
        outer.addLayout(meta_row)
        return card

    def _fill_grid(self, layout: QVBoxLayout, papers: list[dict[str, Any]]) -> None:
        cols = self._grid_columns()
        tw, th = self._card_image_size(cols)
        wrap = QWidget()
        grid = QGridLayout(wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        for idx, p in enumerate(papers):
            r, c = divmod(idx, cols)
            grid.addWidget(self._build_article_card(p, tw, th), r, c, Qt.AlignTop)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        layout.addWidget(wrap)

    def _render_featured(self) -> None:
        self._clear_widget_layout(self.featured_lay)
        if self._current_featured:
            self._fill_grid(self.featured_lay, self._current_featured[:3])

    def _render_latest(self) -> None:
        self._clear_widget_layout(self.latest_lay)
        if not self._current_latest:
            msg = QLabel("No articles match the current view or study query.")
            msg.setObjectName("AuthorsText")
            msg.setWordWrap(True)
            self.latest_lay.addWidget(msg)
        else:
            self._fill_grid(self.latest_lay, self._current_latest)

        if self.study_mode:
            page = int((self.study_data or {}).get("page") or self.study_page or 1)
            has_next = bool((self.study_data or {}).get("has_next"))
            total_est = int((self.study_data or {}).get("total_count") or 0)
            show_pg = page > 1 or has_next
            self.pagination_bar.setVisible(show_pg)
            self.top_prev_btn.setVisible(show_pg)
            self.top_next_btn.setVisible(show_pg)
            if show_pg:
                self.prev_page_btn.setEnabled(page > 1)
                self.next_page_btn.setEnabled(has_next)
                self.top_prev_btn.setEnabled(page > 1)
                self.top_next_btn.setEnabled(has_next)
                if total_est > 0 and total_est <= 25000:
                    max_p = max(page, min(25, math.ceil(total_est / self.page_size)))
                else:
                    max_p = max(page + (4 if has_next else 0), 5 if has_next else page)
                    max_p = min(25, max_p)
                self._rebuild_page_buttons(page, max_p, True)
                self.page_info_lbl.setText(f"  of {max_p}+" if has_next and max_p < 25 else f"  of {max_p}")
            else:
                self._rebuild_page_buttons(1, 1, False)
        else:
            total_pages = max(1, math.ceil(self._latest_total / self.page_size))
            show_pg = total_pages > 1
            self.pagination_bar.setVisible(show_pg)
            self.top_prev_btn.setVisible(show_pg)
            self.top_next_btn.setVisible(show_pg)
            if show_pg:
                self.prev_page_btn.setEnabled(self.feed_page > 1)
                self.next_page_btn.setEnabled(self.feed_page < total_pages)
                self.top_prev_btn.setEnabled(self.feed_page > 1)
                self.top_next_btn.setEnabled(self.feed_page < total_pages)
                self._rebuild_page_buttons(self.feed_page, total_pages, True)
                self.page_info_lbl.setText(f"  ·  {self._latest_total} articles")
            else:
                self._rebuild_page_buttons(1, 1, False)

    def _open_paper_link(self, paper: dict[str, Any]) -> None:
        pref = (self.cfg.get("settings") or {}).get("preferred_browser") or "system"
        target = paper.get("url") or (f"https://doi.org/{paper['doi']}" if paper.get("doi") else "")
        if not target:
            target = f"https://scholar.google.com/scholar?q={quote_plus(paper.get('title') or '')}"
        open_url(target, preferred_browser=pref)
        self.db.log_activity(
            "open",
            paper_id=paper.get("canonical_id") or "",
            text_blob=f"{paper.get('title') or ''} {(paper.get('abstract') or '')[:350]}",
        )
        self._hot_reading_cache = None
        if not paper.get("is_read"):
            paper["is_read"] = True
            if self.db.get_paper(paper["canonical_id"]):
                self.db.update_paper_flags(paper["canonical_id"], {"is_read": True})
            if not self.study_mode:
                self.refresh_view()
        self._rebuild_keyword_chips()

    def _open_scholar(self, paper: dict[str, Any]) -> None:
        pref = (self.cfg.get("settings") or {}).get("preferred_browser") or "system"
        url = f"https://scholar.google.com/scholar?q={quote_plus(paper.get('title') or '')}"
        open_url(url, preferred_browser=pref)

    def _toggle_star(self, paper: dict[str, Any]) -> None:
        next_val = not bool(paper.get("is_starred"))
        paper["is_starred"] = next_val
        if next_val:
            self.db.log_activity(
                "save",
                paper_id=paper.get("canonical_id") or "",
                text_blob=f"{paper.get('title') or ''} {(paper.get('abstract') or '')[:350]}",
            )
            self._hot_reading_cache = None
        if self.db.get_paper(paper["canonical_id"]):
            self.db.update_paper_flags(paper["canonical_id"], {"is_starred": next_val})
        elif next_val:
            saved_copy = dict(paper)
            saved_copy["is_starred"] = True
            self.db.upsert_paper(saved_copy)
        self._rebuild_keyword_chips()
        if self.study_mode:
            self._render_current_sections()
            data = self.db.get_featured_and_latest(days=0, limit=1)
            self.saved_btn.setText(f"Saved ★ ({data['saved_count']})")
        else:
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
            QMessageBox.information(self, "ResearchPulse", "No saved papers yet to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Saved Papers BibTeX", "researchpulse_saved.bib", "BibTeX Files (*.bib)"
        )
        if path:
            Path(path).write_text(bib, encoding="utf-8")
            self.sync_status_lbl.setText(f"Exported BibTeX to {Path(path).name}")

    def _open_appearance_dialog(self) -> None:
        dlg = AppearanceDialog(self.cfg.get("settings") or {}, self)
        dlg.appearance_changed.connect(self._on_appearance_changed)
        dlg.exec_()

    def _on_appearance_changed(self, updates: dict[str, Any]) -> None:
        self.theme = updates["theme"]
        self.card_format = updates["card_format"]
        self.font_scale = updates["font_scale"]
        self.color_style = updates["color_style"]
        self.show_thumbnails = updates["show_thumbnails"]
        self.config_manager.update_settings(updates)
        self.cfg = self.config_manager.load_config()
        self._apply_appearance()
        self.refresh_view()

    def _open_manage_dialog(self) -> None:
        dlg = ManageDialog(self.config_manager, self)
        dlg.config_changed.connect(self._on_config_managed)
        dlg.exec_()

    def _on_config_managed(self, needs_sync: bool) -> None:
        self.cfg = self.config_manager.load_config()
        self.field_scope = str((self.cfg.get("settings") or {}).get("field_scope") or "19")
        self._populate_journal_combo()
        self._rebuild_keyword_chips()
        self.collector.rescore_all_papers()
        self.refresh_view()
        if needs_sync:
            self.start_sync("all")


def run_desktop_app(start_minimized: bool = False, smoke_test: bool = False) -> int:
    """Launch the native PyQt5 ResearchPulse desktop application."""
    t0 = time.perf_counter()
    app = QApplication(["ResearchPulse"])
    app.setApplicationName("ResearchPulse")
    app.setDesktopFileName("researchpulse")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    win = ResearchPulseWindow(start_minimized=start_minimized or smoke_test)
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
