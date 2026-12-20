# GeoPulse — Cross-Platform Geophysics & Seismology Research Radar

GeoPulse is a lightweight, locally run research radar widget for Ubuntu and Windows. It monitors top solid-Earth geophysics and seismology journals, translates plain-English **Research Plans** into domain-expanded academic queries, tracks specific researchers, and builds personalized **For You** recommendations from your saved and manually added papers—without fragile scraping or CAPTCHA blocks.

## Features

- **Desktop Widget + Full Dashboard Modes:** Launches as a compact frameless desktop window (`450x860`) via Chrome/Edge/Brave `--app` mode, with a 1-click toggle (`⤢` / `⤡`) to expand into a full multi-column dashboard.
- **Plain-English Research Plans with Domain Expansion:** Phrases like `"Slab tear evidences in Tibet"`, `"Geodynamic evolution of Tibet"`, or `"LgQ papers new"` automatically strip conversational words and expand into geophysics boolean equivalents (`"Lg Q" OR "LgQ" OR "Lg attenuation"`, `"slab tear" OR "slab break-off" OR "slab window"`) via [`config/domain_synonyms.yaml`](config/domain_synonyms.yaml). Every plan also generates a 1-click **Scholar ↗** link.
- **Top Journals + Preprints:** Polls official publisher RSS feeds (*JGR: Solid Earth*, *GRL*, *G3*, *Tectonics*, *GJI*, *EPSL*, *Tectonophysics*, *PEPI*, *Gondwana Research*, *Nature Geoscience*, *arXiv physics.geo-ph*) plus OpenAlex source feeds (*Geology*, *BSSA*, *SRL*, *Science China Earth Sciences*, *Earth-Science Reviews*).
- **Individual Researcher Tracking (with Disambiguation):** Tracks specific OpenAlex author IDs (e.g., *Louis Moresi*, *Dapeng Zhao*) and affiliation-filtered researchers (e.g., *Liang Zhao* at IGGCAS) + optional ORCID IDs.
- **Personalized `For You ★` Feed & Manual Adding:** Add papers manually or by pasting a DOI / arXiv URL (`+ Paper / DOI`). Starred and manually added papers (plus your optional ORCID profile) seed OpenAlex co-citation/related-work discovery.
- **Desktop Alerts & BibTeX Export:** Native Linux (`notify-send`) and Windows balloon notifications for high-scoring new papers, plus 1-click BibTeX copy and `.bib` download.
- **Optional LLM Triage:** Disabled by default; if `OPENROUTER_API_KEY` is exported and enabled in Settings, adds a 1-sentence summary note to top new matches.

---

## Quick Start

### Ubuntu (22.04+ / GNOME)

```bash
git clone https://github.com/shirishbose/geopulse.git
cd geopulse
./install_ubuntu.sh
```

- Launch anytime from your Ubuntu application grid (**GeoPulse Research Radar**) or run `./run_ubuntu.sh`.
- To launch automatically on login, pass `--autostart`:
  ```bash
  ./install_ubuntu.sh --autostart
  ```
- To uninstall desktop shortcuts: `./uninstall_ubuntu.sh`.

### Windows (10 / 11)

1. Ensure Python 3.10+ (`python`) and Chrome or Microsoft Edge are installed.
2. Double-click `install_windows.bat` (or run `install_windows.bat --autostart` to also launch at Windows login).
3. Double-click **GeoPulse Research Widget** on your Desktop (or run `run_windows.bat`).

---

## Modifying Plans, Synonyms & Journals

- **From the UI:** Use `+ Add ▾` to create/edit Research Plans, add papers by DOI/URL, search OpenAlex to follow new researchers, or add custom RSS/ISSN journals.
- **Via YAML files:**
  - User configuration (auto-created on first run): `data/user_config.yaml` (seeded from [`config/default_config.yaml`](config/default_config.yaml))
  - Geophysics synonym expansions & stopwords: [`config/domain_synonyms.yaml`](config/domain_synonyms.yaml)

---

## CLI & Development

```bash
# Run a one-shot sync and print database stats
.venv/bin/python -m geopulse.main --sync-once

# Start server on default port 8765 and open widget window
.venv/bin/python -m geopulse.main --open-widget

# Run unit tests
.venv/bin/python -m unittest discover -s tests -v
```

## Architecture

- [`geopulse/query_engine.py`](geopulse/query_engine.py): Synonym expansion, OpenAlex/Crossref/Scholar query compilation, and multi-signal relevance scoring.
- [`geopulse/collectors.py`](geopulse/collectors.py): Async collectors for RSS feeds, OpenAlex, Crossref, ORCID, OpenAlex `related_works` suggestions, and manual DOI resolution.
- [`geopulse/db.py`](geopulse/db.py): SQLite storage (`data/geopulse.db`) with DOI/title deduplication, flag preservation, and BibTeX generation.
- [`geopulse/main.py`](geopulse/main.py): FastAPI server, background polling scheduler, and REST endpoints.
- [`scripts/launch_widget.py`](scripts/launch_widget.py): Cross-platform launcher opening Chromium `--app` mode with dedicated profile sizing.
