# ResearchPulse — Visual Scientific Literature Brief & Live Study Desk

**ResearchPulse** is a cross-platform native `PyQt5` desktop application for Ubuntu and Windows designed for staying current in any research field. It combines a visual magazine-style journal brief (with graphical abstracts, Figure 1 previews, and authentic journal-brand color coding), a private background relevance profile, and a live interactive **Study Search** desk with typo tolerance and direct browser handoff.

## Features

- **Visual Paper Cards & Journal Branding:**
  - Displays graphical abstracts and Figure 1 previews (from SpringerNature CDN, RSS TOC images, arXiv HTML figures, and open-access `og:image`), seamlessly paired with rendered journal-branded visual cover tiles when closed-access publishers block figure previews.
  - Authentic color-coded journal badges and styling across 18 preloaded solid-Earth journals (*Communications Earth & Environment*, *Reviews of Geophysics*, *Nature Geoscience*, *JGR: Solid Earth*, *GRL*, *G3*, *Tectonics*, *GJI*, *EPSL*, *Tectonophysics*, *PEPI*, *Gondwana Research*, *arXiv geo-ph*, *Geology*, *BSSA*, *SRL*, *Science China Earth Sciences*, *Earth-Science Reviews*) plus any journal added via OpenAlex across any academic discipline.
- **Dedicated Live Study Search (`Study & Explore`):**
  - Type any research topic in the front bar (e.g., `slab tear Myanmar`, `crustal thickening Arunachal`)—with fuzzy typo correction—to search OpenAlex & Crossref live by **Best Match**, **Newest**, or **Most Cited Classics**, pin frequent keywords to the front bar, or jump to **Google Scholar ↗**.
- **Clean Front Screen & Private Back-Panel Profile:**
  - Front screen shows only neutral quick keywords and live study controls. Personal research goals and followed researchers stay tucked away inside **⚙ Setup → Private Research Profile**, silently ranking your daily feed in the background.
- **Customizable Appearance (`🎨 Appearance`):**
  - Switch live between **5 Day/Night palettes** (`Editorial Paper`, `Crisp Studio White`, `Warm Sepia Study`, `Midnight Slate`, `OLED Obsidian`), **3 card layouts** (`Magazine Showcase`, `Visual Grid`, `Compact Headlines`), **4 text sizes** (`90%`–`125%`, or `Ctrl+=` / `Ctrl+-`), and **Journal Signature Colors** vs **Minimal Monochrome**.
- **Multi-Discipline Field Scope & Direct Browser Focus:**
  - Select your primary OpenAlex academic field (or `All Research Fields`) inside **⚙ Setup → Journals & Field**, and open articles directly in your active browser (Brave, Chrome, Firefox, or Edge via [`researchpulse/browser.py`](researchpulse/browser.py)).

---

## Quick Start

### Ubuntu (22.04+ / GNOME)

```bash
git clone https://github.com/shirishbose/researchpulse.git
cd researchpulse
./install_ubuntu.sh
```

- Launch from your Ubuntu application grid (**ResearchPulse**) or run `./run_ubuntu.sh`.
- To start minimized in the system tray at login:
  ```bash
  ./install_ubuntu.sh --autostart
  ```
- To remove desktop entries: `./uninstall_ubuntu.sh`.

### Windows (10 / 11)

1. Ensure Python 3.10+ (`python`) is installed and on `PATH`.
2. Double-click `install_windows.bat` (or run `install_windows.bat --autostart` to start minimized on login).
3. Double-click **ResearchPulse** on your Desktop (or run `run_windows.bat`).

---

## CLI & Testing

```bash
# Headless one-shot sync
.venv/bin/python -m researchpulse.main --sync-once

# Render desktop GUI smoke test and measure startup speed
QT_QPA_PLATFORM=offscreen .venv/bin/python -m researchpulse.main --smoke-test

# Run unit tests
.venv/bin/python -m unittest discover -s tests -v
```
