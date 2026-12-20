# GeoPulse — Cross-Platform Earth & Solid-Earth Research Brief

GeoPulse is a lightweight, native `PyQt5` desktop application for Ubuntu and Windows modeled on the editorial feature layout of *Communications Earth & Environment*. It launches directly from local SQLite cache in under a second, runs background journal/literature updates without freezing the desktop, and opens articles directly in your active browser (Brave, Chrome, Firefox, or Edge).

## Features

- **Editorial *Communications Earth & Environment* Layout:**
  - **My Research Goals Bar:** Clickable pills for active topic goals and followed researchers plus a 1-line `+ Add research goal ↵` box (e.g., `"Slab tear evidences in Tibet"`, `"Geodynamic evolution of Tibet"`, `"LgQ papers new"`).
  - **Featured for Your Research:** Hero lead article + secondary feature cards with `JOURNAL · DATE · GOAL` kickers, serif headlines, and automatically extracted 1–2 sentence **Scientific Key Findings** ([`geopulse/summary.py`](geopulse/summary.py)) visible immediately without expanding abstracts.
  - **Latest Journal Articles:** Clean stream across 18 top solid-Earth journals (*Communications Earth & Environment*, *Reviews of Geophysics*, *Nature Geoscience*, *JGR: Solid Earth*, *GRL*, *G3*, *Tectonics*, *GJI*, *EPSL*, *Tectonophysics*, *PEPI*, *Gondwana Research*, *arXiv physics.geo-ph*, *Geology*, *BSSA*, *SRL*, *Science China Earth Sciences*, *Earth-Science Reviews*) filterable by time window (`7d`, `30d`, `6m`, `All`), journal, or Saved ★ papers.
- **Instant Opening & Direct Browser Handoff:** Zero local web server or embedded browser profile—clicking any headline or `Open ↗` shifts focus directly to your active OS browser (`Brave`, `Chrome`, etc. via [`geopulse/browser.py`](geopulse/browser.py)).
- **Background Sync & System Tray:** Non-blocking `QThread` sync updates feeds periodically all day long, minimizes cleanly to the system tray (`--minimized` for login autostart), and sends optional desktop alerts for high-match papers.
- **Plain-English Geophysics Query Expansion:** Automatically removes conversational filler (`"papers"`, `"new"`, `"evidences"`) and expands geophysics terms using [`config/domain_synonyms.yaml`](file:///home/shirish/geopulse/config/domain_synonyms.yaml).

---

## Quick Start

### Ubuntu (22.04+ / GNOME)

```bash
git clone https://github.com/shirishbose/geopulse.git
cd geopulse
./install_ubuntu.sh
```

- Launch anytime from your Ubuntu application grid (**GeoPulse Research Brief**) or run `./run_ubuntu.sh`.
- To start minimized in the system tray at login:
  ```bash
  ./install_ubuntu.sh --autostart
  ```
- To remove desktop entries: `./uninstall_ubuntu.sh`.

### Windows (10 / 11)

1. Ensure Python 3.10+ (`python`) is installed and on `PATH`.
2. Double-click `install_windows.bat` (or run `install_windows.bat --autostart` to start minimized on login).
3. Double-click **GeoPulse Research Brief** on your Desktop (or run `run_windows.bat`).

---

## Customizing Goals, Journals & Browser Preferences

- **In the App:** Use the inline `+ Add research goal ↵` input or click **⚙ Goals & Journals** to toggle/add goals, search OpenAlex for researchers (with affiliation disambiguation) or journals, and pick which browser opens links (`System Default`, `Brave`, `Chrome`, `Firefox`, `Edge`).
- **Via YAML:**
  - User config (auto-created on first run): `data/user_config.yaml` (seeded from `config/default_config.yaml`)
  - Geophysics domain synonyms: `config/domain_synonyms.yaml`

---

## CLI & Testing

```bash
# Headless one-shot sync
.venv/bin/python -m geopulse.main --sync-once

# Render desktop GUI smoke test and measure startup speed
QT_QPA_PLATFORM=offscreen .venv/bin/python -m geopulse.main --smoke-test

# Run unit tests
.venv/bin/python -m unittest discover -s tests -v
```
