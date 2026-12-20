"""Graphical abstract / Figure 1 extraction, disk caching, and journal cover tile painting."""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap

from .config_manager import DATA_DIR
from .journal_styles import JournalStyle

THUMB_DIR = DATA_DIR / "thumbnails"
BAD_IMAGE_RE = re.compile(
    r"(?:rss\.gif|journal-banners|logo|avatar|pixel|1x1|orcid|badge|icon|spacer|default|placeholder)",
    re.IGNORECASE,
)
SPRINGER_DOI_RE = re.compile(
    r"^10\.(1038|1007)/s(\d+)-0?(\d{2})-0*(\d+)-\w",
    re.IGNORECASE,
)
ARXIV_ID_RE = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", re.IGNORECASE)
PAYWALLED_HTML_HOSTS = (
    "sciencedirect.com",
    "elsevier.com",
    "onlinelibrary.wiley.com",
    "academic.oup.com",
    "doi.org",
    "tandfonline.com",
)
STOP_TITLE_WORDS = {
    "a", "an", "and", "the", "of", "in", "on", "for", "from", "with", "to", "by", "as",
    "using", "new", "study", "analysis", "implications", "insights", "constraints", "evidence",
    "based", "across", "beneath", "during", "between", "through", "into", "under", "toward",
}


def build_deterministic_figure_url(doi: str, url: str = "") -> str:
    """Build deterministic CDN Figure 1 URL for SpringerNature / Nature Portfolio DOIs."""
    clean_doi = (doi or "").strip()
    m = SPRINGER_DOI_RE.match(clean_doi)
    if m:
        _pub, jnum, yy, anum = m.groups()
        yyyy = f"20{yy}"
        doi_enc = clean_doi.replace("/", "%2F")
        return (
            f"https://media.springernature.com/m685/springer-static/image/"
            f"art%3A{doi_enc}/MediaObjects/{jnum}_{yyyy}_{anum}_Fig1_HTML.png"
        )
    return ""


def extract_rss_image_url(entry: Any, raw_html: str) -> str:
    """Extract a valid graphical abstract / TOC thumbnail URL from an RSS entry."""
    candidates: list[str] = []
    for mc in entry.get("media_content") or []:
        if isinstance(mc, dict) and mc.get("url"):
            candidates.append(str(mc["url"]))
    for mt in entry.get("media_thumbnail") or []:
        if isinstance(mt, dict) and mt.get("url"):
            candidates.append(str(mt["url"]))
    for lk in entry.get("links") or []:
        if isinstance(lk, dict) and (lk.get("type") or "").startswith("image/") and lk.get("href"):
            candidates.append(str(lk["href"]))
    if raw_html:
        candidates.extend(re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', raw_html, flags=re.IGNORECASE))

    for url in candidates:
        u = url.strip()
        if u.startswith(("http://", "https://")) and not BAD_IMAGE_RE.search(u):
            return u
    return ""


def cache_path_for_paper(canonical_id: str) -> Path:
    """Return local PNG cache path for a paper thumbnail."""
    digest = hashlib.sha1((canonical_id or "paper").encode("utf-8")).hexdigest()[:18]
    return THUMB_DIR / f"{digest}.png"


def _save_valid_image(raw_bytes: bytes, dest: Path) -> Path | None:
    img = QImage.fromData(raw_bytes)
    if img.isNull() or img.width() < 120 or img.height() < 80:
        return None
    scaled = img.scaled(380, 250, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if scaled.save(str(dest), "PNG"):
        return dest
    return None


def fetch_and_cache_thumbnail(paper: dict[str, Any]) -> Path | None:
    """Download and cache a paper's graphical abstract or Figure 1 (call off GUI thread)."""
    cid = paper.get("canonical_id") or ""
    if not cid:
        return None
    dest = cache_path_for_paper(cid)
    if dest.exists():
        return dest
    miss_path = dest.with_suffix(".miss")
    if miss_path.exists():
        return None

    candidates: list[str] = []
    img_url = (paper.get("image_url") or "").strip()
    if not img_url and paper.get("doi"):
        img_url = build_deterministic_figure_url(paper["doi"], paper.get("url") or "")

    if img_url:
        candidates.append(img_url)
        if img_url.endswith("_Fig1_HTML.png"):
            candidates.append(img_url[:-4] + ".jpg")
            candidates.append(img_url[:-4] + ".webp")

    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ResearchPulse/1.0"}
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True, headers=headers) as client:
            for cand in candidates:
                try:
                    resp = client.get(cand)
                    if resp.status_code == 200 and resp.content:
                        saved = _save_valid_image(resp.content, dest)
                        if saved:
                            return saved
                except Exception:
                    continue

            # Try arXiv HTML first figure
            paper_url = (paper.get("url") or "").strip()
            arxiv_m = ARXIV_ID_RE.search(paper_url)
            if arxiv_m:
                aid = arxiv_m.group(1)
                html_base = f"https://arxiv.org/html/{aid}/"
                try:
                    ar = client.get(f"https://arxiv.org/html/{aid}")
                    if ar.status_code == 200:
                        imgs = re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', ar.text, flags=re.IGNORECASE)
                        for src in imgs:
                            if BAD_IMAGE_RE.search(src):
                                continue
                            full_src = urljoin(html_base, src)
                            ir = client.get(full_src)
                            if ir.status_code == 200:
                                saved = _save_valid_image(ir.content, dest)
                                if saved:
                                    return saved
                except Exception:
                    pass

            # Try open-access og:image if not on paywalled publisher host
            if paper_url.startswith(("http://", "https://")) and not any(
                h in paper_url.lower() for h in PAYWALLED_HTML_HOSTS
            ):
                try:
                    pr = client.get(paper_url)
                    if pr.status_code == 200:
                        snippet = pr.text[:160000]
                        og_urls = re.findall(
                            r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
                            snippet,
                            flags=re.IGNORECASE,
                        )
                        if not og_urls:
                            og_urls = re.findall(
                                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
                                snippet,
                                flags=re.IGNORECASE,
                            )
                        for og in og_urls:
                            if BAD_IMAGE_RE.search(og):
                                continue
                            ir = client.get(urljoin(paper_url, og))
                            if ir.status_code == 200:
                                saved = _save_valid_image(ir.content, dest)
                                if saved:
                                    return saved
                except Exception:
                    pass
    except Exception:
        pass

    dest.parent.mkdir(parents=True, exist_ok=True)
    miss_path.touch(exist_ok=True)
    return None


def _extract_cover_tags(paper: dict[str, Any]) -> list[str]:
    terms = [str(t).strip() for t in (paper.get("matched_terms") or []) if len(str(t).strip()) >= 2]
    tags: list[str] = []
    for t in terms:
        if t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
        if len(tags) >= 3:
            return tags

    words = re.findall(r"[A-Za-z0-9\-]{4,}", paper.get("title") or "")
    for w in words:
        if w.lower() not in STOP_TITLE_WORDS and w.lower() not in {x.lower() for x in tags}:
            tags.append(w)
        if len(tags) >= 3:
            break
    return tags


def paint_journal_cover_pixmap(
    paper: dict[str, Any],
    style: JournalStyle,
    width: int = 210,
    height: int = 132,
    dark_mode: bool = False,
) -> QPixmap:
    """Render an instant high-DPI journal-branded visual cover tile when no figure is available."""
    pm = QPixmap(width, height)
    pm.fill(Qt.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)

    bg_color = QColor(style.tint_dark if dark_mode else style.tint_light)
    accent = QColor(style.primary)
    border_col = QColor(accent)
    border_col.setAlpha(95)

    rect = QRectF(0.5, 0.5, width - 1.0, height - 1.0)
    clip_path = QPainterPath()
    clip_path.addRoundedRect(rect, 6.0, 6.0)
    painter.setClipPath(clip_path)

    # Background & subtle border
    painter.fillRect(rect, bg_color)

    # Top journal masthead band
    band_h = 28.0
    painter.fillRect(QRectF(0, 0, width, band_h), accent)

    painter.setPen(QColor(style.badge_fg))
    mono_font = QFont("Sans Serif", 9, QFont.Bold)
    painter.setFont(mono_font)
    painter.drawText(QRectF(10, 0, width - 60, band_h), Qt.AlignVCenter | Qt.AlignLeft, style.monogram)

    pub_date = (paper.get("pub_date") or "")[:4] or "2026"
    yr_font = QFont("Sans Serif", 8, QFont.DemiBold)
    painter.setFont(yr_font)
    painter.drawText(QRectF(width - 54, 0, 44, band_h), Qt.AlignVCenter | Qt.AlignRight, pub_date)

    # Decorative scientific waveform / contour curves
    wave_col = QColor(accent)
    wave_col.setAlpha(42 if dark_mode else 34)
    painter.setPen(QPen(wave_col, 1.5))
    for offset_y, amp, freq in ((height * 0.62, 11.0, 0.055), (height * 0.74, 7.0, 0.08)):
        wave_path = QPainterPath()
        for x in range(0, width + 4, 4):
            y = offset_y + math.sin(x * freq + offset_y) * amp * math.exp(-((x - width * 0.5) ** 2) / (2 * (width * 0.35) ** 2))
            if x == 0:
                wave_path.moveTo(x, y)
            else:
                wave_path.lineTo(x, y)
        painter.drawPath(wave_path)

    # Topic keyword mini-pills
    tags = _extract_cover_tags(paper)
    tag_font = QFont("Sans Serif", 8, QFont.DemiBold)
    painter.setFont(tag_font)
    fm = painter.fontMetrics()
    x_pos = 10.0
    y_pos = band_h + 10.0
    pill_bg = QColor("#FFFFFF" if not dark_mode else "#0F172A")
    pill_bg.setAlpha(210 if not dark_mode else 195)
    pill_text = QColor("#1E293B" if not dark_mode else "#E2E8F0")

    for tag in tags:
        txt = tag[:18]
        tw = fm.horizontalAdvance(txt) + 14
        if x_pos + tw > width - 10:
            x_pos = 10.0
            y_pos += 23.0
        if y_pos + 20 > height - 24:
            break
        pill_rect = QRectF(x_pos, y_pos, tw, 19.0)
        painter.setPen(QPen(border_col, 1.0))
        painter.setBrush(pill_bg)
        painter.drawRoundedRect(pill_rect, 4.0, 4.0)
        painter.setPen(pill_text)
        painter.drawText(pill_rect, Qt.AlignCenter, txt)
        x_pos += tw + 5.0

    # Bottom citation or visual label
    cites = int(paper.get("cited_by_count") or 0)
    footer_txt = f"Cited by {cites}" if cites > 0 else "Journal Cover"
    painter.setPen(QColor("#64748B" if not dark_mode else "#94A3B8"))
    painter.setFont(QFont("Sans Serif", 7))
    painter.drawText(QRectF(10, height - 20, width - 20, 14), Qt.AlignVCenter | Qt.AlignRight, footer_txt)

    # Outer border
    painter.setClipping(False)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(border_col, 1.0))
    painter.drawRoundedRect(rect, 6.0, 6.0)
    painter.end()
    return pm
