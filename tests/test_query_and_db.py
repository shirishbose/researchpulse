"""Unit tests for GeoPulse query engine, key finding summary, browser env, and SQLite batching."""

from __future__ import annotations

import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from geopulse.browser import build_clean_browser_env, normalize_url
from geopulse.config_manager import CONFIG_DIR, ConfigManager
from geopulse.db import Database, generate_bibtex, make_canonical_id
from geopulse.query_engine import QueryEngine
from geopulse.summary import extract_key_finding


class GeoPulseCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.cfg_mgr = ConfigManager(
            user_config_path=tmp_path / "user_config.yaml",
            default_config_path=CONFIG_DIR / "default_config.yaml",
            synonyms_path=CONFIG_DIR / "domain_synonyms.yaml",
        )
        self.qe = QueryEngine(self.cfg_mgr)
        self.db = Database(db_path=tmp_path / "test_geopulse.db")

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

        # Unlinked common name Liang Zhao should NOT match without IGGCAS affiliation
        ambiguous_paper = {
            "title": "Unrelated crystal chemistry study",
            "abstract": "Organic synthesis in solution.",
            "authors": ["Liang Zhao"],
            "author_ids": [],
            "author_affiliations": ["Some Chemistry Dept"],
            "journal": "Chemistry Letters",
            "pub_date": date.today().isoformat(),
        }
        _, amb_reasons, _ = self.qe.score_paper(
            ambiguous_paper,
            plans=cfg["plans"],
            researchers=cfg["researchers"],
            journals=cfg["journals"],
        )
        self.assertFalse(any(r.get("type") == "researcher" for r in amb_reasons))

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
        self.assertIn("seismological", saved["abstract"])
        self.assertEqual(len(saved["match_reasons"]), 2)

        bib = generate_bibtex(saved)
        self.assertIn("@article{Moresi2026Slab,", bib)
        self.assertIn("doi = {10.1029/2025jb000001}", bib)

        # Batch insert 200 papers in one SQLite transaction (< 500 ms)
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
        elapsed = time.perf_counter() - t0
        self.assertEqual(len(cids), 200)
        self.assertEqual(inserted, 200)
        self.assertLess(elapsed, 0.5)

        view = self.db.get_featured_and_latest(days=30, limit=35)
        self.assertGreaterEqual(len(view["featured"]), 1)
        self.assertEqual(len(view["latest"]), 35)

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
            "QT_PLUGIN_PATH": "/home/user/geopulse/.venv/lib/python3.13/site-packages/PyQt6/Qt6/plugins",
            "QT_QPA_PLATFORM_PLUGIN_PATH": "/tmp/qt",
            "LD_LIBRARY_PATH": (
                "/home/user/anaconda3/lib:/home/user/geopulse/.venv/lib:"
                "/home/user/intel/oneapi/tbb/2023.1/lib:/home/user/AH++/libold:/usr/local/lib"
            ),
        }
        clean = build_clean_browser_env(dirty)
        self.assertNotIn("QT_PLUGIN_PATH", clean)
        self.assertNotIn("QT_QPA_PLATFORM_PLUGIN_PATH", clean)
        self.assertEqual(clean.get("LD_LIBRARY_PATH"), "/usr/local/lib")


if __name__ == "__main__":
    unittest.main()
