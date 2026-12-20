"""Authentic journal signature colors, typography hints, and monograms."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class JournalStyle:
    """Visual branding properties for an academic journal."""

    primary: str
    badge_fg: str
    tint_light: str
    tint_dark: str
    serif_headline: bool
    monogram: str


KNOWN_JOURNAL_STYLES: dict[str, JournalStyle] = {
    "communications earth & environment": JournalStyle("#006666", "#FFFFFF", "#EEF7F7", "#0F292B", False, "CEE"),
    "nature geoscience": JournalStyle("#B84A27", "#FFFFFF", "#FBF2EE", "#2B1813", True, "NG"),
    "nature": JournalStyle("#C41230", "#FFFFFF", "#FDF0F2", "#2D1218", True, "NAT"),
    "nature communications": JournalStyle("#C41230", "#FFFFFF", "#FDF0F2", "#2D1218", False, "NCOM"),
    "science": JournalStyle("#A61C1C", "#FFFFFF", "#FCF1F1", "#2B1414", True, "SCI"),
    "science advances": JournalStyle("#A61C1C", "#FFFFFF", "#FCF1F1", "#2B1414", False, "SCIA"),
    "pnas": JournalStyle("#1D4E89", "#FFFFFF", "#EFF5FC", "#122134", True, "PNAS"),
    "proceedings of the national academy of sciences": JournalStyle("#1D4E89", "#FFFFFF", "#EFF5FC", "#122134", True, "PNAS"),
    "cell": JournalStyle("#1E40AF", "#FFFFFF", "#EFF3FD", "#131E3A", True, "CELL"),
    "physical review letters": JournalStyle("#1E3A8A", "#FFFFFF", "#EFF3FC", "#131B36", True, "PRL"),
    "reviews of geophysics": JournalStyle("#6D28D9", "#FFFFFF", "#F5F1FD", "#211638", True, "ROG"),
    "journal of geophysical research solid earth": JournalStyle("#003A70", "#FFFFFF", "#EEF4FA", "#102033", False, "JGR"),
    "jgr solid earth": JournalStyle("#003A70", "#FFFFFF", "#EEF4FA", "#102033", False, "JGR"),
    "geophysical research letters": JournalStyle("#0284C7", "#FFFFFF", "#EEF7FC", "#0E2636", False, "GRL"),
    "grl": JournalStyle("#0284C7", "#FFFFFF", "#EEF7FC", "#0E2636", False, "GRL"),
    "geochemistry geophysics geosystems": JournalStyle("#4338CA", "#FFFFFF", "#F1F2FC", "#191836", False, "G³"),
    "g3": JournalStyle("#4338CA", "#FFFFFF", "#F1F2FC", "#191836", False, "G³"),
    "tectonics": JournalStyle("#B45309", "#FFFFFF", "#FBF5EC", "#2D1E10", False, "TEC"),
    "geophysical journal international": JournalStyle("#002147", "#FFFFFF", "#EEF2F7", "#0F1B2B", True, "GJI"),
    "gji": JournalStyle("#002147", "#FFFFFF", "#EEF2F7", "#0F1B2B", True, "GJI"),
    "earth and planetary science letters": JournalStyle("#1D4ED8", "#FFFFFF", "#EFF4FD", "#131F3A", True, "EPSL"),
    "epsl": JournalStyle("#1D4ED8", "#FFFFFF", "#EFF4FD", "#131F3A", True, "EPSL"),
    "tectonophysics": JournalStyle("#881337", "#FFFFFF", "#FAEEF2", "#2D121D", True, "TECT"),
    "physics of the earth and planetary interiors": JournalStyle("#9A3412", "#FFFFFF", "#FBF2EE", "#2B1710", True, "PEPI"),
    "pepi": JournalStyle("#9A3412", "#FFFFFF", "#FBF2EE", "#2B1710", True, "PEPI"),
    "gondwana research": JournalStyle("#15803D", "#FFFFFF", "#EEF8F1", "#102819", True, "GR"),
    "earth science reviews": JournalStyle("#0F766E", "#FFFFFF", "#EEF7F6", "#0E2826", True, "ESR"),
    "geology": JournalStyle("#047857", "#FFFFFF", "#EDF8F4", "#0E2820", True, "GEOL"),
    "bulletin of the seismological society of america": JournalStyle("#C2410C", "#FFFFFF", "#FCF2ED", "#2D1810", True, "BSSA"),
    "bssa": JournalStyle("#C2410C", "#FFFFFF", "#FCF2ED", "#2D1810", True, "BSSA"),
    "seismological research letters": JournalStyle("#D97706", "#FFFFFF", "#FCF6EB", "#2E210F", False, "SRL"),
    "srl": JournalStyle("#D97706", "#FFFFFF", "#FCF6EB", "#2E210F", False, "SRL"),
    "science china earth sciences": JournalStyle("#0369A1", "#FFFFFF", "#EEF6FA", "#0F2433", True, "SCES"),
    "arxiv": JournalStyle("#B31B1B", "#FFFFFF", "#FBF0F0", "#2C1313", False, "arXiv"),
    "arxiv geophysics physics geo ph": JournalStyle("#B31B1B", "#FFFFFF", "#FBF0F0", "#2C1313", False, "arXiv"),
    "arxiv geo ph": JournalStyle("#B31B1B", "#FFFFFF", "#FBF0F0", "#2C1313", False, "arXiv"),
}

ISSN_STYLE_MAP: dict[str, str] = {
    "2662-4435": "communications earth & environment",
    "1752-0894": "nature geoscience",
    "1944-9208": "reviews of geophysics",
    "2169-9356": "journal of geophysical research solid earth",
    "1944-8007": "geophysical research letters",
    "1525-2027": "geochemistry geophysics geosystems",
    "1944-9194": "tectonics",
    "0956-540x": "geophysical journal international",
    "0012-821x": "earth and planetary science letters",
    "0040-1951": "tectonophysics",
    "0031-9201": "physics of the earth and planetary interiors",
    "1342-937x": "gondwana research",
    "0012-8252": "earth science reviews",
    "0091-7613": "geology",
    "0037-1106": "bulletin of the seismological society of america",
    "0895-0695": "seismological research letters",
    "1674-7313": "science china earth sciences",
}

FALLBACK_PALETTE: list[tuple[str, str, str]] = [
    ("#1E3A8A", "#EFF3FC", "#131C36"),
    ("#065F46", "#EDF7F4", "#0F2720"),
    ("#7C2D12", "#FBF2EE", "#2B1710"),
    ("#581C87", "#F6F0FC", "#211533"),
    ("#831843", "#FAEEF4", "#2B121F"),
    ("#155E75", "#EDF7FA", "#0F252D"),
    ("#3F6212", "#F3F8EC", "#1C2710"),
    ("#92400E", "#FCF5EB", "#2C1D0F"),
]

MINIMAL_STYLE = JournalStyle("#334155", "#FFFFFF", "#F1F5F9", "#1E293B", True, "PAPER")


def _normalize_journal_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _make_monogram(journal_name: str) -> str:
    words = [
        w for w in re.findall(r"[A-Za-z0-9]+", journal_name or "")
        if w.lower() not in {"of", "the", "and", "in", "for", "on", "a", "an"}
    ]
    if not words:
        return "JOUR"
    if len(words) == 1:
        return words[0][:4].upper()
    return "".join(w[0].upper() for w in words[:4])


def get_journal_style(
    journal_name: str,
    issn: str = "",
    color_style: str = "journal",
    custom_color: str = "",
) -> JournalStyle:
    """Return authentic journal brand colors, tints, and typography hints."""
    if color_style == "minimal":
        return JournalStyle(
            primary=MINIMAL_STYLE.primary,
            badge_fg=MINIMAL_STYLE.badge_fg,
            tint_light=MINIMAL_STYLE.tint_light,
            tint_dark=MINIMAL_STYLE.tint_dark,
            serif_headline=True,
            monogram=_make_monogram(journal_name),
        )

    norm = _normalize_journal_key(journal_name)
    issn_l = (issn or "").strip().lower()
    if issn_l in ISSN_STYLE_MAP:
        base = KNOWN_JOURNAL_STYLES[ISSN_STYLE_MAP[issn_l]]
    elif norm in KNOWN_JOURNAL_STYLES:
        base = KNOWN_JOURNAL_STYLES[norm]
    elif norm.startswith("arxiv"):
        base = KNOWN_JOURNAL_STYLES["arxiv"]
    else:
        digest = int(hashlib.sha1(norm.encode("utf-8")).hexdigest()[:8], 16)
        primary, tint_light, tint_dark = FALLBACK_PALETTE[digest % len(FALLBACK_PALETTE)]
        base = JournalStyle(
            primary=primary,
            badge_fg="#FFFFFF",
            tint_light=tint_light,
            tint_dark=tint_dark,
            serif_headline=True,
            monogram=_make_monogram(journal_name),
        )

    if custom_color and re.match(r"^#[0-9a-fA-F]{6}$", custom_color.strip()):
        return JournalStyle(
            primary=custom_color.strip(),
            badge_fg="#FFFFFF",
            tint_light=base.tint_light,
            tint_dark=base.tint_dark,
            serif_headline=base.serif_headline,
            monogram=base.monogram,
        )
    return base
