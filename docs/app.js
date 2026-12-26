/* ResearchPulse Web — Research Search, Personalized Local AI, and Inline AI Assistant */
(() => {
  "use strict";

  const PAGE_SIZE = 24;
  const DEFAULT_PREFS = () => ({
    useOpenAlex: true,
    openAlexKey: "",
    quickKeywords: ["Slab tear Myanmar", "Crustal thickening Arunachal", "LgQ tomography", "Thermochemical modelling"],
    aiProvider: "local",
    aiKey: "",
    aiModel: "tfidf-char4-local",
    aiBaseUrl: "http://localhost:11434",
    gistToken: "",
    gistId: "",
  });

  function slugUser(name) {
    return String(name || "guest").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "guest";
  }
  function profileKey(userSlug, field) {
    return `rp_u_${userSlug}_${field}_v1`;
  }
  function getActiveUser() {
    return localStorage.getItem("rp_active_user_v1") || "Guest";
  }
  function getKnownUsers() {
    const arr = loadJSON("rp_users_v1", ["Guest"]);
    return Array.isArray(arr) && arr.length ? arr : ["Guest"];
  }
  const STORAGE_KEYS = {
    theme: "rp_theme_v1",
  };

  const AI_PROVIDERS = {
    local: {
      label: "Built-in Local AI (Offline)",
      defaultModel: "tfidf-char4-local",
      models: ["tfidf-char4-local"],
      keyUrl: "",
      help: "Runs 100% inside your browser (no login, no API key, zero limits). Synthesizes visible papers, extracts methods/regions, and learns your Hot Reading topics.",
    },
    gemini: {
      label: "Google Gemini",
      defaultModel: "gemini-flash-latest",
      models: ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-pro"],
      keyUrl: "https://aistudio.google.com/apikey",
      help: "Click 'Get Key ↗' to generate a free Gemini API key with your Google account and paste it below for inline LLM answers right inside this page.",
    },
    openai: {
      label: "OpenAI (GPT)",
      defaultModel: "gpt-4o-mini",
      models: ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
      keyUrl: "https://platform.openai.com/api-keys",
      help: "Paste your OpenAI API key to run GPT inline inside this page.",
    },
    claude: {
      label: "Anthropic (Claude)",
      defaultModel: "claude-3-5-haiku-latest",
      models: ["claude-3-5-haiku-latest", "claude-sonnet-4-0"],
      keyUrl: "https://console.anthropic.com/settings/keys",
      help: "Note: Anthropic API blocks direct browser CORS unless using a proxy; Gemini, OpenAI, Grok, and Ollama work directly in browser.",
    },
    grok: {
      label: "xAI (Grok)",
      defaultModel: "grok-3-mini",
      models: ["grok-3-mini", "grok-3"],
      keyUrl: "https://console.x.ai",
      help: "Paste your xAI API key to run Grok inline inside this page.",
    },
    ollama: {
      label: "Local Ollama (Offline LLM)",
      defaultModel: "qwen2.5:3b",
      models: ["qwen2.5:3b", "llama3.2:3b", "gemma3:4b", "mistral:7b"],
      keyUrl: "https://ollama.com",
      help: "Runs a free local open-source LLM on your own machine (start Ollama with OLLAMA_ORIGINS=*).",
    },
  };

  const JOURNAL_ALIASES = {
    epsl: ["0012-821X", "EPSL"],
    jgr: ["2169-9356", "JGR Solid Earth"],
    jgrb: ["2169-9356", "JGR Solid Earth"],
    grl: ["1944-8007", "GRL"],
    gji: ["0956-540X", "GJI"],
    g3: ["1525-2027", "G3"],
    tectonics: ["1944-9194", "Tectonics"],
    tectonophysics: ["0040-1951", "Tectonophysics"],
    pepi: ["0031-9201", "PEPI"],
    geology: ["0091-7613", "Geology"],
    bssa: ["0037-1106", "BSSA"],
    srl: ["0895-0695", "SRL"],
    ngeo: ["1752-0894", "Nature Geoscience"],
    gondwana: ["1342-937X", "Gondwana Research"],
  };

  const STUDY_VOCAB = new Set([
    "myanmar", "arunachal", "tibet", "tibetan", "himalaya", "himalayan", "assam", "shillong",
    "sikkim", "bhutan", "nepal", "ladakh", "pamir", "karakoram", "kunlun", "qilian", "qiangtang",
    "lhasa", "yunnan", "sichuan", "tarim", "ordos", "sunda", "sumatra", "andaman", "bengal",
    "zagros", "makran", "anatolia", "aegean", "alps", "andes", "cascadia", "alaska", "japan",
    "taiwan", "india", "indian", "eurasia", "eurasian", "pacific", "crust", "crustal", "mantle",
    "lithosphere", "lithospheric", "asthenosphere", "subduction", "collision", "orogen", "orogeny",
    "plateau", "terrane", "suture", "thickening", "thinning", "delamination", "slab", "tear",
    "tearing", "breakoff", "rollback", "underthrusting", "attenuation", "anisotropy", "splitting",
    "tomography", "tomographic", "receiver", "function", "dispersion", "rayleigh", "ambient",
    "noise", "coda", "waveform", "inversion", "velocity", "seismic", "seismicity", "seismology",
    "earthquake", "fault", "thrust", "deformation", "rheology", "viscosity", "geodynamic",
    "geodynamics", "thermomechanical", "thermochemical", "geochemical", "petrology", "convection",
    "buoyancy", "compositional", "llsvp", "ulvz", "bridgmanite", "olivine", "peridotite", "eclogite",
    "craton", "rifting", "bayesian", "adjoint", "interferometry", "rupture", "insar", "gnss",
    "numerical", "modeling", "modelling", "simulation", "evolution", "structure", "imaging", "moho",
    "plume", "magmatism", "volcanism", "metamorphic", "exhumation", "uplift", "zircon", "gravity",
    "isostasy", "thermal", "paleomagnetism", "magnetotelluric", "melt", "wave", "waves", "guided",
  ]);
  const PHASE_TERMS = new Set(["lg", "lgq", "qlg", "sn", "pn", "pg", "rg", "vs", "vp", "qc", "q0", "sks", "ps", "sp"]);
  const SCI_SUFFIX_RE = /(?:ical|chemical|thermal|mechanical|dynamic|dynamics|tectonic|seismic|magnetic|metric|graphy|logy|logical|physics|tion|sion|ment|ness|ity|ism|ous|ive|ing|sphere)$/i;
  const STOPWORDS = new Set([
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "under", "between",
    "across", "using", "based", "study", "new", "paper", "results", "data", "model", "models",
    "analysis", "evidence", "constraints", "implications", "insights", "observations", "effect",
    "role", "high", "low", "large", "small", "near", "two", "three", "one", "can", "may", "are",
    "was", "were", "have", "has", "been", "their", "our", "its", "not", "but", "all", "more",
    "most", "some", "such", "than", "also", "which", "where", "when", "via", "during", "through",
    "within", "around", "about", "after", "before", "show", "shows", "suggest", "reveals",
    "structure", "evolution", "processes", "system", "region", "area", "zone", "layer", "depth",
    "earth", "research", "journal", "article", "letters", "science", "geophysical", "international",
  ]);
  const NON_MANUSCRIPT_TITLE_RE = /^(?:supplement(?:ary|al)?\b|supporting\s+information\b|corrigendum\b|erratum\b|correction(?:\s+to)?\b|retraction\b|dataset\s+for\b|table\s+s\d+\b|figure\s+s\d+\b|front\s+matter\b|back\s+matter\b|issue\s+information\b|editorial\s+board\b|reply\s+to\s+comment\b|author\s+response\b|peer\s+review\b)/i;
  const NON_MANUSCRIPT_JOURNAL_RE = /(?:figshare|zenodo|dryad|mendeley data|egu general assembly|agu fall meeting|conference abstracts|goldschmidt abstracts|gsa abstracts|copernicus meetings)/i;
  const PREPRINT_RE = /(?:preprint|posted-content|arxiv|essoar|ess open archive|eartharxiv|egusphere|research square)/i;

  const state = {
    user: getActiveUser(),
    feed: { generated_at: "", quick_keywords: [], journals: [], featured: [], latest: [] },
    prefs: DEFAULT_PREFS(),
    saved: {},
    read: {},
    activity: [],
    mode: "feed", // "feed" | "saved" | "search"
    feedPage: 1,
    feedSort: "relevant",
    feedJournal: "",
    feedFilter: "",
    searchQuery: "",
    searchSort: "relevance",
    searchPage: 1,
    searchData: null,
    visibleItems: [],
    pointingAnchor: null,
    pointingPapers: [],
  };

  function loadUserProfileData(displayName) {
    const cleanName = String(displayName || "Guest").trim().slice(0, 32) || "Guest";
    const slug = slugUser(cleanName);
    state.user = cleanName;
    localStorage.setItem("rp_active_user_v1", cleanName);
    const known = getKnownUsers();
    if (!known.some((u) => slugUser(u) === slug)) {
      known.push(cleanName);
      saveJSON("rp_users_v1", known);
    }
    const legacyPrefs = slug === "guest" ? loadJSON("rp_prefs_v1", null) : null;
    state.prefs = Object.assign(DEFAULT_PREFS(), loadJSON(profileKey(slug, "prefs"), legacyPrefs || {}));
    state.saved = loadJSON(profileKey(slug, "saved"), slug === "guest" ? loadJSON("rp_saved_v1", {}) : {});
    state.read = loadJSON(profileKey(slug, "read"), slug === "guest" ? loadJSON("rp_read_v1", {}) : {});
    state.activity = loadJSON(profileKey(slug, "activity"), slug === "guest" ? loadJSON("rp_activity_v1", []) : []);
  }
  function persistField(field, val) {
    saveJSON(profileKey(slugUser(state.user), field), val);
  }

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }
  function saveJSON(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch {}
  }

  function cleanHtml(s) {
    return String(s || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  }
  function normTitleKey(t) {
    return cleanHtml(t).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  }
  function canonicalDoi(doi) {
    return String(doi || "").replace(/^https?:\/\/(dx\.)?doi\.org\//i, "").replace(/^doi:\s*/i, "").trim().toLowerCase();
  }
  let oalCooldownUntil = 0;

  function journalBrandColor(journal) {
    const j = String(journal || "").toLowerCase();
    if (j.includes("nature geoscience")) return "#006837";
    if (j.includes("communications earth")) return "#0072B2";
    if (j.includes("nature")) return "#B91C1C";
    if (j.includes("science")) return "#991B1B";
    if (j.includes("earth and planetary science") || j.includes("epsl")) return "#C85A17";
    if (j.includes("geophysical research") || j.includes("jgr")) return "#004B87";
    if (j.includes("geophysical research letters") || j.includes("grl")) return "#1D4ED8";
    if (j.includes("geophysical journal") || j.includes("gji")) return "#002147";
    if (j.includes("tectonics")) return "#0F766E";
    if (j.includes("tectonophysics")) return "#B45309";
    if (j.includes("gondwana")) return "#7C2D12";
    if (j.includes("geology")) return "#15803D";
    if (j.includes("seismological society") || j.includes("bssa") || j.includes("srl")) return "#881337";
    if (j.includes("physics of the earth") || j.includes("pepi")) return "#4338CA";
    return "#005A70";
  }

  function springerFigUrl(doi) {
    const m = String(doi || "").match(/^10\.(1038|1007)\/s(\d+)-0?(\d{2})-0*(\d+)-\w/i);
    if (!m) return "";
    const [, , jnum, yy, anum] = m;
    return `https://media.springernature.com/m685/springer-static/image/art%3A${encodeURIComponent(doi)}/MediaObjects/${jnum}_20${yy}_${anum}_Fig1_HTML.png`;
  }
  function extractElsevierPii(url, altIds = []) {
    const m = String(url || "").match(/(?:pii\/|1-s2\.0-)(S[0-9X]{16})/i);
    if (m) return m[1].toUpperCase();
    for (const a of altIds || []) {
      if (/^S[0-9X]{16}$/i.test(String(a || ""))) return String(a).toUpperCase();
    }
    return "";
  }
  function elsevierGaUrl(url, altIds = []) {
    const pii = extractElsevierPii(url, altIds);
    return pii ? `https://ars.els-cdn.com/content/image/1-s2.0-${pii}-ga1.jpg` : "";
  }
  function buildImageCandidates(paper) {
    const urls = [];
    const add = (u) => { if (u && !urls.includes(u)) urls.push(u); };
    if (paper.image_url) add(paper.image_url);
    const sp = springerFigUrl(paper.doi);
    if (sp) { add(sp); add(sp.replace(/\.png$/, ".jpg")); add(sp.replace(/\.png$/, ".webp")); }
    const pii = paper.elsevier_pii || extractElsevierPii(paper.url) || extractElsevierPii(paper.image_url);
    if (pii) {
      add(`https://ars.els-cdn.com/content/image/1-s2.0-${pii}-ga1.jpg`);
      add(`https://ars.els-cdn.com/content/image/1-s2.0-${pii}-gr1.jpg`);
      add(`https://ars.els-cdn.com/content/image/1-s2.0-${pii}-gr2.jpg`);
      add(`https://ars.els-cdn.com/content/image/1-s2.0-${pii}-fx1.jpg`);
    }
    return urls;
  }
  function coverSvgDataUrl(paper) {
    const journal = (paper.journal || "Published Manuscript").slice(0, 32);
    const year = (paper.pub_date || "").slice(0, 4) || "2026";
    const title = (paper.title || "").slice(0, 82);
    const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    const dark = document.documentElement.getAttribute("data-theme") === "slate";
    const accent = journalBrandColor(paper.journal);
    const bg = dark ? "#162033" : "#F8FAFC";
    const fg = dark ? "#F1F5F9" : "#0F172A";
    const muted = dark ? "#94A3B8" : "#64748B";
    const wave = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.05)";
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="280" viewBox="0 0 480 280">
      <rect width="480" height="280" fill="${bg}"/>
      <path d="M0 215 Q120 175 240 210 T480 195 L480 280 L0 280 Z" fill="${wave}"/>
      <path d="M0 240 Q150 205 300 238 T480 225 L480 280 L0 280 Z" fill="${wave}"/>
      <rect x="0" y="0" width="480" height="8" fill="${accent}"/>
      <rect x="20" y="24" width="10" height="10" rx="2" fill="${accent}"/>
      <text x="38" y="34" font-family="Inter,sans-serif" font-size="13" font-weight="700" fill="${accent}">${esc(journal)}</text>
      <text x="460" y="34" text-anchor="end" font-family="Inter,sans-serif" font-size="13" font-weight="600" fill="${muted}">${esc(year)}</text>
      <foreignObject x="20" y="56" width="440" height="185">
        <div xmlns="http://www.w3.org/1999/xhtml" style="font-family:Georgia,serif;font-size:19px;line-height:1.38;color:${fg};font-weight:700;">${esc(title)}</div>
      </foreignObject>
    </svg>`;
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }
  function attachPaperImage(imgEl, paper) {
    const cands = buildImageCandidates(paper);
    const fallbackSvg = coverSvgDataUrl(paper);
    imgEl.loading = "lazy";
    imgEl.decoding = "async";
    imgEl.referrerPolicy = "no-referrer";
    imgEl.alt = paper.title || "";
    let idx = 0;
    const tryNext = () => {
      if (idx < cands.length) {
        imgEl.src = cands[idx++];
      } else {
        imgEl.onerror = null;
        imgEl.src = fallbackSvg;
      }
    };
    imgEl.onerror = tryNext;
    tryNext();
  }

  /* ---------------- Local Zero-API Personalization & Hot Reading ---------------- */
  function tokenize(text) {
    return (String(text || "").toLowerCase().match(/[a-z][a-z0-9\-]{1,}/g) || [])
      .filter((w) => w.length >= 2 && !STOPWORDS.has(w) && !/^\d+$/.test(w));
  }
  function extractFeatures(text) {
    const toks = tokenize(text);
    const feats = new Map();
    const add = (k, v) => feats.set(k, (feats.get(k) || 0) + v);
    for (const t of toks) {
      add(`w:${t}`, 1.0);
      if (t.length >= 5) {
        for (let i = 0; i <= t.length - 4; i++) add(`c:${t.slice(i, i + 4)}`, 0.25);
      }
    }
    for (let i = 0; i < toks.length - 1; i++) add(`b:${toks[i]} ${toks[i + 1]}`, 1.6);
    return feats;
  }
  function ageDecay(tsMs, halfLifeDays = 14) {
    const ageDays = Math.max(0, (Date.now() - (tsMs || Date.now())) / 86400000);
    return Math.exp((-Math.LN2 * ageDays) / halfLifeDays);
  }
  function buildUserProfile() {
    const prof = new Map();
    const weights = { highlight: 6.0, save: 5.0, open: 3.5, search: 3.0 };
    for (const act of state.activity.slice(0, 150)) {
      const w = (weights[act.type] || 2.0) * ageDecay(act.ts, 14);
      const feats = extractFeatures(`${act.query || ""} ${act.text || ""}`);
      for (const [k, v] of feats.entries()) prof.set(k, (prof.get(k) || 0) + v * w);
    }
    return prof;
  }
  function cosineSim(prof, feats) {
    if (!prof.size || !feats.size) return 0;
    let dot = 0, na = 0, nb = 0;
    for (const v of prof.values()) na += v * v;
    for (const [k, v] of feats.entries()) {
      nb += v * v;
      const pv = prof.get(k);
      if (pv) dot += pv * v;
    }
    return dot > 0 && na > 0 && nb > 0 ? dot / (Math.sqrt(na) * Math.sqrt(nb)) : 0;
  }
  function logActivity(type, query = "", text = "") {
    state.activity.unshift({ type, query: String(query || "").slice(0, 200), text: String(text || "").slice(0, 600), ts: Date.now() });
    if (state.activity.length > 300) state.activity.length = 300;
    persistField("activity", state.activity);
    renderChips();
  }
  function inferHotReading(excludeSet, topK = 4) {
    const scores = new Map();
    const display = new Map();
    const weights = { save: 5.0, open: 3.5, search: 3.0 };
    for (const act of state.activity.slice(0, 120)) {
      const w = (weights[act.type] || 2.0) * ageDecay(act.ts, 10);
      const q = String(act.query || "").trim().replace(/\s+/g, " ");
      if (act.type === "search" && q.length >= 3 && q.split(" ").length <= 4 && !/\b(19|20)\d{2}\b/.test(q)) {
        const k = q.toLowerCase();
        if (!excludeSet.has(k)) {
          scores.set(k, (scores.get(k) || 0) + w * 2.2);
          if (!display.has(k)) display.set(k, q);
        }
      }
      const toks = tokenize(act.text || "");
      const seen = new Set();
      for (let i = 0; i < toks.length - 1; i++) {
        if (toks[i].length < 3 || toks[i + 1].length < 3 || toks[i] === toks[i + 1]) continue;
        const bg = `${toks[i]} ${toks[i + 1]}`;
        if (seen.has(bg) || excludeSet.has(bg)) continue;
        seen.add(bg);
        scores.set(bg, (scores.get(bg) || 0) + w * 0.9);
        if (!display.has(bg)) display.set(bg, bg);
      }
    }
    const ranked = [...scores.entries()].sort((a, b) => b[1] - a[1]);
    const out = [];
    const chosen = [];
    for (const [k, sc] of ranked) {
      if (sc < 1.2) continue;
      const tset = new Set(k.split(" "));
      if (chosen.some((c) => [...tset].every((x) => c.has(x)) || [...c].every((x) => tset.has(x)))) continue;
      out.push(display.get(k) || k);
      chosen.push(tset);
      if (out.length >= topK) break;
    }
    return out;
  }
  function suggestRelatedKeywords(query, papers, topK = 4) {
    const qSet = new Set(tokenize(query));
    const df = new Map();
    for (const p of papers.slice(0, 24)) {
      const toks = tokenize(`${p.title || ""} ${(p.abstract || "").slice(0, 420)}`);
      const seen = new Set();
      for (let i = 0; i < toks.length - 1; i++) {
        if (toks[i].length < 3 || toks[i + 1].length < 3 || toks[i] === toks[i + 1]) continue;
        if (qSet.has(toks[i]) && qSet.has(toks[i + 1])) continue;
        const bg = `${toks[i]} ${toks[i + 1]}`;
        if (!seen.has(bg)) { seen.add(bg); df.set(bg, (df.get(bg) || 0) + 1); }
      }
    }
    const out = [];
    const used = new Set();
    for (const [bg, cnt] of [...df.entries()].sort((a, b) => b[1] - a[1])) {
      if (cnt < 2) break;
      const ws = bg.split(" ");
      if (ws.every((w) => used.has(w))) continue;
      out.push(bg);
      ws.forEach((w) => used.add(w));
      if (out.length >= topK) break;
    }
    return out;
  }

  /* ---------------- Manuscript Filtering, Dedup & Typo Correction ---------------- */
  function editDistance(a, b) {
    const m = a.length, n = b.length;
    const dp = Array.from({ length: m + 1 }, (_, i) => [i]);
    for (let j = 1; j <= n; j++) dp[0][j] = j;
    for (let i = 1; i <= m; i++) {
      for (let j = 1; j <= n; j++) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
          dp[i][j] = Math.min(dp[i][j], dp[i - 2][j - 2] + 1);
        }
      }
    }
    return dp[m][n];
  }
  function normalizeQuery(raw) {
    const text = String(raw || "").trim().replace(/\s+/g, " ");
    if (!text) return { text: "", corrected: false };
    let corrected = false;
    const out = text.split(" ").map((tok) => {
      const low = tok.toLowerCase().replace(/[^a-z]/g, "");
      if (low.length >= 5 && !STUDY_VOCAB.has(low)) {
        let best = "", bestD = 99;
        for (const v of STUDY_VOCAB) {
          if (Math.abs(v.length - low.length) > 2) continue;
          const d = editDistance(low, v);
          if (d < bestD && d <= (low.length >= 7 ? 2 : 1)) { bestD = d; best = v; }
        }
        if (best) {
          corrected = true;
          return tok[0] === tok[0].toUpperCase() ? best[0].toUpperCase() + best.slice(1) : best;
        }
      }
      return tok;
    });
    return { text: out.join(" "), corrected };
  }
  function isPreprint(p) {
    return PREPRINT_RE.test(`${p.doc_type || ""} ${p.journal || ""} ${p.doi || ""}`);
  }
  function isAcceptableManuscript(p) {
    const title = (p.title || "").trim();
    if (title.length < 8) return false;
    if (isPreprint(p)) return false;
    if (NON_MANUSCRIPT_TITLE_RE.test(title)) return false;
    if (/supplementary material|supporting information for|supplementary data/i.test(title)) return false;
    if (NON_MANUSCRIPT_JOURNAL_RE.test(p.journal || "")) return false;
    if (/(?:\.s\d+|\/supp|\/suppl|\/fig\d+|\/table\d+)$/i.test(p.doi || "")) return false;
    return true;
  }
  function deduplicatePapers(list) {
    const byKey = new Map();
    const order = [];
    const qual = (p) => (isPreprint(p) ? 0 : 100000) + (p.cited_by_count || 0) * 10 + ((p.abstract || "").length > 60 ? 5 : 0);
    for (const p of list) {
      const tk = normTitleKey(p.title);
      const key = tk.length >= 16 ? tk : (p.canonical_id || tk);
      if (!key) continue;
      if (!byKey.has(key)) {
        byKey.set(key, p);
        order.push(key);
      } else {
        const ex = byKey.get(key);
        if (qual(p) > qual(ex)) {
          if (!p.abstract && ex.abstract) p.abstract = ex.abstract;
          p.cited_by_count = Math.max(p.cited_by_count || 0, ex.cited_by_count || 0);
          byKey.set(key, p);
        } else {
          if (!ex.abstract && p.abstract) ex.abstract = p.abstract;
          ex.cited_by_count = Math.max(ex.cited_by_count || 0, p.cited_by_count || 0);
        }
      }
    }
    return order.map((k) => byKey.get(k));
  }

  /* ---------------- Citation Parser & Research Search ---------------- */
  function surnameVariants(sur) {
    const s = String(sur || "").replace(/[^A-Za-z\-']/g, "");
    if (s.length < 4) return [];
    const vars = [];
    if (/[bdfgklmnprstz]$/i.test(s) && s[s.length - 1].toLowerCase() !== s[s.length - 2].toLowerCase()) {
      vars.push(s + s[s.length - 1].toLowerCase());
    }
    const dedup = s.replace(/([A-Za-z])\1+/g, "$1");
    if (dedup.toLowerCase() !== s.toLowerCase() && dedup.length >= 3) vars.push(dedup);
    return [...new Set(vars)];
  }
  function parseCitationQuery(raw) {
    let text = String(raw || "").trim().replace(/\s+/g, " ");
    let year = null;
    const ym = text.match(/(?<!\d)(19[5-9]\d|20[0-3]\d)(?!\d)/);
    if (ym) { year = parseInt(ym[1], 10); text = `${text.slice(0, ym.index)} ${text.slice(ym.index + ym[0].length)}`.trim(); }
    const tokens = text.split(/[\s,;]+/).filter(Boolean);
    let journalIssn = "", journalLabel = "";
    const rem = [];
    for (const tok of tokens) {
      const k = tok.toLowerCase().replace(/[^a-z0-9]/g, "");
      if (JOURNAL_ALIASES[k] && !journalIssn) { [journalIssn, journalLabel] = JOURNAL_ALIASES[k]; continue; }
      rem.push(tok);
    }
    const hasCue = Boolean(year || journalIssn);
    let initial = "", author = "";
    let kwTokens = [...rem];

    if (rem.length >= 2 && /^[A-Za-z]\.?$/.test(rem[0]) && !STUDY_VOCAB.has(rem[1].toLowerCase()) && !SCI_SUFFIX_RE.test(rem[1])) {
      initial = rem[0][0].toUpperCase();
      author = rem[1][0].toUpperCase() + rem[1].slice(1);
      kwTokens = rem.slice(2);
    } else if (rem.length >= 2) {
      const unk = [];
      rem.forEach((tok, i) => {
        const c = tok.replace(/[^A-Za-z\-']/g, "");
        const cl = c.toLowerCase();
        const known = STUDY_VOCAB.has(cl) || PHASE_TERMS.has(cl) || c.length <= 2 || SCI_SUFFIX_RE.test(cl) || c.length >= 12;
        if (!known && /^[A-Za-z]{3,}$/.test(c)) unk.push(i);
      });
      if (hasCue && unk.length >= 1 && unk[0] === 0) {
        author = rem[0][0].toUpperCase() + rem[0].slice(1);
        kwTokens = rem.slice(1);
      } else if (!hasCue && unk.length === 1 && (unk[0] === 0 || unk[0] === rem.length - 1)) {
        const u = unk[0];
        author = rem[u][0].toUpperCase() + rem[u].slice(1);
        kwTokens.splice(u, 1);
      }
    }
    const swaps = initial && author && initial.toLowerCase() !== author[0].toLowerCase()
      ? [[author[0].toUpperCase(), initial.toUpperCase() + author.slice(1).toLowerCase()]]
      : [];
    return {
      initial,
      author,
      swaps,
      spellingVariants: author ? surnameVariants(author) : [],
      year,
      journalIssn,
      journalLabel,
      keywords: kwTokens.join(" "),
    };
  }

  function parseOpenAlex(w) {
    const title = cleanHtml(w.display_name || w.title || "");
    const doi = canonicalDoi(w.doi);
    const loc = w.primary_location || {};
    const src = loc.source || {};
    const url = loc.landing_page_url || (doi ? `https://doi.org/${doi}` : (w.id || ""));
    let abstract = "";
    if (w.abstract_inverted_index) {
      const pairs = [];
      for (const [word, idxs] of Object.entries(w.abstract_inverted_index)) {
        for (const i of idxs) pairs.push([i, word]);
      }
      pairs.sort((a, b) => a[0] - b[0]);
      abstract = pairs.map((p) => p[1]).join(" ").slice(0, 900);
    }
    return {
      canonical_id: doi ? `doi:${doi}` : `title:${normTitleKey(title).slice(0, 40)}`,
      doi,
      doc_type: String(w.type || "article").toLowerCase(),
      title,
      authors: (w.authorships || []).map((a) => cleanHtml(a.author?.display_name || "")).filter(Boolean).slice(0, 8),
      journal: cleanHtml(src.display_name || ""),
      issn: src.issn_l || (src.issn || [])[0] || "",
      pub_date: w.publication_date || (w.publication_year ? `${w.publication_year}-01-01` : ""),
      url,
      abstract,
      image_url: springerFigUrl(doi) || elsevierGaUrl(url),
      cited_by_count: Number(w.cited_by_count || 0),
    };
  }
  function parseCrossref(it) {
    const title = cleanHtml((it.title || [])[0] || "");
    const doi = canonicalDoi(it.DOI);
    let pubDate = "";
    for (const f of ["published-online", "published-print", "published", "issued", "created"]) {
      const parts = (((it[f] || {})["date-parts"]) || [[]])[0];
      if (parts && parts[0] != null) {
        const y = String(parts[0]).padStart(4, "0");
        const m = String(parts[1] || 1).padStart(2, "0");
        const d = String(parts[2] || 1).padStart(2, "0");
        pubDate = `${y}-${m}-${d}`;
        break;
      }
    }
    const url = it.URL || (doi ? `https://doi.org/${doi}` : "");
    const pii = extractElsevierPii(url, it["alternative-id"]);
    return {
      canonical_id: doi ? `doi:${doi}` : `title:${normTitleKey(title).slice(0, 40)}`,
      doi,
      doc_type: String(it.type || "journal-article").toLowerCase(),
      title,
      authors: (it.author || []).map((a) => `${a.given || ""} ${a.family || ""}`.trim() || a.name || "").filter(Boolean).slice(0, 8),
      journal: cleanHtml((it["container-title"] || [])[0] || ""),
      issn: (it.ISSN || [])[0] || "",
      pub_date: pubDate,
      url,
      abstract: cleanHtml(it.abstract || "").slice(0, 900),
      elsevier_pii: pii,
      image_url: springerFigUrl(doi) || elsevierGaUrl(url, it["alternative-id"]),
      cited_by_count: Number(it["is-referenced-by-count"] || 0),
    };
  }

  async function safeFetchJson(url, timeoutMs = 8000) {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const resp = await fetch(url, { signal: ctrl.signal, headers: { Accept: "application/json" } });
      if (resp.status === 429 && url.includes("api.openalex.org")) {
        oalCooldownUntil = Date.now() + 15 * 60 * 1000;
        return null;
      }
      if (!resp.ok) return null;
      return await resp.json();
    } catch {
      return null;
    } finally {
      clearTimeout(t);
    }
  }

  const SENTENCE_FILLER = new Set([
    "this", "that", "these", "those", "means", "mean", "ideal", "which", "requires", "require",
    "required", "would", "could", "should", "might", "must", "have", "has", "had", "been",
    "being", "difficulty", "difficult", "occurring", "occur", "occurs", "occurred", "beneath",
    "under", "below", "above", "greater", "less", "more", "most", "than", "from", "with",
    "without", "about", "into", "onto", "over", "very", "much", "many", "such", "here",
    "there", "where", "when", "while", "although", "however", "therefore", "thus", "hence",
    "because", "since", "between", "among", "during", "through", "within", "across", "around",
    "likely", "unlikely", "possible", "probably", "suggests", "suggest", "indicates", "indicate",
    "shows", "show", "demonstrate", "paper", "papers", "find", "talking", "want", "like",
  ]);

  function extractAdvancedQuery(raw) {
    const clean = String(raw || "")
      .replace(/[“”]/g, '"')
      .replace(/[‘’]/g, "'")
      .replace(/\s+/g, " ")
      .trim();

    // 1. Extract explicit quoted phrases ("melt for crustal flow", "crustal flow")
    const quotedPhrases = [];
    const withoutQuotes = clean.replace(/"([^"]{2,90})"/g, (_, inner) => {
      const p = inner.replace(/^[\s,;:.]+|[\s,;:.]+$/g, "").trim();
      if (p) quotedPhrases.push(p);
      return " ";
    });

    const words = clean.split(/\s+/).filter(Boolean);
    const isSentence = words.length >= 8;

    // 2. Extract quantitative thresholds like "7%", "5-10%", "100 km", "0.5 GPa"
    const quantTerms = [];
    for (const m of clean.matchAll(/\b\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*(?:%|wt%|vol%|km|gpa|mpa|ma|ga|hz)\b/gi)) {
      const qv = m[0].replace(/\s+/g, "");
      if (!quantTerms.includes(qv)) quantTerms.push(qv);
    }

    if (!isSentence) {
      return {
        raw: clean,
        isSentence: false,
        quotedPhrases,
        quantTerms,
        searchTerms: clean.replace(/"/g, "").trim(),
        scholarQuery: quotedPhrases.length
          ? [...quotedPhrases.map((p) => `"${p}"`), ...withoutQuotes.trim().split(/\s+/).filter(Boolean)].join(" ")
          : clean,
        label: "",
      };
    }

    // 3. Long pasted sentence -> extract core scientific concepts + thresholds
    const remTokens = (withoutQuotes.match(/[A-Za-z][A-Za-z0-9\-']*/g) || [])
      .map((t) => t.replace(/^'+|'+$/g, ""))
      .filter((t) => {
        const tl = t.toLowerCase();
        if (SENTENCE_FILLER.has(tl) || STOPWORDS.has(tl)) return false;
        if (t.length <= 2 && !PHASE_TERMS.has(tl)) return false;
        return true;
      });

    const uniqueRem = [];
    const seen = new Set(quotedPhrases.flatMap((p) => p.toLowerCase().split(/\s+/)));
    for (const t of remTokens) {
      const tl = t.toLowerCase();
      if (!seen.has(tl)) { seen.add(tl); uniqueRem.push(t); }
    }

    const coreParts = [...quotedPhrases, ...uniqueRem.slice(0, 6), ...quantTerms.slice(0, 2)];
    const scholarParts = [
      ...quotedPhrases.map((p) => `"${p}"`),
      ...uniqueRem.slice(0, 5),
      ...quantTerms.slice(0, 2).map((q) => `"${q}"`),
    ];
    return {
      raw: clean,
      isSentence: true,
      quotedPhrases,
      quantTerms,
      searchTerms: coreParts.join(" ").trim() || clean,
      scholarQuery: scholarParts.join(" ").trim() || clean,
      label: `Extracted from sentence: ${[...quotedPhrases.map((p) => `"${p}"`), ...uniqueRem.slice(0, 5), ...quantTerms.slice(0, 2)].join(" · ")}`,
    };
  }

  function scoreManuscriptGoogleStyle(paper, queryText, qTokens, userProf, quotedPhrases = [], quantTerms = []) {
    const titleL = (paper.title || "").toLowerCase();
    const absL = (paper.abstract || "").toLowerCase();
    const fullL = `${titleL} ${absL}`;
    const phraseL = queryText.toLowerCase().trim();
    let sc = 0;

    // Strong boost for exact quoted phrases
    for (const qp of quotedPhrases) {
      const qpl = qp.toLowerCase();
      if (titleL.includes(qpl)) sc += 55;
      else if (absL.includes(qpl)) sc += 35;
    }
    // Quantitative threshold boost (e.g., "7%", "5%")
    for (const qt of quantTerms) {
      if (fullL.includes(qt.toLowerCase())) sc += 22;
    }
    if (!quotedPhrases.length && phraseL.length >= 4) {
      if (titleL.includes(phraseL)) sc += 40;
      else if (absL.includes(phraseL)) sc += 18;
    }

    if (qTokens.length) {
      let titleHits = 0, absHits = 0;
      for (const t of qTokens) {
        if (titleL.includes(t)) titleHits++;
        else if (absL.includes(t)) absHits++;
      }
      sc += (titleHits / qTokens.length) * 34 + absHits * 7;
    }
    sc += Math.min(28, Math.log1p(Math.max(0, paper.cited_by_count || 0)) * 5.8);
    const yr = parseInt((paper.pub_date || "").slice(0, 4), 10) || 0;
    if (yr >= 2022) sc += 4;
    else if (yr >= 2018) sc += 2;
    sc += cosineSim(userProf, extractFeatures(`${paper.title} ${paper.abstract} ${paper.journal}`)) * 20;
    return sc;
  }

  async function runResearchSearch(query, sort = "relevance", scope = "19", page = 1) {
    const adv = extractAdvancedQuery(query);
    if (!adv.isSentence && !adv.quotedPhrases.length && !adv.quantTerms.length) {
      const parsed = parseCitationQuery(query);
      const isCitation = Boolean(parsed.author || parsed.year || parsed.journalIssn);
      if (isCitation) {
        const res = await runCitationSearch(query, parsed, sort, page);
        if (res.items.length > 0 || parsed.year || parsed.journalIssn) {
          res.scholarQuery = query;
          return res;
        }
      }
    }
    return await runPlainSearch(query, sort, scope, page, adv);
  }

  async function runPlainSearch(query, sort, scope, page, adv = null) {
    const advInfo = adv || extractAdvancedQuery(query);
    const { text: effQ, corrected } = advInfo.isSentence
      ? { text: advInfo.searchTerms, corrected: false }
      : normalizeQuery(advInfo.searchTerms);
    const hasLgq = /\b(?:lgq|qlg|lg[\s\-]+q)\b/i.test(effQ);
    const useFullText = advInfo.isSentence || advInfo.quotedPhrases.length > 0 || advInfo.quantTerms.length > 0;
    const oalTypes = "article|review|book-chapter";
    const crTypes = "type:journal-article,type:book-chapter,type:monograph";
    const oalSortMap = { relevance: "relevance_score:desc", newest: "publication_date:desc", oldest: "publication_date:asc", cited: "cited_by_count:desc" };
    const fieldF = scope && scope !== "all" ? `primary_topic.field.id:${scope},` : "";

    let oalUrl = "";
    const canUseOal = state.prefs.useOpenAlex && Date.now() >= oalCooldownUntil;
    if (canUseOal) {
      const keyQ = state.prefs.openAlexKey ? `&api_key=${encodeURIComponent(state.prefs.openAlexKey)}` : "";
      if (hasLgq) {
        const rest = effQ.replace(/\b(?:lgq|qlg|lg[\s\-]+q)\b/gi, "").trim();
        const boolQ = rest ? `("Lg Q" OR "Lg-wave Q" OR "Lg attenuation" OR "LgQ") AND (${rest})` : `("Lg Q" OR "Lg-wave Q" OR "Lg attenuation" OR "LgQ")`;
        oalUrl = `https://api.openalex.org/works?filter=${fieldF}type:${oalTypes},title_and_abstract.search:${encodeURIComponent(boolQ)}&sort=${oalSortMap[sort] || oalSortMap.relevance}&per-page=35&page=${page}${keyQ}`;
      } else if (useFullText) {
        // OpenAlex fulltext.search searches inside open-access full-text body paragraphs (e.g., "7%" + "crustal flow")
        oalUrl = `https://api.openalex.org/works?filter=${fieldF}type:${oalTypes},fulltext.search:${encodeURIComponent(effQ)}&sort=${oalSortMap[sort] || oalSortMap.relevance}&per-page=35&page=${page}${keyQ}`;
      } else {
        oalUrl = `https://api.openalex.org/works?search=${encodeURIComponent(effQ)}&filter=${fieldF}type:${oalTypes}&sort=${oalSortMap[sort] || oalSortMap.relevance}&per-page=35&page=${page}${keyQ}`;
      }
    }

    const crQ = hasLgq ? effQ.replace(/\b(?:lgq|qlg)\b/gi, "Lg Q attenuation") : effQ;
    const crRows = 80;
    const crOffset = sort === "relevance" ? (page - 1) * PAGE_SIZE : 0;
    const crUrl = `https://api.crossref.org/works?query.bibliographic=${encodeURIComponent(crQ)}&filter=${crTypes}&sort=relevance&order=desc&rows=${crRows}&offset=${crOffset}`;

    const [oalJson, crJson] = await Promise.all([
      oalUrl ? safeFetchJson(oalUrl) : Promise.resolve(null),
      safeFetchJson(crUrl),
    ]);

    const collected = [];
    const oalResults = oalJson?.results || [];
    const oalTotal = Number(oalJson?.meta?.count || 0);
    for (const w of oalResults) {
      const p = parseOpenAlex(w);
      if (isAcceptableManuscript(p)) collected.push(p);
    }

    const crItems = crJson?.message?.items || [];
    const qToks = tokenize(crQ).filter((t) => t.length >= 3);
    for (const it of crItems) {
      const p = parseCrossref(it);
      if (!isAcceptableManuscript(p)) continue;
      const hay = `${p.title} ${p.abstract} ${p.journal}`.toLowerCase();
      if (hasLgq && !/\b(?:lg|lgq|qlg)\b/.test(hay)) continue;
      if (qToks.length && !qToks.some((t) => hay.includes(t))) continue;
      collected.push(p);
    }

    let deduped = deduplicatePapers(collected);
    const prof = buildUserProfile();
    const rankTokens = tokenize(effQ).filter((t) => t.length >= 2);
    if (sort === "relevance") {
      deduped = deduped
        .map((p) => ({
          p,
          sc: scoreManuscriptGoogleStyle(p, effQ, rankTokens, prof, advInfo.quotedPhrases, advInfo.quantTerms),
        }))
        .sort((a, b) => b.sc - a.sc)
        .map((x) => x.p);
    } else if (sort === "newest") {
      deduped.sort((a, b) => (b.pub_date || "").localeCompare(a.pub_date || ""));
    } else if (sort === "oldest") {
      deduped.sort((a, b) => (a.pub_date || "9999").localeCompare(b.pub_date || "9999"));
    } else if (sort === "cited") {
      deduped.sort((a, b) => (b.cited_by_count || 0) - (a.cited_by_count || 0));
    }

    let items, totalCount, hasNext;
    if (sort !== "relevance") {
      const start = (page - 1) * PAGE_SIZE;
      items = deduped.slice(start, start + PAGE_SIZE);
      totalCount = deduped.length;
      hasNext = start + PAGE_SIZE < deduped.length;
    } else {
      items = deduped.slice(0, PAGE_SIZE);
      totalCount = oalTotal > 0 ? oalTotal : 0;
      const hasMore = oalResults.length >= PAGE_SIZE || crItems.length >= PAGE_SIZE || deduped.length > PAGE_SIZE;
      hasNext = items.length > 0 && hasMore && page < 25 && (totalCount === 0 || page * PAGE_SIZE < totalCount);
    }

    return {
      query,
      effectiveQuery: effQ,
      corrected,
      interpretation: advInfo.label || (advInfo.quotedPhrases.length ? `Phrase search: ${advInfo.scholarQuery}` : ""),
      scholarQuery: advInfo.scholarQuery || effQ,
      matchTerms: [...advInfo.quotedPhrases, ...advInfo.quantTerms, ...rankTokens.slice(0, 5)],
      items,
      page,
      totalCount,
      hasNext,
    };
  }

  async function runCitationSearch(query, parsed, sort, page) {
    const kwNorm = normalizeQuery(parsed.keywords);
    const crTypes = "type:journal-article,type:book-chapter,type:monograph";
    const variants = [];
    if (parsed.author) variants.push([parsed.initial, parsed.author]);
    for (const sw of parsed.swaps) variants.push(sw);
    for (const sp of parsed.spellingVariants) variants.push([parsed.initial, sp]);

    const kwExpanded = /\blg\b/i.test(kwNorm.text) ? `${kwNorm.text} guided wave` : kwNorm.text;
    const urls = [];
    for (const [, sur] of variants.slice(0, 3)) {
      const filters = [crTypes];
      if (parsed.journalIssn) filters.push(`issn:${parsed.journalIssn}`);
      if (parsed.year) filters.push(`from-pub-date:${parsed.year}-01-01,until-pub-date:${parsed.year}-12-31`);
      const base = `https://api.crossref.org/works?query.author=${encodeURIComponent(sur)}&filter=${filters.join(",")}&rows=30`;
      if (kwExpanded) urls.push(`${base}&query=${encodeURIComponent(kwExpanded)}`);
      if (parsed.year || parsed.journalIssn) urls.push(base);
    }

    const resps = await Promise.all(urls.slice(0, 4).map((u) => safeFetchJson(u)));
    const all = [];
    for (const r of resps) {
      for (const it of r?.message?.items || []) {
        const p = parseCrossref(it);
        if (isAcceptableManuscript(p)) all.push(p);
      }
    }
    const deduped = deduplicatePapers(all);
    const kwToks = tokenize(kwNorm.text);

    const scored = [];
    let matchedAuthorLabel = "";
    for (const p of deduped) {
      let auScore = 0;
      const firstAu = (p.authors[0] || "").toLowerCase();
      const allAu = p.authors.join(" ").toLowerCase();
      for (const [vIdx, [vi, vs]] of variants.entries()) {
        const vsl = vs.toLowerCase();
        const hasFirst = firstAu.includes(vsl) && (!vi || firstAu.split(/\s+/).some((t) => t.startsWith(vi.toLowerCase())));
        if (hasFirst) { auScore = Math.max(auScore, vIdx === 0 ? 55 : 48); if (vIdx > 0 && !matchedAuthorLabel) matchedAuthorLabel = p.authors[0]; }
        else if (allAu.includes(vsl)) { auScore = Math.max(auScore, 22); }
      }
      if (parsed.author && auScore === 0) continue;
      const hay = `${p.title} ${p.abstract}`.toLowerCase();
      const kwHits = kwToks.filter((t) => hay.includes(t)).length;
      const guidedBonus = /\blg\b/i.test(kwNorm.text) && /guided[\s\-]wave/.test(hay) ? 10 : 0;
      const citeBonus = Math.min(30, Math.log1p(p.cited_by_count || 0) * 6.5);
      scored.push({ p, score: auScore + kwHits * 14 + guidedBonus + citeBonus + (isPreprint(p) ? 0 : 6) });
    }

    if (sort === "newest") scored.sort((a, b) => (b.p.pub_date || "").localeCompare(a.p.pub_date || ""));
    else if (sort === "oldest") scored.sort((a, b) => (a.p.pub_date || "9999").localeCompare(b.p.pub_date || "9999"));
    else if (sort === "cited") scored.sort((a, b) => (b.p.cited_by_count || 0) - (a.p.cited_by_count || 0));
    else scored.sort((a, b) => b.score - a.score);

    const start = (page - 1) * PAGE_SIZE;
    const items = scored.slice(start, start + PAGE_SIZE).map((x) => x.p);
    const parts = [];
    if (parsed.author) parts.push(`author ${matchedAuthorLabel || (parsed.initial ? `${parsed.initial}. ${parsed.author}` : parsed.author)}`);
    if (parsed.year) parts.push(String(parsed.year));
    if (parsed.journalLabel) parts.push(parsed.journalLabel);
    if (kwNorm.text) parts.push(`"${kwNorm.text}"`);
    return {
      query,
      effectiveQuery: parts.join(" · "),
      corrected: kwNorm.corrected || Boolean(matchedAuthorLabel),
      interpretation: parts.join(" · "),
      items,
      page,
      totalCount: scored.length,
      hasNext: start + PAGE_SIZE < scored.length,
    };
  }

  /* ---------------- Inline AI Assistant (Built-in Local + BYOK / Ollama) ---------------- */
  function runBuiltInLocalAI(userPrompt, papers) {
    const list = papers.slice(0, 12);
    if (!list.length) return "No papers are currently displayed. Run a Research Search or switch to Daily Feed first.";
    const pLow = userPrompt.toLowerCase();
    const related = suggestRelatedKeywords(state.searchQuery || "", list, 6);
    const topCited = [...list].sort((a, b) => (b.cited_by_count || 0) - (a.cited_by_count || 0)).slice(0, 3);
    const years = list.map((p) => (p.pub_date || "").slice(0, 4)).filter((y) => /^\d{4}$/.test(y)).sort();
    const span = years.length ? `${years[0]}–${years[years.length - 1]}` : "recent";

    if (pLow.includes("next") || pLow.includes("suggest")) {
      const hot = inferHotReading(new Set(), 4);
      return [
        `Suggested next searches (based on these ${list.length} papers & your reading history):`,
        ...related.map((r, i) => `  ${i + 1}. ${r}`),
        hot.length ? `\nYour current Hot Reading focus:\n  • ${hot.join(" · ")}` : "",
      ].join("\n").trim();
    }
    if (pLow.includes("method") || pLow.includes("region")) {
      const journals = [...new Set(list.map((p) => p.journal).filter(Boolean))].slice(0, 5);
      return [
        `Scope across ${list.length} visible papers (${span}):`,
        `• Recurring concepts / methods: ${related.join(", ") || "general solid-Earth geophysics"}`,
        `• Primary journals: ${journals.join(", ") || "mixed"}`,
        `• Highest-cited anchor papers:\n` + topCited.map((p) => `  - (${(p.pub_date || "").slice(0, 4)}) ${p.title} [Cited ${p.cited_by_count || 0}]`).join("\n"),
      ].join("\n");
    }
    return [
      `Synthesis of ${list.length} displayed papers (${span}):`,
      `• Key themes: ${related.slice(0, 4).join(", ") || "literature overview"}`,
      `• Top anchor manuscripts:\n` + topCited.map((p, i) => `  ${i + 1}. ${p.title} (${p.journal || "Preprint"}, ${(p.pub_date || "").slice(0, 4)}, Cited ${p.cited_by_count || 0})`).join("\n"),
      `\nTip: Configure a free Gemini API key or Local Ollama in ⚙ Provider for full generative Q&A right inside this panel.`,
    ].join("\n");
  }

  async function callInlineLLM(prompt, papers) {
    const prov = state.prefs.aiProvider || "local";
    if (prov === "local") return { ok: true, text: runBuiltInLocalAI(prompt, papers) };
    const key = (state.prefs.aiKey || "").trim();
    const model = (state.prefs.aiModel || AI_PROVIDERS[prov]?.defaultModel || "").trim();
    const baseUrl = (state.prefs.aiBaseUrl || "http://localhost:11434").replace(/\/+$/, "");
    if (prov !== "ollama" && !key) return { ok: false, text: `No API key saved for ${AI_PROVIDERS[prov]?.label}. Click ⚙ Provider above.` };

    const ctx = papers.slice(0, 8).map((p, i) => `${i + 1}. (${(p.pub_date || "").slice(0, 4)}) ${p.title} — ${p.journal || "Preprint"} [Cited ${p.cited_by_count || 0}]`).join("\n");
    const fullPrompt = `You are a concise scientific research assistant. Answer clearly using bullet points.\n\nCurrently displayed papers:\n${ctx || "(none)"}\n\nUser request: ${prompt}`;

    try {
      if (prov === "gemini") {
        const tryGemini = async (m) => fetch(
          `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(m)}:generateContent?key=${encodeURIComponent(key)}`,
          { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ contents: [{ parts: [{ text: fullPrompt }] }] }) }
        );
        let mdl = model.replace(/^models\//, "") || "gemini-flash-latest";
        let resp = await tryGemini(mdl);
        if (resp.status === 400 || resp.status === 404) {
          const listJ = await safeFetchJson(`https://generativelanguage.googleapis.com/v1beta/models?key=${encodeURIComponent(key)}`);
          const cands = (listJ?.models || [])
            .filter((m) => (m.supportedGenerationMethods || []).includes("generateContent"))
            .map((m) => String(m.name || "").replace(/^models\//, ""))
            .filter((n) => /gemini/i.test(n) && !/tts|image|imagen|veo|embedding|audio/i.test(n));
          for (const alt of ["gemini-flash-latest", ...cands].slice(0, 5)) {
            if (alt === mdl) continue;
            resp = await tryGemini(alt);
            mdl = alt;
            if (resp.ok) { state.prefs.aiModel = alt; persistField("prefs", state.prefs); break; }
          }
        }
        if (!resp.ok) return { ok: false, text: `Gemini (${mdl}) HTTP ${resp.status}: ${(await resp.text()).slice(0, 180)}` };
        const j = await resp.json();
        const txt = (j.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("").trim();
        return { ok: Boolean(txt), text: txt || "Empty response from Gemini." };
      }
      if (prov === "openai" || prov === "grok") {
        const ep = prov === "openai" ? "https://api.openai.com/v1/chat/completions" : "https://api.x.ai/v1/chat/completions";
        const resp = await fetch(ep, {
          method: "POST",
          headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
          body: JSON.stringify({ model, messages: [{ role: "user", content: fullPrompt }], temperature: 0.2 }),
        });
        if (!resp.ok) return { ok: false, text: `${prov.toUpperCase()} HTTP ${resp.status}: ${(await resp.text()).slice(0, 180)}` };
        const j = await resp.json();
        return { ok: true, text: j.choices?.[0]?.message?.content?.trim() || "Empty response." };
      }
      if (prov === "ollama") {
        const resp = await fetch(`${baseUrl}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model, messages: [{ role: "user", content: fullPrompt }], stream: false }),
        });
        if (!resp.ok) return { ok: false, text: `Ollama HTTP ${resp.status}` };
        const j = await resp.json();
        return { ok: true, text: j.message?.content?.trim() || "Empty response from Ollama." };
      }
      return { ok: false, text: "Selected provider blocks browser CORS; use Gemini, OpenAI, Grok, Local Ollama, or Built-in Local AI." };
    } catch (err) {
      return { ok: false, text: `Connection error: ${err.message || err}` };
    }
  }

  /* ---------------- UI Rendering ---------------- */
  const $ = (id) => document.getElementById(id);

  function renderChips() {
    const row = $("chipRow");
    row.innerHTML = "";
    const addChip = (label, active, onClick, title = "") => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `chip-btn${active ? " active" : ""}`;
      b.textContent = label;
      if (title) b.title = title;
      b.addEventListener("click", onClick);
      row.appendChild(b);
    };
    addChip("Daily Feed", state.mode === "feed", () => {
      state.mode = "feed";
      state.feedPage = 1;
      $("savedBtn").classList.remove("active");
      renderAll();
    });
    const pinned = state.prefs.quickKeywords || [];
    for (const kw of pinned) {
      addChip(kw, state.mode === "search" && state.searchQuery.toLowerCase() === kw.toLowerCase(), () => triggerSearch(kw, 1));
    }
    const hot = inferHotReading(new Set(pinned.map((k) => k.toLowerCase())), 4);
    for (const h of hot) {
      addChip(`🔥 ${h}`, state.mode === "search" && state.searchQuery.toLowerCase() === h.toLowerCase(), () => triggerSearch(h, 1), "Hot Reading — learned locally from your recent searches & reading");
    }
  }

  function buildCard(paper) {
    const card = document.createElement("article");
    card.className = "paper-card";
    const cid = paper.canonical_id || paper.doi || normTitleKey(paper.title);
    const targetUrl = paper.url || (paper.doi ? `https://doi.org/${paper.doi}` : `https://scholar.google.com/scholar?q=${encodeURIComponent(paper.title)}`);

    const imgLink = document.createElement("a");
    imgLink.className = "paper-thumb-link";
    imgLink.href = targetUrl;
    imgLink.target = "_blank";
    imgLink.rel = "noopener";
    const img = document.createElement("img");
    attachPaperImage(img, paper);
    imgLink.appendChild(img);
    imgLink.addEventListener("click", () => onPaperOpen(paper, cid));
    card.appendChild(imgLink);

    const body = document.createElement("div");
    body.className = "paper-body";

    const pill = document.createElement("span");
    pill.className = "journal-pill";
    pill.style.background = journalBrandColor(paper.journal);
    pill.textContent = (paper.journal || "Manuscript").slice(0, 34);
    body.appendChild(pill);

    const titleA = document.createElement("a");
    titleA.className = `paper-title${state.read[cid] ? " read" : ""}`;
    titleA.href = targetUrl;
    titleA.target = "_blank";
    titleA.rel = "noopener";
    titleA.textContent = paper.title || "Untitled";
    if (paper.abstract) titleA.title = paper.abstract.slice(0, 320);
    titleA.addEventListener("click", () => onPaperOpen(paper, cid));
    body.appendChild(titleA);

    if (paper.authors?.length) {
      const au = document.createElement("div");
      au.className = "paper-authors";
      au.textContent = paper.authors.slice(0, 6).join(", ") + (paper.authors.length > 6 ? " et al." : "");
      body.appendChild(au);
    }
    if (state.mode === "search" && paper.abstract) {
      const terms = (state.searchData?.matchTerms || []).filter((t) => t.length >= 2);
      const sents = paper.abstract.split(/(?<=[.!?])\s+/);
      const bestSent = sents.find((s) => terms.some((t) => s.toLowerCase().includes(t.toLowerCase())));
      if (bestSent) {
        const sn = document.createElement("div");
        sn.className = "paper-snippet";
        sn.textContent = bestSent.length > 180 ? bestSent.slice(0, 178) + "…" : bestSent;
        body.appendChild(sn);
      }
    }
    card.appendChild(body);

    const metaRow = document.createElement("div");
    metaRow.className = "paper-meta-row";
    const bits = [(paper.pub_date || "").slice(0, 10)];
    if (paper.cited_by_count > 0) bits.push(`Cited ${paper.cited_by_count}`);
    const meta = document.createElement("span");
    meta.className = "paper-meta";
    meta.textContent = bits.filter(Boolean).join("  ·  ");
    metaRow.appendChild(meta);

    const acts = document.createElement("div");
    acts.className = "paper-actions";

    const linkBtn = document.createElement("button");
    linkBtn.type = "button";
    linkBtn.className = "mini-btn";
    linkBtn.textContent = "🔗";
    linkBtn.title = "Show citing & linked papers pointing to this research in the right rail";
    linkBtn.addEventListener("click", () => loadPointingResearch(paper));
    acts.appendChild(linkBtn);

    const aiBtn = document.createElement("button");
    aiBtn.type = "button";
    aiBtn.className = "mini-btn";
    aiBtn.textContent = "✦ AI";
    aiBtn.title = "Analyze this paper inside the inline AI drawer";
    aiBtn.addEventListener("click", () => {
      openAiDrawer();
      sendAiPrompt(`Briefly explain the core contribution and relevance of: "${paper.title}" (${paper.journal || ""}, ${(paper.pub_date || "").slice(0, 4)})`, [paper]);
    });
    acts.appendChild(aiBtn);

    const isStarred = Boolean(state.saved[cid]);
    const starBtn = document.createElement("button");
    starBtn.type = "button";
    starBtn.className = `mini-btn${isStarred ? " starred" : ""}`;
    starBtn.textContent = isStarred ? "★ Saved" : "☆ Save";
    starBtn.addEventListener("click", () => toggleSave(paper, cid));
    acts.appendChild(starBtn);

    metaRow.appendChild(acts);
    card.appendChild(metaRow);
    return card;
  }

  function onPaperOpen(paper, cid) {
    state.read[cid] = true;
    persistField("read", state.read);
    logActivity("open", "", `${paper.title || ""} ${(paper.abstract || "").slice(0, 320)}`);
  }

  function toggleSave(paper, cid) {
    if (state.saved[cid]) {
      delete state.saved[cid];
    } else {
      state.saved[cid] = paper;
      logActivity("save", "", `${paper.title || ""} ${(paper.abstract || "").slice(0, 320)}`);
    }
    persistField("saved", state.saved);
    renderAll();
  }

  function renderPagination(curPage, maxPage, hasNext, onGoto) {
    const show = curPage > 1 || hasNext || maxPage > 1;
    for (const el of [$("topPagination"), $("bottomPagination")]) {
      el.innerHTML = "";
      el.classList.toggle("hidden", !show);
      if (!show) continue;
      const prev = document.createElement("button");
      prev.className = "tool-btn";
      prev.textContent = "← Prev";
      prev.disabled = curPage <= 1;
      prev.addEventListener("click", () => onGoto(curPage - 1));
      el.appendChild(prev);

      let start = Math.max(1, curPage - 2);
      const end = Math.min(maxPage, start + 4);
      start = Math.max(1, end - 4);
      for (let n = start; n <= end; n++) {
        const b = document.createElement("button");
        b.className = `page-num-btn ${n === curPage ? "primary-btn" : "tool-btn"}`;
        b.textContent = String(n);
        b.disabled = n === curPage;
        b.addEventListener("click", () => onGoto(n));
        el.appendChild(b);
      }

      const next = document.createElement("button");
      next.className = "tool-btn";
      next.textContent = "Next →";
      next.disabled = !hasNext && curPage >= maxPage;
      next.addEventListener("click", () => onGoto(curPage + 1));
      el.appendChild(next);
    }
  }

  function renderAll() {
    $("savedBtn").textContent = `Saved ★ (${Object.keys(state.saved).length})`;
    $("accountBtn").textContent = state.user && state.user !== "Guest" ? `👤 ${state.user}` : "👤 Sign In";
    $("aiModeBadge").textContent = `${AI_PROVIDERS[state.prefs.aiProvider]?.label || "Local AI"}${state.prefs.aiProvider !== "local" ? ` · ${state.prefs.aiModel}` : ""}`;
    renderChips();

    const isSearch = state.mode === "search";
    const isSaved = state.mode === "saved";
    $("searchBanner").classList.toggle("hidden", !isSearch);
    $("featuredSection").classList.toggle("hidden", isSearch || isSaved || !state.feed.featured?.length);
    $("feedFilterBar").classList.toggle("hidden", isSearch);

    const grid = $("articlesGrid");
    grid.innerHTML = "";

    if (isSearch) {
      const d = state.searchData;
      $("listHeading").textContent = "Research Search Results";
      if (!d) {
        $("listCount").textContent = "";
        grid.innerHTML = `<div class="empty-state">Searching published manuscripts…</div>`;
        renderPagination(1, 1, false, () => {});
        renderDiscoveryRail();
        return;
      }
      const items = d.items || [];
      state.visibleItems = items;
      $("searchBannerText").textContent = d.interpretation
        ? `Interpreted as: ${d.interpretation} · Page ${d.page}`
        : d.corrected
        ? `Showing results for "${d.effectiveQuery}" (corrected from "${d.query}") · Page ${d.page}`
        : `Research Search: "${d.effectiveQuery}" · Page ${d.page}`;
      const isPinned = (state.prefs.quickKeywords || []).some((k) => k.toLowerCase() === (d.effectiveQuery || "").toLowerCase());
      $("pinKwBtn").textContent = isPinned ? "✓ Pinned" : "+ Pin";
      $("scholarFullTextBtn").href = `https://scholar.google.com/scholar?q=${encodeURIComponent(d.scholarQuery || d.effectiveQuery || d.query)}`;
      $("listCount").textContent = d.totalCount > items.length && d.totalCount <= 25000
        ? `· ${items.length} shown (Page ${d.page} · ~${d.totalCount.toLocaleString()} matches)`
        : `· ${items.length} manuscripts on Page ${d.page}`;

      if (!items.length) {
        grid.innerHTML = `<div class="empty-state">No published manuscripts matched this query.</div>`;
      } else {
        items.forEach((p) => grid.appendChild(buildCard(p)));
      }
      const maxP = d.totalCount > 0 && d.totalCount <= 25000
        ? Math.max(d.page, Math.min(25, Math.ceil(d.totalCount / PAGE_SIZE)))
        : Math.min(25, Math.max(d.page + (d.hasNext ? 4 : 0), d.hasNext ? 5 : d.page));
      renderPagination(d.page, maxP, d.hasNext, (pg) => triggerSearch(state.searchQuery, pg));
      renderDiscoveryRail();
      return;
    }

    // Feed or Saved view
    if (!isSaved && state.feed.featured?.length) {
      const fg = $("featuredGrid");
      fg.innerHTML = "";
      state.feed.featured.slice(0, 3).forEach((p) => fg.appendChild(buildCard(p)));
    }

    let pool = isSaved ? Object.values(state.saved) : [...(state.feed.latest || [])];
    if (state.feedJournal) pool = pool.filter((p) => (p.journal || "").toLowerCase().includes(state.feedJournal.toLowerCase()));
    if (state.feedFilter) {
      const q = state.feedFilter.toLowerCase();
      pool = pool.filter((p) => `${p.title} ${p.abstract} ${p.journal} ${(p.authors || []).join(" ")}`.toLowerCase().includes(q));
    }

    if (state.feedSort === "latest") {
      pool.sort((a, b) => (b.pub_date || "").localeCompare(a.pub_date || ""));
    } else if (state.feedSort === "for_you") {
      const prof = buildUserProfile();
      pool.sort((a, b) => {
        const sa = cosineSim(prof, extractFeatures(`${a.title} ${a.abstract} ${a.journal}`)) * 100 + (a.score || 0) * 0.35;
        const sb = cosineSim(prof, extractFeatures(`${b.title} ${b.abstract} ${b.journal}`)) * 100 + (b.score || 0) * 0.35;
        return sb - sa;
      });
    }

    const totalPages = Math.max(1, Math.ceil(pool.length / PAGE_SIZE));
    state.feedPage = Math.max(1, Math.min(totalPages, state.feedPage));
    const start = (state.feedPage - 1) * PAGE_SIZE;
    const pageItems = pool.slice(start, start + PAGE_SIZE);
    state.visibleItems = pageItems;

    $("listHeading").textContent = isSaved ? "Saved Papers ★" : "Latest Journal Articles";
    $("listCount").textContent = `· ${pool.length} articles`;
    if (!pageItems.length) {
      grid.innerHTML = `<div class="empty-state">${isSaved ? "No saved papers yet." : "No articles match the current filter."}</div>`;
    } else {
      pageItems.forEach((p) => grid.appendChild(buildCard(p)));
    }
    renderPagination(state.feedPage, totalPages, state.feedPage < totalPages, (pg) => {
      state.feedPage = pg;
      renderAll();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    renderDiscoveryRail();
  }

  async function triggerSearch(query, page = 1) {
    const q = String(query || "").trim();
    if (!q) return;
    state.mode = "search";
    state.searchQuery = q;
    state.searchPage = page;
    state.searchData = null;
    $("searchInput").value = q;
    $("savedBtn").classList.remove("active");
    if (page === 1) logActivity("search", q, "");
    renderAll();

    const scope = $("scopeSelect").value || "19";
    const data = await runResearchSearch(q, state.searchSort, scope, page);
    if (state.mode === "search" && state.searchQuery === q && state.searchPage === page) {
      state.searchData = data;
      renderAll();
      window.scrollTo({ top: 0, behavior: "smooth" });
      if (data.items?.length) loadPointingResearch(data.items[0]);
    }
  }

  /* ---------------- Inline AI Drawer Wiring ---------------- */
  function openAiDrawer() {
    $("aiDrawer").classList.remove("hidden");
    if (!$("aiMessages").children.length) {
      appendAiMsg("bot", "Inline Research AI is ready inside this page. Pick a quick action above or ask a question about the currently displayed papers.");
    }
  }
  function appendAiMsg(role, text) {
    const div = document.createElement("div");
    div.className = `ai-msg ${role}`;
    div.textContent = text;
    const box = $("aiMessages");
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
    return div;
  }
  async function sendAiPrompt(prompt, papersOverride = null) {
    const q = String(prompt || "").trim();
    if (!q) return;
    appendAiMsg("user", q);
    const pending = appendAiMsg("bot", "Thinking…");
    const res = await callInlineLLM(q, papersOverride || state.visibleItems);
    pending.textContent = res.text;
  }

  /* ---------------- Right Discovery Rail: Pointing & Interesting Research ---------------- */
  function buildRailItem(paper) {
    const cid = paper.canonical_id || paper.doi || normTitleKey(paper.title);
    const url = paper.url || (paper.doi ? `https://doi.org/${paper.doi}` : `https://scholar.google.com/scholar?q=${encodeURIComponent(paper.title)}`);
    const box = document.createElement("div");
    box.className = "rail-item";

    const imgA = document.createElement("a");
    imgA.className = "rail-thumb-link";
    imgA.href = url;
    imgA.target = "_blank";
    imgA.rel = "noopener";
    const img = document.createElement("img");
    attachPaperImage(img, paper);
    imgA.appendChild(img);
    imgA.addEventListener("click", () => onPaperOpen(paper, cid));
    box.appendChild(imgA);

    const a = document.createElement("a");
    a.className = "rail-item-title";
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = paper.title || "Untitled";
    a.addEventListener("click", () => onPaperOpen(paper, cid));
    box.appendChild(a);

    const meta = document.createElement("div");
    meta.className = "rail-item-meta";
    const bits = [(paper.journal || "Manuscript").slice(0, 28), (paper.pub_date || "").slice(0, 4)];
    if (paper.cited_by_count > 0) bits.push(`Cited ${paper.cited_by_count}`);
    const span = document.createElement("span");
    span.textContent = bits.filter(Boolean).join(" · ");
    meta.appendChild(span);

    const isStarred = Boolean(state.saved[cid]);
    const sb = document.createElement("button");
    sb.type = "button";
    sb.className = `mini-btn${isStarred ? " starred" : ""}`;
    sb.textContent = isStarred ? "★" : "☆";
    sb.title = isStarred ? "Saved" : "Save paper";
    sb.addEventListener("click", () => toggleSave(paper, cid));
    meta.appendChild(sb);

    box.appendChild(meta);
    return box;
  }

  async function loadPointingResearch(anchorPaper) {
    if (!anchorPaper) return;
    state.pointingAnchor = anchorPaper;
    $("pointingSub").textContent = `Citing / linked to: ${(anchorPaper.title || "").slice(0, 52)}…`;
    $("pointingList").innerHTML = `<span class="sub">Finding citing &amp; connected papers…</span>`;

    const anchorTitleKey = normTitleKey(anchorPaper.title || "");
    const results = [];

    // 1. Try OpenAlex citing works when enabled and DOI is known
    if (state.prefs.useOpenAlex && anchorPaper.doi) {
      const keyQ = state.prefs.openAlexKey ? `&api_key=${encodeURIComponent(state.prefs.openAlexKey)}` : "";
      const workJ = await safeFetchJson(`https://api.openalex.org/works/https://doi.org/${encodeURIComponent(anchorPaper.doi)}?select=id,cited_by_api_url${keyQ}`);
      if (workJ?.cited_by_api_url) {
        const citeJ = await safeFetchJson(`${workJ.cited_by_api_url}&sort=cited_by_count:desc&per-page=10${keyQ}`);
        for (const w of citeJ?.results || []) {
          const p = parseOpenAlex(w);
          if (isAcceptableManuscript(p) && normTitleKey(p.title) !== anchorTitleKey) results.push(p);
        }
      }
    }

    // 2. Fallback / supplement via Crossref title-keyword similarity (published manuscripts only)
    if (results.length < 5) {
      const keyTerms = tokenize(anchorPaper.title || "").slice(0, 6).join(" ");
      if (keyTerms) {
        const crTypes = "type:journal-article,type:book-chapter,type:monograph";
        const crJ = await safeFetchJson(`https://api.crossref.org/works?query.bibliographic=${encodeURIComponent(keyTerms)}&filter=${crTypes}&sort=relevance&order=desc&rows=12`);
        for (const it of crJ?.message?.items || []) {
          const p = parseCrossref(it);
          if (isAcceptableManuscript(p) && normTitleKey(p.title) !== anchorTitleKey) results.push(p);
        }
      }
    }

    state.pointingPapers = deduplicatePapers(results).slice(0, 5);
    renderPointingRail();
  }

  function renderPointingRail() {
    const box = $("pointingList");
    box.innerHTML = "";
    if (!state.pointingPapers.length) {
      box.innerHTML = `<span class="sub">Run a Research Search or click <b>🔗</b> on any paper to see citing &amp; closely linked research.</span>`;
      return;
    }
    state.pointingPapers.forEach((p) => box.appendChild(buildRailItem(p)));
  }

  function renderDiscoveryRail() {
    renderPointingRail();

    // Panel 2: "You Might Find Interesting" (personalized from Daily Feed excluding visible items)
    const visibleKeys = new Set((state.visibleItems || []).map((p) => normTitleKey(p.title)));
    const prof = buildUserProfile();
    const queryFeats = state.searchQuery ? extractFeatures(state.searchQuery) : new Map();
    const candidates = (state.feed.latest || []).filter((p) => !visibleKeys.has(normTitleKey(p.title)));
    const ranked = candidates
      .map((p) => {
        const f = extractFeatures(`${p.title} ${p.abstract} ${p.journal}`);
        const uSim = cosineSim(prof, f);
        const qSim = cosineSim(queryFeats, f);
        const sc = uSim * 70 + qSim * 55 + (p.score || 0) * 0.25 + (state.read[p.canonical_id] ? -12 : 4);
        return { p, sc };
      })
      .sort((a, b) => b.sc - a.sc)
      .slice(0, 5)
      .map((x) => x.p);

    const intBox = $("interestingList");
    intBox.innerHTML = "";
    $("interestingSub").textContent = state.activity.length
      ? `Personalized for ${state.user} from your reading`
      : "Top picks from your tracked journals";
    if (!ranked.length) {
      intBox.innerHTML = `<span class="sub">Browse or search papers to train personalized recommendations.</span>`;
    } else {
      ranked.forEach((p) => intBox.appendChild(buildRailItem(p)));
    }

    // Panel 3: "Explore Related Concepts"
    const relBox = $("relatedChips");
    relBox.innerHTML = "";
    const srcPapers = state.visibleItems.length ? state.visibleItems : (state.feed.latest || []).slice(0, 20);
    const rel = suggestRelatedKeywords(state.searchQuery || "", srcPapers, 6);
    const hot = inferHotReading(new Set(rel.map((x) => x.toLowerCase())), 3);
    const allPivots = [...rel, ...hot].slice(0, 8);
    for (const r of allPivots) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip-btn";
      b.textContent = r;
      b.addEventListener("click", () => triggerSearch(r, 1));
      relBox.appendChild(b);
    }
  }

  /* ---------------- Account Profiles & Private GitHub Gist Cloud Sync ---------------- */
  function openAccountModal() {
    $("activeAccountSummary").textContent = `Signed in as: ${state.user} · ${Object.keys(state.saved).length} saved papers · ${state.activity.length} reading events`;
    $("profileNameInput").value = state.user === "Guest" ? "" : state.user;
    $("gistTokenInput").value = state.prefs.gistToken || "";
    $("gistSyncStatus").textContent = state.prefs.gistId ? `Linked private Gist: ${state.prefs.gistId}` : "";
    const list = $("profileList");
    list.innerHTML = "";
    for (const u of getKnownUsers()) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `chip-btn${slugUser(u) === slugUser(state.user) ? " active" : ""}`;
      b.textContent = u;
      b.addEventListener("click", () => {
        loadUserProfileData(u);
        renderAll();
        openAccountModal();
      });
      list.appendChild(b);
    }
    $("accountModal").classList.remove("hidden");
  }

  function buildProfileSnapshot() {
    const safePrefs = { ...state.prefs };
    delete safePrefs.gistToken;
    delete safePrefs.aiKey;
    return {
      version: 1,
      user: state.user,
      exported_at: new Date().toISOString(),
      prefs: safePrefs,
      saved: state.saved,
      read: state.read,
      activity: state.activity.slice(0, 200),
    };
  }

  function applyProfileSnapshot(snap) {
    if (!snap || typeof snap !== "object") return;
    if (snap.prefs) state.prefs = Object.assign(DEFAULT_PREFS(), state.prefs, snap.prefs);
    if (snap.saved) state.saved = snap.saved;
    if (snap.read) state.read = snap.read;
    if (Array.isArray(snap.activity)) state.activity = snap.activity;
    persistField("prefs", state.prefs);
    persistField("saved", state.saved);
    persistField("read", state.read);
    persistField("activity", state.activity);
    renderAll();
  }

  async function syncToPrivateGist(direction) {
    const token = $("gistTokenInput").value.trim();
    if (!token) { $("gistSyncStatus").textContent = "Paste a GitHub token (with gist scope) first."; return; }
    state.prefs.gistToken = token;
    persistField("prefs", state.prefs);
    const headers = { Authorization: `token ${token}`, Accept: "application/vnd.github+json", "Content-Type": "application/json" };
    const filename = `researchpulse_profile_${slugUser(state.user)}.json`;
    $("gistSyncStatus").textContent = direction === "push" ? "Pushing to private Gist…" : "Pulling from private Gist…";
    try {
      let gistId = state.prefs.gistId || "";
      if (!gistId) {
        const listR = await fetch("https://api.github.com/gists?per_page=50", { headers });
        if (!listR.ok) { $("gistSyncStatus").textContent = `GitHub HTTP ${listR.status} — check token gist scope.`; return; }
        const gists = await listR.json();
        const found = gists.find((g) => g.files && g.files[filename]);
        if (found) gistId = found.id;
      }
      if (direction === "pull") {
        if (!gistId) { $("gistSyncStatus").textContent = `No cloud profile found yet for ${state.user}. Click Push first.`; return; }
        const r = await fetch(`https://api.github.com/gists/${gistId}`, { headers });
        if (!r.ok) { $("gistSyncStatus").textContent = `Pull failed: HTTP ${r.status}`; return; }
        const g = await r.json();
        const content = g.files?.[filename]?.content;
        if (!content) { $("gistSyncStatus").textContent = "Profile file missing in Gist."; return; }
        applyProfileSnapshot(JSON.parse(content));
        state.prefs.gistId = gistId;
        persistField("prefs", state.prefs);
        $("gistSyncStatus").textContent = `✓ Pulled ${Object.keys(state.saved).length} saved papers & profile.`;
      } else {
        const body = { description: `ResearchPulse Sync (${state.user})`, public: false, files: { [filename]: { content: JSON.stringify(buildProfileSnapshot(), null, 2) } } };
        const url = gistId ? `https://api.github.com/gists/${gistId}` : "https://api.github.com/gists";
        const r = await fetch(url, { method: gistId ? "PATCH" : "POST", headers, body: JSON.stringify(body) });
        if (!r.ok) { $("gistSyncStatus").textContent = `Push failed: HTTP ${r.status}`; return; }
        const g = await r.json();
        state.prefs.gistId = g.id;
        persistField("prefs", state.prefs);
        $("gistSyncStatus").textContent = `✓ Synced privately to GitHub Gist (${g.id.slice(0, 8)}…).`;
      }
    } catch (err) {
      $("gistSyncStatus").textContent = `Sync error: ${err.message || err}`;
    }
  }

  /* ---------------- BibTeX Export & Setup Modal ---------------- */
  function exportBibTeX() {
    const items = Object.values(state.saved);
    if (!items.length) { alert("No saved papers yet to export."); return; }
    const bib = items.map((p) => {
      const surname = ((p.authors?.[0] || "Paper").split(/\s+/).pop() || "Paper").replace(/[^A-Za-z0-9]/g, "");
      const yr = (p.pub_date || "2026").slice(0, 4);
      const word = (p.title || "work").match(/[A-Za-z]{4,}/)?.[0] || "work";
      return `@article{${surname}${yr}${word},\n  title = {${p.title}},\n  author = {${(p.authors || ["Unknown"]).join(" and ")}},\n  journal = {${p.journal || "Preprint"}},\n  year = {${yr}}${p.doi ? `,\n  doi = {${p.doi}}` : ""}\n}`;
    }).join("\n\n");
    const blob = new Blob([bib], { type: "application/x-bibtex" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "researchpulse_saved.bib";
    a.click();
  }

  function syncAiModalFields(initial = false) {
    const prov = $("aiProviderSelect").value;
    const meta = AI_PROVIDERS[prov] || AI_PROVIDERS.local;
    $("aiProviderHelp").textContent = meta.help;
    const link = $("aiGetKeyLink");
    link.classList.toggle("hidden", !meta.keyUrl);
    link.href = meta.keyUrl || "#";
    link.textContent = prov === "ollama" ? "Install Ollama ↗" : "Get Key ↗";
    $("aiKeyGroup").classList.toggle("hidden", prov === "local" || prov === "ollama");
    $("aiModelGroup").classList.toggle("hidden", prov === "local");
    $("aiBaseGroup").classList.toggle("hidden", prov !== "ollama");
    const dl = $("aiModelPresets");
    dl.innerHTML = "";
    for (const m of meta.models) { const o = document.createElement("option"); o.value = m; dl.appendChild(o); }
    if (!initial) $("aiModelInput").value = meta.defaultModel;
  }

  function openSetup(tab = "ai") {
    $("setupModal").classList.remove("hidden");
    $("aiProviderSelect").value = state.prefs.aiProvider || "local";
    $("aiKeyInput").value = state.prefs.aiKey || "";
    $("aiModelInput").value = state.prefs.aiModel || AI_PROVIDERS[state.prefs.aiProvider || "local"].defaultModel;
    $("aiBaseInput").value = state.prefs.aiBaseUrl || "http://localhost:11434";
    $("useOpenAlexCb").checked = Boolean(state.prefs.useOpenAlex);
    $("oaKeyInput").value = state.prefs.openAlexKey || "";
    $("quickKwInput").value = (state.prefs.quickKeywords || []).join(", ");
    $("aiTestStatus").textContent = "";
    syncAiModalFields(true);
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${tab}`));
  }

  /* ---------------- Bootstrap ---------------- */
  async function init() {
    loadUserProfileData(getActiveUser());
    const savedTheme = localStorage.getItem(STORAGE_KEYS.theme) || "paper";
    document.documentElement.setAttribute("data-theme", savedTheme);
    $("themeBtn").textContent = savedTheme === "slate" ? "☀" : "☾";

    $("searchForm").addEventListener("submit", (e) => { e.preventDefault(); triggerSearch($("searchInput").value, 1); });
    $("searchSortSelect").addEventListener("change", () => { state.searchSort = $("searchSortSelect").value; if (state.mode === "search") triggerSearch(state.searchQuery, 1); });
    $("backFeedBtn").addEventListener("click", () => { state.mode = "feed"; renderAll(); });
    $("pinKwBtn").addEventListener("click", () => {
      const q = state.searchData?.effectiveQuery || state.searchQuery;
      if (!q) return;
      const list = [...(state.prefs.quickKeywords || [])];
      const exists = list.some((k) => k.toLowerCase() === q.toLowerCase());
      state.prefs.quickKeywords = exists ? list.filter((k) => k.toLowerCase() !== q.toLowerCase()) : [...list, q];
      persistField("prefs", state.prefs);
      renderAll();
    });
    $("askAiSearchBtn").addEventListener("click", () => { openAiDrawer(); sendAiPrompt("Summarize the displayed papers and highlight key methods and findings."); });
    $("savedBtn").addEventListener("click", () => {
      state.mode = state.mode === "saved" ? "feed" : "saved";
      $("savedBtn").classList.toggle("active", state.mode === "saved");
      state.feedPage = 1;
      renderAll();
    });
    $("accountBtn").addEventListener("click", openAccountModal);
    $("closeAccountBtn").addEventListener("click", () => $("accountModal").classList.add("hidden"));
    $("signInProfileBtn").addEventListener("click", () => {
      const name = $("profileNameInput").value.trim();
      if (!name) return;
      loadUserProfileData(name);
      renderAll();
      openAccountModal();
    });
    $("gistPushBtn").addEventListener("click", () => syncToPrivateGist("push"));
    $("gistPullBtn").addEventListener("click", () => syncToPrivateGist("pull"));
    $("exportProfileJsonBtn").addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(buildProfileSnapshot(), null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `researchpulse_${slugUser(state.user)}.json`;
      a.click();
    });
    $("importProfileJsonBtn").addEventListener("click", () => $("importProfileFile").click());
    $("importProfileFile").addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        const snap = JSON.parse(await f.text());
        applyProfileSnapshot(snap);
        $("gistSyncStatus").textContent = "✓ Imported profile JSON.";
        openAccountModal();
      } catch {
        $("gistSyncStatus").textContent = "Invalid profile JSON file.";
      }
      e.target.value = "";
    });
    $("themeBtn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "slate" ? "paper" : "slate";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem(STORAGE_KEYS.theme, next);
      $("themeBtn").textContent = next === "slate" ? "☀" : "☾";
      renderAll();
    });
    $("feedSortSelect").addEventListener("change", () => { state.feedSort = $("feedSortSelect").value; state.feedPage = 1; renderAll(); });
    $("journalFilterSelect").addEventListener("change", () => { state.feedJournal = $("journalFilterSelect").value; state.feedPage = 1; renderAll(); });
    $("localFilterInput").addEventListener("input", () => { state.feedFilter = $("localFilterInput").value.trim(); state.feedPage = 1; renderAll(); });
    $("exportBibBtn").addEventListener("click", exportBibTeX);
    $("exportBibModalBtn").addEventListener("click", exportBibTeX);

    // Inline AI drawer events
    $("aiDrawerBtn").addEventListener("click", openAiDrawer);
    $("closeAiDrawer").addEventListener("click", () => $("aiDrawer").classList.add("hidden"));
    $("aiConfigShortcut").addEventListener("click", () => openSetup("ai"));
    document.querySelectorAll("[data-ai-prompt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const map = {
          summarize: "Summarize the visible papers and their core findings.",
          methods: "What are the key methods, regions, and highest-cited anchor papers here?",
          next: "Suggest the best next search queries based on these papers and my reading history.",
        };
        sendAiPrompt(map[btn.dataset.aiPrompt] || btn.textContent);
      });
    });
    $("aiChatForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const inp = $("aiChatInput");
      const val = inp.value.trim();
      if (!val) return;
      inp.value = "";
      sendAiPrompt(val);
    });

    // Setup modal events
    $("setupBtn").addEventListener("click", () => openSetup("ai"));
    $("closeSetupBtn").addEventListener("click", () => $("setupModal").classList.add("hidden"));
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${btn.dataset.tab}`));
      });
    });
    $("aiProviderSelect").addEventListener("change", () => syncAiModalFields(false));
    $("testAiBtn").addEventListener("click", async () => {
      state.prefs.aiProvider = $("aiProviderSelect").value;
      state.prefs.aiKey = $("aiKeyInput").value.trim();
      state.prefs.aiModel = $("aiModelInput").value.trim();
      state.prefs.aiBaseUrl = $("aiBaseInput").value.trim() || "http://localhost:11434";
      $("aiTestStatus").textContent = "Testing connection…";
      const res = await callInlineLLM("Reply with exactly: OK", []);
      $("aiTestStatus").textContent = res.ok ? `Connected: ${res.text.slice(0, 90)}` : res.text;
      $("aiModelInput").value = state.prefs.aiModel;
    });
    $("saveAiBtn").addEventListener("click", () => {
      state.prefs.aiProvider = $("aiProviderSelect").value;
      state.prefs.aiKey = $("aiKeyInput").value.trim();
      state.prefs.aiModel = $("aiModelInput").value.trim();
      state.prefs.aiBaseUrl = $("aiBaseInput").value.trim() || "http://localhost:11434";
      persistField("prefs", state.prefs);
      $("aiTestStatus").textContent = "AI settings saved locally in browser.";
      renderAll();
    });
    $("saveSearchPrefsBtn").addEventListener("click", () => {
      state.prefs.useOpenAlex = $("useOpenAlexCb").checked;
      state.prefs.openAlexKey = $("oaKeyInput").value.trim();
      state.prefs.quickKeywords = $("quickKwInput").value.split(",").map((s) => s.trim()).filter(Boolean);
      persistField("prefs", state.prefs);
      renderAll();
      $("setupModal").classList.add("hidden");
    });
    $("clearHistoryBtn").addEventListener("click", () => {
      state.activity = [];
      persistField("activity", []);
      renderAll();
      alert("Local reading history cleared.");
    });

    // Load static docs/feed.json
    try {
      const resp = await fetch("feed.json", { cache: "no-cache" });
      if (resp.ok) {
        state.feed = await resp.json();
        const jSel = $("journalFilterSelect");
        jSel.innerHTML = `<option value="">All Top Journals (${(state.feed.journals || []).length})</option>`;
        for (const j of state.feed.journals || []) {
          const o = document.createElement("option");
          o.value = j.name;
          o.textContent = j.short_name || j.name;
          jSel.appendChild(o);
        }
        const dt = state.feed.generated_at ? new Date(state.feed.generated_at).toLocaleString() : "recently";
        $("syncStatus").textContent = `Feed updated ${dt} · ${(state.feed.latest || []).length} articles`;
      } else {
        $("syncStatus").textContent = "Live Research Search Ready";
      }
    } catch {
      $("syncStatus").textContent = "Live Research Search Ready";
    }
    renderAll();
    if (state.feed.featured?.length) loadPointingResearch(state.feed.featured[0]);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
