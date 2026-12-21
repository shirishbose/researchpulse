"""Unit tests for ResearchPulse query engine, study search, journal styles, thumbnails, and DB."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from PyQt5.QtWidgets import QApplication

from researchpulse.browser import build_clean_browser_env, normalize_url
from researchpulse.collectors import deduplicate_papers, is_acceptable_manuscript
from researchpulse.config_manager import CONFIG_DIR, ConfigManager
from researchpulse.db import Database, generate_bibtex, make_canonical_id
from researchpulse.journal_styles import get_journal_style
from researchpulse.local_ai import LocalInterestAI
from researchpulse.query_engine import QueryEngine
from researchpulse.study_search import normalize_study_query, parse_study_query
from researchpulse.summary import extract_key_finding
from researchpulse.thumbnails import build_deterministic_figure_url, paint_journal_cover_pixmap


class ResearchPulseCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.cfg_mgr = ConfigManager(
            user_config_path=tmp_path / "user_config.yaml",
            default_config_path=CONFIG_DIR / "default_config.yaml",
            synonyms_path=CONFIG_DIR / "domain_synonyms.yaml",
        )
        self.qe = QueryEngine(self.cfg_mgr)
        self.db = Database(db_path=tmp_path / "test_researchpulse.db")

    def tearDown(self) -> None:
        self.db.close()
        self.tmpdir.cleanup()

    def test_compile_slab_tear_tibet(self) -> None:
        compiled = self.qe.compile_plan("Slab tear evidences in Tibet", plan_id="p1")
        self.assertNotIn(",", compiled.openalex_boolean)
        self.assertNotIn(":", compiled.openalex_boolean)
        self.assertIn("slab tear", compiled.openalex_boolean.lower())
        self.assertIn("slab break-off", compiled.openalex_boolean.lower())
        self.assertIn("tibetan plateau", compiled.openalex_boolean.lower())
        self.assertNotIn("evidences", compiled.openalex_boolean.lower())
        self.assertIn("scholar.google.com/scholar", compiled.google_scholar_url)

    def test_compile_lgq_papers_new(self) -> None:
        compiled = self.qe.compile_plan("LgQ papers new", plan_id="p2")
        self.assertIn('"Lg Q"', compiled.openalex_boolean)
        self.assertIn('"Lg attenuation"', compiled.openalex_boolean)
        self.assertNotIn("papers", compiled.openalex_boolean.lower())
        self.assertNotIn("new", compiled.openalex_boolean.lower())

    def test_compile_geodynamics_tibet(self) -> None:
        compiled = self.qe.compile_plan("Geodynamic evolution of Tibet", plan_id="p3")
        self.assertIn("geodynamics", compiled.openalex_boolean.lower())
        self.assertIn("tibet", compiled.openalex_boolean.lower())
        self.assertIn("evolution", compiled.soft_terms)

    def test_matches_and_scoring(self) -> None:
        cfg = self.cfg_mgr.load_config()
        paper = {
            "title": "Crustal Lg-wave attenuation and slab tearing beneath eastern Tibet",
            "abstract": "Two-station Lg Q tomography reveals segmented underthrusting and Indian slab break-off.",
            "authors": ["Louis N. Moresi", "Jane Doe"],
            "author_ids": ["A5027423843"],
            "author_affiliations": ["Australian National University"],
            "journal": "Journal of Geophysical Research: Solid Earth",
            "issn": "2169-9356",
            "pub_date": date.today().isoformat(),
        }
        score, reasons, terms = self.qe.score_paper(
            paper,
            plans=cfg["plans"],
            researchers=cfg["researchers"],
            journals=cfg["journals"],
            reference_date=date.today(),
        )
        self.assertGreaterEqual(score, 85.0)
        reason_types = {r["type"] for r in reasons}
        self.assertTrue({"plan", "researcher", "journal", "suggested"}.issubset(reason_types))
        self.assertTrue(len(terms) >= 2)

        # "International Geology Review" must NOT falsely match "Geology"
        other_journal_paper = {
            "title": "Magmatism in northern Tibet",
            "abstract": "Slab break-off study.",
            "authors": ["A. Author"],
            "journal": "International Geology Review",
            "pub_date": date.today().isoformat(),
        }
        _, oj_reasons, _ = self.qe.score_paper(
            other_journal_paper,
            plans=cfg["plans"],
            researchers=cfg["researchers"],
            journals=cfg["journals"],
        )
        self.assertFalse(any(r.get("label") == "Geology" for r in oj_reasons))

    def test_db_batch_upsert_speed_and_merge(self) -> None:
        cid = make_canonical_id("https://doi.org/10.1029/2025JB000001", "Test Paper")
        self.assertEqual(cid, "doi:10.1029/2025jb000001")

        _, is_new = self.db.upsert_paper(
            {
                "doi": "10.1029/2025JB000001",
                "title": "Slab tear under southern Tibet",
                "authors": ["Louis Moresi"],
                "journal": "JGR Solid Earth",
                "pub_date": date.today().isoformat(),
                "cited_by_count": 5,
                "score": 72.0,
                "match_reasons": [{"type": "journal", "id": "jgr-solid-earth", "label": "JGR Solid Earth"}],
                "is_starred": True,
                "user_note": "Check Figure 4",
            }
        )
        self.assertTrue(is_new)

        _, is_new_2 = self.db.upsert_paper(
            {
                "doi": "https://doi.org/10.1029/2025jb000001",
                "title": "Slab tear under southern Tibet",
                "abstract": "Detailed seismological and geodynamic evidence of slab tearing.",
                "cited_by_count": 12,
                "score": 88.0,
                "match_reasons": [{"type": "plan", "id": "plan-slab-tear-tibet", "label": "Slab tear evidences in Tibet"}],
                "is_starred": False,
            }
        )
        self.assertFalse(is_new_2)

        saved = self.db.get_paper(cid)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertTrue(saved["is_starred"])
        self.assertEqual(saved["user_note"], "Check Figure 4")
        self.assertEqual(saved["score"], 88.0)
        self.assertEqual(saved["cited_by_count"], 12)
        self.assertIn("seismological", saved["abstract"])

        bib = generate_bibtex(saved)
        self.assertIn("@article{Moresi2026Slab,", bib)
        self.assertIn("doi = {10.1029/2025jb000001}", bib)

        batch = [
            {
                "doi": f"10.1029/2026jb{i:06d}",
                "title": f"Synthetic Tibetan Attenuation Study {i}",
                "journal": "JGR Solid Earth",
                "pub_date": date.today().isoformat(),
                "score": 50.0 + (i % 40),
                "match_reasons": [{"type": "journal", "id": "jgr-solid-earth", "label": "JGR Solid Earth"}],
            }
            for i in range(200)
        ]
        t0 = time.perf_counter()
        cids, inserted = self.db.upsert_papers_batch(batch)
        self.assertEqual(len(cids), 200)
        self.assertEqual(inserted, 200)
        self.assertLess(time.perf_counter() - t0, 0.5)

    def test_extract_key_finding(self) -> None:
        abstract = (
            "Abstract: The Tibetan Plateau is the highest continental plateau on Earth and remains debated. "
            "Crustal rheology plays a role in continental collision. "
            "Here we show from two-station Lg Q tomography that Q0 drops sharply below 150 across eastern Tibet, "
            "indicating partial melt and localized slab tearing. "
            "These observations constrain plateau uplift models."
        )
        finding = extract_key_finding(abstract, matched_terms=["lg q", "slab tearing"])
        self.assertIn("Here we show", finding)
        self.assertNotIn("highest continental plateau", finding)

        sd_meta = (
            "Publication date: December 2026 Source: Physics of the Earth and Planetary Interiors, "
            "Volume 381 Author(s): Anirudh Kalyan"
        )
        self.assertEqual(extract_key_finding(sd_meta), "")

    def test_browser_env_sanitization_and_urls(self) -> None:
        self.assertEqual(normalize_url("10.1029/2025JB032374"), "https://doi.org/10.1029/2025JB032374")
        self.assertEqual(normalize_url("javascript:alert(1)"), "")

        dirty = {
            "PATH": "/usr/bin:/bin",
            "QT_PLUGIN_PATH": "/home/user/researchpulse/.venv/lib/python3.10/site-packages/PyQt5/Qt5/plugins",
            "QT_QPA_PLATFORM_PLUGIN_PATH": "/tmp/qt",
            "LD_LIBRARY_PATH": (
                "/home/user/anaconda3/lib:/home/user/researchpulse/.venv/lib:"
                "/home/user/intel/oneapi/tbb/2023.1/lib:/home/user/AH++/libold:/usr/local/lib"
            ),
        }
        clean = build_clean_browser_env(dirty)
        self.assertNotIn("QT_PLUGIN_PATH", clean)
        self.assertNotIn("QT_QPA_PLATFORM_PLUGIN_PATH", clean)
        self.assertEqual(clean.get("LD_LIBRARY_PATH"), "/usr/local/lib")

    def test_study_query_typo_correction(self) -> None:
        q1, c1 = normalize_study_query("slab tear mynamar")
        self.assertTrue(c1)
        self.assertEqual(q1, "slab tear Myanmar")

        q2, c2 = normalize_study_query("crustal thickning arunachal")
        self.assertTrue(c2)
        self.assertEqual(q2, "crustal thickening Arunachal")

        q3, c3 = normalize_study_query("slab tear Myanmar")
        self.assertFalse(c3)
        self.assertEqual(q3, "slab tear Myanmar")

        p1 = parse_study_query("zhao 2013 Tibet Lg Q")
        self.assertEqual(p1["authors"], ["Zhao"])
        self.assertEqual(p1["year"], 2013)
        self.assertEqual(p1["keywords"], "Tibet Lg Q")

        p2 = parse_study_query("Zhao EPSL Lg Q tibet")
        self.assertEqual(p2["authors"], ["Zhao"])
        self.assertEqual(p2["journal_issn"], "0012-821X")
        self.assertEqual(p2["journal_label"], "EPSL")
        self.assertIn("Lg", p2["keywords"])

        p3 = parse_study_query("Zhao 2013 Tibet EPSL")
        self.assertEqual(p3["authors"], ["Zhao"])
        self.assertEqual(p3["year"], 2013)
        self.assertEqual(p3["journal_issn"], "0012-821X")
        self.assertEqual(p3["keywords"], "Tibet")

        p4 = parse_study_query("P Tan 2023 gondwana S wave")
        self.assertEqual(p4["author_initial"], "P")
        self.assertEqual(p4["authors"], ["Tan"])
        self.assertEqual(p4["year"], 2023)
        self.assertEqual(p4["journal_issn"], "1342-937X")
        self.assertEqual(p4["keywords"], "S wave")

        p5 = parse_study_query("T Pan 2023 gondwana S wave")
        self.assertEqual(p5["author_initial"], "T")
        self.assertEqual(p5["authors"], ["Pan"])
        self.assertEqual(p5["swap_candidates"], [("P", "Tan")])

        p6 = parse_study_query("crustal Lg kennet")
        self.assertEqual(p6["authors"], ["Kennet"])
        self.assertIn("Kennett", p6["spelling_variants"])
        self.assertEqual(p6["keywords"], "crustal Lg")

        # Scientific compound terms must never be misclassified as author surnames
        p7 = parse_study_query("Thermochemical modelling")
        self.assertEqual(p7["authors"], [])
        q4, c4 = normalize_study_query("thermochemicl modling")
        self.assertTrue(c4)
        self.assertIn("thermochemical", q4.lower())
        self.assertTrue("modeling" in q4.lower() or "modelling" in q4.lower())

    def test_local_ai_hot_reading_and_ranking(self) -> None:
        self.db.log_activity("search", query_text="thermochemical modelling")
        self.db.log_activity(
            "open",
            paper_id="doi:10.1016/j.pepi.2024.0001",
            text_blob="Thermochemical mantle convection and LLSVP stability beneath continents",
        )
        self.db.log_activity(
            "save",
            paper_id="doi:10.1029/2024jb0002",
            text_blob="Thermochemical piles and core-mantle boundary buoyancy",
        )
        acts = self.db.get_recent_activity(limit=20)
        self.assertEqual(len(acts), 3)

        hot = LocalInterestAI.infer_hot_reading(acts, top_k=4)
        self.assertTrue(any("thermochemical" in h.lower() for h in hot))

        candidates = [
            {"title": "Microplastic accumulation in coastal estuaries", "abstract": "Beach sediments.", "score": 80.0},
            {"title": "3D thermochemical mantle convection modeling of LLSVPs", "abstract": "Buoyancy piles.", "score": 60.0},
        ]
        ranked = LocalInterestAI.rank_papers_for_user(candidates, acts)
        self.assertIn("thermochemical", ranked[0]["title"].lower())

        related = LocalInterestAI.suggest_related_keywords(
            "thermochemical modelling",
            [
                {"title": "Mantle convection with dense basal piles", "abstract": "Thermochemical mantle convection."},
                {"title": "Mantle convection and subduction recycling", "abstract": "Basal piles in lower mantle."},
            ],
            top_k=3,
        )
        self.assertTrue(any("mantle convection" in r for r in related))

    def test_manuscript_filtering_and_deduplication(self) -> None:
        self.assertTrue(
            is_acceptable_manuscript(
                {"title": "Thermochemical mantle convection", "doc_type": "journal-article", "journal": "EPSL"}
            )
        )
        self.assertTrue(
            is_acceptable_manuscript(
                {"title": "Crustal attenuation review", "doc_type": "book-chapter", "journal": "Treatise on Geophysics"}
            )
        )
        self.assertFalse(
            is_acceptable_manuscript(
                {"title": "Supporting Information for Slab Tearing in Tibet", "doc_type": "component", "journal": "JGR"}
            )
        )
        self.assertFalse(
            is_acceptable_manuscript(
                {"title": "Supplementary material S1", "doc_type": "journal-article", "journal": "EPSL"}
            )
        )
        self.assertFalse(
            is_acceptable_manuscript(
                {"title": "Slab tear in Tibet", "doc_type": "article", "journal": "EGU General Assembly Conference Abstracts"}
            )
        )

        dupes = [
            {
                "canonical_id": "doi:10.31223/x5abc",
                "doi": "10.31223/x5abc",
                "doc_type": "preprint",
                "title": "Thermochemical convection beneath cratons",
                "journal": "EarthArXiv",
                "cited_by_count": 1,
                "abstract": "Preprint abstract.",
            },
            {
                "canonical_id": "doi:10.1016/j.epsl.2025.01.001",
                "doi": "10.1016/j.epsl.2025.01.001",
                "doc_type": "journal-article",
                "title": "Thermochemical convection beneath cratons.",
                "journal": "Earth and Planetary Science Letters",
                "cited_by_count": 14,
                "abstract": "Published abstract.",
            },
        ]
        deduped = deduplicate_papers(dupes)
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["doi"], "10.1016/j.epsl.2025.01.001")

    def test_journal_styles_and_thumbnails(self) -> None:
        s_cee = get_journal_style("Communications Earth & Environment", "2662-4435")
        s_ng = get_journal_style("Nature Geoscience", "1752-0894")
        s_jgr = get_journal_style("Journal of Geophysical Research: Solid Earth", "2169-9356")
        s_epsl = get_journal_style("Earth and Planetary Science Letters", "0012-821X")
        s_geo = get_journal_style("Geology", "0091-7613")
        self.assertEqual(len({s_cee.primary, s_ng.primary, s_jgr.primary, s_epsl.primary, s_geo.primary}), 5)

        s_min = get_journal_style("Communications Earth & Environment", "2662-4435", color_style="minimal")
        self.assertEqual(s_min.primary, "#334155")

        fig_url = build_deterministic_figure_url("10.1038/s43247-026-04281-6")
        self.assertEqual(
            fig_url,
            "https://media.springernature.com/m685/springer-static/image/"
            "art%3A10.1038%2Fs43247-026-04281-6/MediaObjects/43247_2026_4281_Fig1_HTML.png",
        )
        sc_url = build_deterministic_figure_url("10.1007/s11430-025-1234-5")
        self.assertIn("11430_2025_1234_Fig1_HTML.png", sc_url)

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _app = QApplication.instance() or QApplication(["test"])
        pm = paint_journal_cover_pixmap(
            {
                "title": "Indian slab tearing beneath eastern Tibet",
                "pub_date": "2026-12-01",
                "cited_by_count": 18,
                "matched_terms": ["slab tearing", "Tibet"],
            },
            s_cee,
            width=210,
            height=132,
        )
        self.assertFalse(pm.isNull())
        self.assertEqual(pm.width(), 210)
        self.assertEqual(pm.height(), 132)


if __name__ == "__main__":
    unittest.main()
