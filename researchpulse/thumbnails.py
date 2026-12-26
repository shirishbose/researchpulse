"""Graphical abstract / Figure 1 extraction, disk caching, and journal cover tile painting."""

from __future__ import annotations

import hashlib
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx

try:
    from PyQt5.QtCore import QRectF, Qt
    from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
except ImportError:  # Headless / CI feed-export environment without Qt
    QRectF = Qt = QColor = QFont = QImage = QPainter = QPainterPath = QPen = QPixmap = None  # type: ignore

from .config_manager import DATA_DIR
from .journal_styles import JournalStyle
from .openalex import is_enabled as openalex_is_enabled, note_response, recently_rate_limited, with_key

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
    if img.isNull() or img.width() < 160 or img.height() < 100:
        return None
    scaled = img.scaled(680, 420, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if scaled.save(str(dest), "PNG"):
        return dest
    return None


ELS_PII_RE = re.compile(r"pii/(S[0-9X]{16})", re.IGNORECASE)
ELS_SUFFIXES = ("ga1", "gr1", "fx1", "gr2")
MISS_TTL_SECONDS = 3 * 24 * 3600


def _miss_is_fresh(miss_path: Path) -> bool:
    try:
        import time

        return (time.time() - miss_path.stat().st_mtime) < MISS_TTL_SECONDS
    except OSError:
        return False


def _elsevier_pii(client: httpx.Client, paper: dict[str, Any]) -> str:
    """Find an Elsevier PII from the article URL, or via Crossref for 10.1016 DOIs."""
    m = ELS_PII_RE.search(paper.get("url") or "")
    if m:
        return m.group(1).upper()
    doi = (paper.get("doi") or "").strip()
    if doi.startswith("10.1016/"):
        try:
            r = client.get(f"https://api.crossref.org/works/{doi}")
            if r.status_code == 200:
                for alt in (r.json().get("message") or {}).get("alternative-id") or []:
                    if re.fullmatch(r"S[0-9X]{16}", str(alt), flags=re.IGNORECASE):
                        return str(alt).upper()
        except Exception:
            pass
    return ""


def _oa_pdf_urls(client: httpx.Client, paper: dict[str, Any]) -> list[str]:
    """Open-access PDF locations (publisher OA or preprints) for a DOI via OpenAlex."""
    if not openalex_is_enabled() or recently_rate_limited(window=60.0):
        return []
    doi = (paper.get("doi") or "").strip()
    if not doi:
        return []
    try:
        r = client.get(with_key(f"https://api.openalex.org/works/https://doi.org/{doi}"), timeout=4.0)
        note_response(r.status_code)
        if r.status_code != 200:
            return []
        data = r.json()
    except Exception:
        return []
    urls: list[str] = []
    for loc in [data.get("best_oa_location")] + list(data.get("locations") or []):
        pdf = (loc or {}).get("pdf_url") or ""
        if pdf and pdf not in urls:
            urls.append(pdf)
    return urls[:2]


def _figure_from_pdf(client: httpx.Client, pdf_url: str, dest: Path) -> Path | None:
    """Download an open-access PDF (capped at 5 MB) and keep its largest embedded figure."""
    pdfimages = shutil.which("pdfimages")
    if not pdfimages:
        return None
    try:
        with client.stream("GET", pdf_url, timeout=7.0) as resp:
            if resp.status_code != 200:
                return None
            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf.extend(chunk)
                if len(buf) > 5 * 1024 * 1024:
                    return None
        if bytes(buf[:4]) != b"%PDF":
            return None
    except Exception:
        return None

    with tempfile.TemporaryDirectory() as td:
        pdf_path = Path(td) / "paper.pdf"
        pdf_path.write_bytes(bytes(buf))
        try:
            subprocess.run(
                [pdfimages, "-png", "-f", "1", "-l", "5", str(pdf_path), str(Path(td) / "img")],
                check=False,
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            return None
        best: tuple[int, bytes] | None = None
        for img_path in Path(td).glob("img*.png"):
            qimg = QImage(str(img_path))
            if qimg.isNull() or qimg.width() < 320 or qimg.height() < 200:
                continue
            ratio = qimg.width() / max(1, qimg.height())
            if ratio > 4.5 or ratio < 0.4:
                continue
            area = qimg.width() * qimg.height()
            if best is None or area > best[0]:
                best = (area, img_path.read_bytes())
        if best:
            return _save_valid_image(best[1], dest)
    return None


def fetch_and_cache_thumbnail(paper: dict[str, Any], allow_pdf: bool = True) -> Path | None:
    """Find and cache a figure for a paper (call only from a background thread).

    Order: known image URL -> Elsevier CDN -> SpringerNature CDN -> arXiv HTML -> og:image
    -> figure from an open-access PDF (when allow_pdf=True).
    """
    cid = paper.get("canonical_id") or ""
    if not cid:
        return None
    dest = cache_path_for_paper(cid)
    if dest.exists():
        return dest
    miss_path = dest.with_suffix(".miss")
    if miss_path.exists() and _miss_is_fresh(miss_path):
        return None

    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ResearchPulse/1.0"}
    paper_url = (paper.get("url") or "").strip()
    doi = (paper.get("doi") or "").strip()

    def try_image_url(client: httpx.Client, url: str) -> Path | None:
        try:
            resp = client.get(url)
            if resp.status_code == 200 and resp.content:
                return _save_valid_image(resp.content, dest)
        except Exception:
            return None
        return None

    try:
        with httpx.Client(timeout=4.0, follow_redirects=True, headers=headers) as client:
            # 1. Image URL already known (RSS TOC image or SpringerNature figure)
            known = (paper.get("image_url") or "").strip() or build_deterministic_figure_url(doi, paper_url)
            if known:
                variants = [known]
                if known.endswith("_Fig1_HTML.png"):
                    variants += [known[:-4] + ".jpg", known[:-4] + ".webp"]
                for cand in variants:
                    saved = try_image_url(client, cand)
                    if saved:
                        return saved

            # 2. Elsevier / ScienceDirect graphical abstract or Figure 1
            if "sciencedirect.com" in paper_url.lower() or doi.startswith("10.1016/"):
                pii = _elsevier_pii(client, paper)
                if pii:
                    for suffix in ELS_SUFFIXES:
                        saved = try_image_url(
                            client, f"https://ars.els-cdn.com/content/image/1-s2.0-{pii}-{suffix}.jpg"
                        )
                        if saved:
                            return saved

            # 3. arXiv HTML first figure
            arxiv_m = ARXIV_ID_RE.search(paper_url)
            if arxiv_m:
                aid = arxiv_m.group(1)
                try:
                    ar = client.get(f"https://arxiv.org/html/{aid}")
                    if ar.status_code == 200:
                        for src in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', ar.text, flags=re.IGNORECASE):
                            if BAD_IMAGE_RE.search(src):
                                continue
                            saved = try_image_url(client, urljoin(f"https://arxiv.org/html/{aid}/", src))
                            if saved:
                                return saved
                except Exception:
                    pass

            # 4. og:image on open publisher pages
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
                        ) or re.findall(
                            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
                            snippet,
                            flags=re.IGNORECASE,
                        )
                        for og in og_urls:
                            if BAD_IMAGE_RE.search(og):
                                continue
                            saved = try_image_url(client, urljoin(paper_url, og))
                            if saved:
                                return saved
                except Exception:
                    pass

            # 5. Figure from any open-access PDF (top cards only, skipped when OpenAlex disabled/rate-limited)
            if allow_pdf:
                for pdf_url in _oa_pdf_urls(client, paper):
                    saved = _figure_from_pdf(client, pdf_url, dest)
                    if saved:
                        return saved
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
    soft = QColor(accent)
    soft.setAlpha(34)
    painter.fillRect(QRectF(0, 0, width, band_h), soft)
    painter.fillRect(QRectF(0, 0, width, 3), accent)

    painter.setPen(accent)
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
