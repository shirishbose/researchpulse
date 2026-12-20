/* GeoPulse Desktop Widget Frontend */

const state = {
  tab: "for_you",
  planId: "",
  researcherId: "",
  journalId: "",
  q: "",
  sort: "score",
  unreadOnly: false,
  config: null,
  status: null,
  papers: [],
  expandedMode: window.innerWidth >= 700,
  syncPoller: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function highlightTerms(text, terms) {
  let safe = escapeHtml(text || "");
  if (!terms || !terms.length) return safe;
  const sorted = [...new Set(terms)]
    .filter((t) => t && t.length >= 2)
    .sort((a, b) => b.length - a.length)
    .slice(0, 12);
  for (const term of sorted) {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp(`(?<![a-zA-Z0-9])(${escaped})(?![a-zA-Z0-9])`, "gi");
    safe = safe.replace(re, "<mark>$1</mark>");
  }
  return safe;
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 2500);
}

function formatRelativeTime(isoStr) {
  if (!isoStr) return "Never synced";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return isoStr;
  const diffMin = Math.floor((Date.now() - dt.getTime()) / 60000);
  if (diffMin < 1) return "Synced just now";
  if (diffMin < 60) return `Synced ${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `Synced ${diffHr}h ago`;
  return `Synced ${Math.floor(diffHr / 24)}d ago`;
}

function isRecentPaper(pubDate) {
  if (!pubDate) return false;
  const dt = new Date(pubDate);
  if (Number.isNaN(dt.getTime())) return false;
  return (Date.now() - dt.getTime()) / 86400000 <= 30;
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

function applyLayoutMode() {
  document.body.classList.toggle("mode-expanded", state.expandedMode);
  document.body.classList.toggle("mode-compact", !state.expandedMode);
  $("btn-expand").textContent = state.expandedMode ? "⤡" : "⤢";
}

function initTheme() {
  const saved = localStorage.getItem("geopulse-theme") || "dark";
  document.documentElement.setAttribute("data-theme", saved);
  $("btn-theme").textContent = saved === "dark" ? "☀" : "☾";
}

function updateCounts(counts) {
  if (!counts) return;
  for (const key of ["for_you", "plans", "researchers", "journals", "all", "starred"]) {
    const el = $(`cnt-${key}`);
    if (el) el.textContent = counts[key] ?? 0;
  }
}

function updateSyncBanner(status) {
  state.status = status;
  const dot = $("sync-dot");
  const txt = $("last-sync-text");
  if (status.is_syncing) {
    dot.classList.add("syncing");
    txt.textContent = "Syncing feeds…";
  } else {
    dot.classList.remove("syncing");
    txt.textContent = formatRelativeTime(status.last_sync?.synced_at);
  }
  updateCounts(status.counts);
}

async function refreshAll() {
  const [status, config] = await Promise.all([api("/api/status"), api("/api/config")]);
  state.config = config;
  updateSyncBanner(status);
  renderContextBar();
  await loadPapers();
}

async function loadPapers() {
  const params = new URLSearchParams({
    tab: state.tab,
    sort: state.sort,
    limit: "100",
  });
  if (state.tab === "plans" && state.planId) params.set("plan_id", state.planId);
  if (state.tab === "researchers" && state.researcherId) params.set("researcher_id", state.researcherId);
  if (state.tab === "journals" && state.journalId) params.set("journal_id", state.journalId);
  if (state.q.trim()) params.set("q", state.q.trim());
  if (state.unreadOnly) params.set("unread_only", "true");

  const data = await api(`/api/papers?${params.toString()}`);
  state.papers = data.items || [];
  updateCounts(data.counts);
  renderPaperList();
}

function renderContextBar() {
  const bar = $("context-bar");
  const cfg = state.config;
  if (!cfg) {
    bar.classList.add("hidden");
    return;
  }

  if (state.tab === "plans") {
    bar.classList.remove("hidden");
    const plans = cfg.plans || [];
    const activePlan = plans.find((p) => p.id === state.planId) || null;
    const chips = [
      `<button class="chip ${!state.planId ? "active" : ""}" data-plan-id="">All Plans</button>`,
      ...plans.map(
        (p) =>
          `<button class="chip ${state.planId === p.id ? "active" : ""} ${p.enabled ? "" : "disabled-item"}" data-plan-id="${escapeHtml(p.id)}">${escapeHtml(p.title)}</button>`
      ),
      `<button class="chip" id="ctx-add-plan">+ Plan</button>`,
    ].join("");

    let inspector = "";
    if (activePlan) {
      const comp = activePlan.compiled || {};
      inspector = `
        <div class="plan-inspector">
          <div>
            <div><strong>Expanded Query:</strong> <span class="query-code">${escapeHtml(comp.openalex_boolean || "")}</span></div>
          </div>
          <div class="chip-row">
            <a class="act-btn" href="${escapeHtml(comp.google_scholar_url || "#")}" target="_blank" rel="noopener">Scholar ↗</a>
            <button class="act-btn" id="ctx-toggle-plan">${activePlan.enabled ? "Pause" : "Enable"}</button>
            <button class="act-btn" id="ctx-edit-plan">Edit</button>
            <button class="act-btn" id="ctx-del-plan">Delete</button>
          </div>
        </div>`;
    }
    bar.innerHTML = `<div class="chip-row">${chips}</div>${inspector}`;

    bar.querySelectorAll("[data-plan-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.planId = btn.dataset.planId;
        renderContextBar();
        loadPapers();
      });
    });
    $("ctx-add-plan")?.addEventListener("click", () => openPlanModal());
    $("ctx-edit-plan")?.addEventListener("click", () => openPlanModal(activePlan));
    $("ctx-toggle-plan")?.addEventListener("click", async () => {
      await api(`/api/plans/${encodeURIComponent(activePlan.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !activePlan.enabled }),
      });
      await refreshAll();
    });
    $("ctx-del-plan")?.addEventListener("click", async () => {
      await api(`/api/plans/${encodeURIComponent(activePlan.id)}`, { method: "DELETE" });
      state.planId = "";
      await refreshAll();
      showToast("Plan removed");
    });
    return;
  }

  if (state.tab === "researchers") {
    bar.classList.remove("hidden");
    const list = cfg.researchers || [];
    const activeRes = list.find((r) => r.id === state.researcherId) || null;
    const chips = [
      `<button class="chip ${!state.researcherId ? "active" : ""}" data-res-id="">All People</button>`,
      ...list.map(
        (r) =>
          `<button class="chip ${state.researcherId === r.id ? "active" : ""} ${r.enabled ? "" : "disabled-item"}" data-res-id="${escapeHtml(r.id)}">${escapeHtml(r.name)}</button>`
      ),
      `<button class="chip" id="ctx-add-res">+ Follow</button>`,
    ].join("");

    let inspector = "";
    if (activeRes) {
      inspector = `
        <div class="plan-inspector">
          <span><strong>${escapeHtml(activeRes.name)}</strong>${activeRes.affiliation_hint ? " · " + escapeHtml(activeRes.affiliation_hint) : ""}</span>
          <div class="chip-row">
            <button class="act-btn" id="ctx-toggle-res">${activeRes.enabled ? "Pause" : "Enable"}</button>
            <button class="act-btn" id="ctx-del-res">Unfollow</button>
          </div>
        </div>`;
    }
    bar.innerHTML = `<div class="chip-row">${chips}</div>${inspector}`;
    bar.querySelectorAll("[data-res-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.researcherId = btn.dataset.resId;
        renderContextBar();
        loadPapers();
      });
    });
    $("ctx-add-res")?.addEventListener("click", () => openModal("modal-researcher"));
    $("ctx-toggle-res")?.addEventListener("click", async () => {
      await api(`/api/researchers/${encodeURIComponent(activeRes.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !activeRes.enabled }),
      });
      await refreshAll();
    });
    $("ctx-del-res")?.addEventListener("click", async () => {
      await api(`/api/researchers/${encodeURIComponent(activeRes.id)}`, { method: "DELETE" });
      state.researcherId = "";
      await refreshAll();
      showToast("Researcher removed");
    });
    return;
  }

  if (state.tab === "journals") {
    bar.classList.remove("hidden");
    const list = cfg.journals || [];
    const activeJ = list.find((j) => j.id === state.journalId) || null;
    const chips = [
      `<button class="chip ${!state.journalId ? "active" : ""}" data-j-id="">All Top Journals</button>`,
      ...list.map(
        (j) =>
          `<button class="chip ${state.journalId === j.id ? "active" : ""} ${j.enabled ? "" : "disabled-item"}" data-j-id="${escapeHtml(j.id)}">${escapeHtml(j.short_name || j.name)}</button>`
      ),
      `<button class="chip" id="ctx-add-j">+ Journal</button>`,
    ].join("");

    let inspector = "";
    if (activeJ) {
      inspector = `
        <div class="plan-inspector">
          <span><strong>${escapeHtml(activeJ.name)}</strong>${activeJ.issn ? " · ISSN " + escapeHtml(activeJ.issn) : ""}</span>
          <div class="chip-row">
            <button class="act-btn" id="ctx-toggle-j">${activeJ.enabled ? "Pause" : "Enable"}</button>
            <button class="act-btn" id="ctx-del-j">Remove</button>
          </div>
        </div>`;
    }
    bar.innerHTML = `<div class="chip-row">${chips}</div>${inspector}`;
    bar.querySelectorAll("[data-j-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.journalId = btn.dataset.jId;
        renderContextBar();
        loadPapers();
      });
    });
    $("ctx-add-j")?.addEventListener("click", () => openModal("modal-journal"));
    $("ctx-toggle-j")?.addEventListener("click", async () => {
      await api(`/api/journals/${encodeURIComponent(activeJ.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !activeJ.enabled }),
      });
      await refreshAll();
    });
    $("ctx-del-j")?.addEventListener("click", async () => {
      await api(`/api/journals/${encodeURIComponent(activeJ.id)}`, { method: "DELETE" });
      state.journalId = "";
      await refreshAll();
      showToast("Journal removed");
    });
    return;
  }

  if (state.tab === "starred") {
    bar.classList.remove("hidden");
    bar.innerHTML = `
      <div class="plan-inspector">
        <span>Starred &amp; manually added papers seed your <strong>For You ★</strong> suggestions.</span>
        <div class="chip-row">
          <button class="act-btn" id="ctx-add-paper">+ Add DOI / Paper</button>
          <a class="act-btn" href="/api/bibtex?starred=1&download=1">Export .bib ↓</a>
        </div>
      </div>`;
    $("ctx-add-paper")?.addEventListener("click", () => openModal("modal-paper"));
    return;
  }

  bar.classList.add("hidden");
}

function renderPaperList() {
  const listEl = $("paper-list");
  const emptyEl = $("empty-state");
  if (!state.papers.length) {
    listEl.innerHTML = "";
    emptyEl.classList.remove("hidden");
    $("empty-message").textContent = state.status?.is_syncing
      ? "Fetching latest papers from journals and OpenAlex…"
      : "No matching papers in this view yet.";
    return;
  }
  emptyEl.classList.add("hidden");

  const followedNames = new Set(
    (state.config?.researchers || [])
      .filter((r) => r.enabled)
      .map((r) => r.name.toLowerCase())
  );

  listEl.innerHTML = state.papers
    .map((p) => {
      const score = Math.round(p.score || 0);
      const scoreCls = score >= 80 ? "score-high" : score >= 60 ? "score-mid" : "score-low";
      const reasonsHtml = (p.match_reasons || [])
        .map(
          (r) =>
            `<span class="reason-pill reason-${escapeHtml(r.type)}">${escapeHtml(r.label)}</span>`
        )
        .join("");

      const authorsHtml = (p.authors || [])
        .slice(0, 6)
        .map((a) => {
          const safeA = escapeHtml(a);
          return followedNames.has(a.toLowerCase()) ? `<strong>${safeA}</strong>` : safeA;
        })
        .join(", ");
      const moreAuthors = (p.authors || []).length > 6 ? " et al." : "";
      const scholarUrl = `https://scholar.google.com/scholar?q=${encodeURIComponent(p.title)}`;
      const paperUrl = p.url || (p.doi ? `https://doi.org/${p.doi}` : scholarUrl);
      const titleHtml = highlightTerms(p.title, p.matched_terms);
      const absHtml = highlightTerms(p.abstract || "No abstract returned by source.", p.matched_terms);

      return `
      <article class="paper-card ${p.is_read ? "is-read" : ""}" data-id="${escapeHtml(p.canonical_id)}">
        <div class="card-top">
          <span class="score-pill ${scoreCls}">${score}</span>
          ${isRecentPaper(p.pub_date) ? '<span class="pill-new">NEW</span>' : ""}
          ${reasonsHtml}
        </div>
        <a class="paper-title" href="${escapeHtml(paperUrl)}" target="_blank" rel="noopener">${titleHtml}</a>
        <div class="paper-meta">
          ${authorsHtml ? `${authorsHtml}${moreAuthors} · ` : ""}
          <strong>${escapeHtml(p.journal || "Preprint")}</strong>
          ${p.pub_date ? ` · ${escapeHtml(p.pub_date)}` : ""}
        </div>
        ${p.llm_note ? `<div class="llm-note">${escapeHtml(p.llm_note)}</div>` : ""}
        ${p.user_note ? `<div class="user-note-box">Note: ${escapeHtml(p.user_note)}</div>` : ""}
        <button class="abstract-toggle" type="button">▾ Abstract</button>
        <div class="abstract-body hidden">${absHtml}</div>
        <div class="card-actions">
          <button class="act-btn btn-star ${p.is_starred ? "starred" : ""}" type="button">${p.is_starred ? "★ Saved" : "☆ Save"}</button>
          <button class="act-btn btn-bib" type="button">BibTeX 📋</button>
          <a class="act-btn" href="${escapeHtml(scholarUrl)}" target="_blank" rel="noopener">Scholar ↗</a>
          <button class="act-btn btn-note" type="button">Note ✎</button>
          <button class="act-btn btn-dismiss" type="button">✕ Hide</button>
        </div>
      </article>`;
    })
    .join("");

  listEl.querySelectorAll(".paper-card").forEach((card) => {
    const cid = card.dataset.id;
    const paper = state.papers.find((item) => item.canonical_id === cid);
    if (!paper) return;

    card.querySelector(".paper-title")?.addEventListener("click", () => {
      if (!paper.is_read) {
        paper.is_read = true;
        card.classList.add("is-read");
        api(`/api/papers/${encodeURIComponent(cid)}`, {
          method: "PATCH",
          body: JSON.stringify({ is_read: true }),
        }).catch(() => {});
      }
    });

    card.querySelector(".abstract-toggle")?.addEventListener("click", (e) => {
      const body = card.querySelector(".abstract-body");
      const open = !body.classList.contains("hidden");
      body.classList.toggle("hidden", open);
      e.currentTarget.textContent = open ? "▾ Abstract" : "▴ Hide Abstract";
    });

    card.querySelector(".btn-star")?.addEventListener("click", async () => {
      const next = !paper.is_starred;
      const res = await api(`/api/papers/${encodeURIComponent(cid)}`, {
        method: "PATCH",
        body: JSON.stringify({ is_starred: next }),
      });
      paper.is_starred = res.paper.is_starred;
      updateCounts(res.counts);
      renderPaperList();
      showToast(next ? "Saved — will personalize For You" : "Removed from Saved");
    });

    card.querySelector(".btn-dismiss")?.addEventListener("click", async () => {
      const res = await api(`/api/papers/${encodeURIComponent(cid)}`, {
        method: "PATCH",
        body: JSON.stringify({ is_dismissed: true }),
      });
      state.papers = state.papers.filter((item) => item.canonical_id !== cid);
      updateCounts(res.counts);
      renderPaperList();
      showToast("Paper hidden");
    });

    card.querySelector(".btn-bib")?.addEventListener("click", async () => {
      const bib = await api(`/api/bibtex?id=${encodeURIComponent(cid)}`);
      await navigator.clipboard.writeText(bib);
      showToast("BibTeX copied to clipboard");
    });

    card.querySelector(".btn-note")?.addEventListener("click", async () => {
      const note = window.prompt("Research note for this paper:", paper.user_note || "");
      if (note === null) return;
      const res = await api(`/api/papers/${encodeURIComponent(cid)}`, {
        method: "PATCH",
        body: JSON.stringify({ user_note: note }),
      });
      paper.user_note = res.paper.user_note;
      renderPaperList();
    });
  });
}

/* Modals */
function closeModals() {
  $("modal-backdrop").classList.add("hidden");
  document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));
}

function openModal(id) {
  closeModals();
  $("add-menu").classList.add("hidden");
  $("modal-backdrop").classList.remove("hidden");
  $(id).classList.remove("hidden");
}

function openPlanModal(existing = null) {
  $("plan-edit-id").value = existing ? existing.id : "";
  $("plan-modal-title").textContent = existing ? "Edit Research Plan" : "New Research Plan";
  $("plan-title").value = existing ? existing.title : "";
  $("plan-custom-query").value = existing ? existing.custom_query || "" : "";
  $("plan-boost-terms").value = existing ? (existing.boost_terms || []).join(", ") : "";
  openModal("modal-plan");
}

async function openSettingsModal() {
  const status = await api("/api/status");
  const s = status.settings || {};
  $("set-rss-min").value = s.rss_poll_minutes ?? 90;
  $("set-api-min").value = s.api_poll_minutes ?? 240;
  $("set-notify-score").value = s.notify_min_score ?? 65;
  $("set-orcid").value = s.orcid_id || "";
  $("set-notify-enabled").checked = Boolean(s.desktop_notifications);
  $("set-llm-enabled").checked = Boolean(s.use_llm_triage);
  $("set-llm-model").value = s.llm_model || "google/gemini-2.5-flash";

  const keyInfo = status.openrouter_key_present
    ? "OPENROUTER_API_KEY detected in environment."
    : "OPENROUTER_API_KEY not set (LLM triage stays inactive unless set).";
  $("settings-paths").innerHTML = `
    <div><strong>User YAML:</strong> ${escapeHtml(status.paths?.user_config || "")}</div>
    <div><strong>Synonyms YAML:</strong> ${escapeHtml(status.paths?.synonyms || "")}</div>
    <div><strong>SQLite DB:</strong> ${escapeHtml(status.paths?.database || "")}</div>
    <div><strong>LLM Key:</strong> ${escapeHtml(keyInfo)}</div>`;
  openModal("modal-settings");
}

async function runSync(scope = "all") {
  await api("/api/sync", { method: "POST", body: JSON.stringify({ scope }) });
  showToast("Sync started…");
  pollSyncCompletion();
}

function pollSyncCompletion() {
  clearInterval(state.syncPoller);
  state.syncPoller = setInterval(async () => {
    try {
      const status = await api("/api/status");
      updateSyncBanner(status);
      if (!status.is_syncing) {
        clearInterval(state.syncPoller);
        state.syncPoller = null;
        await refreshAll();
        showToast("Feeds up to date");
      }
    } catch {
      clearInterval(state.syncPoller);
    }
  }, 1500);
}

/* Event Bindings */
function bindEvents() {
  $("btn-expand").addEventListener("click", () => {
    state.expandedMode = !state.expandedMode;
    applyLayoutMode();
  });

  $("btn-theme").addEventListener("click", () => {
    const curr = document.documentElement.getAttribute("data-theme") || "dark";
    const next = curr === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("geopulse-theme", next);
    $("btn-theme").textContent = next === "dark" ? "☀" : "☾";
  });

  $("btn-sync").addEventListener("click", () => runSync("all"));
  $("btn-empty-sync").addEventListener("click", () => runSync("all"));

  $("btn-add-menu").addEventListener("click", (e) => {
    e.stopPropagation();
    $("add-menu").classList.toggle("hidden");
  });

  document.addEventListener("click", () => $("add-menu").classList.add("hidden"));

  $("add-menu").querySelectorAll("[data-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.modal === "modal-plan") openPlanModal();
      else openModal(btn.dataset.modal);
    });
  });

  $("btn-settings").addEventListener("click", openSettingsModal);
  $("modal-backdrop").addEventListener("click", closeModals);
  document.querySelectorAll(".close-modal").forEach((b) => b.addEventListener("click", closeModals));

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((t) => t.classList.remove("active"));
      btn.classList.add("active");
      state.tab = btn.dataset.tab;
      renderContextBar();
      loadPapers();
    });
  });

  let searchDebounce = null;
  $("search-input").addEventListener("input", (e) => {
    state.q = e.target.value;
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(loadPapers, 180);
  });

  $("sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    loadPapers();
  });

  $("unread-only").addEventListener("change", (e) => {
    state.unreadOnly = e.target.checked;
    loadPapers();
  });

  /* Form: Research Plan */
  $("form-plan").addEventListener("submit", async (e) => {
    e.preventDefault();
    const editId = $("plan-edit-id").value;
    const payload = {
      title: $("plan-title").value.trim(),
      custom_query: $("plan-custom-query").value.trim(),
      boost_terms: $("plan-boost-terms").value
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    };
    if (editId) {
      await api(`/api/plans/${encodeURIComponent(editId)}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    } else {
      const res = await api("/api/plans", { method: "POST", body: JSON.stringify(payload) });
      state.tab = "plans";
      state.planId = res.plan.id;
      document.querySelectorAll(".tab-btn").forEach((t) => t.classList.toggle("active", t.dataset.tab === "plans"));
    }
    closeModals();
    pollSyncCompletion();
    await refreshAll();
    showToast("Research plan saved — searching papers");
  });

  /* Form: Manual / DOI Paper */
  $("form-paper").addEventListener("submit", async (e) => {
    e.preventDefault();
    const authors = $("paper-manual-authors").value
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      doi_or_url: $("paper-doi-url").value.trim(),
      title: $("paper-manual-title").value.trim(),
      authors,
      journal: $("paper-manual-journal").value.trim(),
      pub_date: $("paper-manual-date").value.trim(),
      url: $("paper-manual-url").value.trim(),
      user_note: $("paper-manual-note").value.trim(),
    };
    try {
      await api("/api/papers/manual", { method: "POST", body: JSON.stringify(payload) });
      $("form-paper").reset();
      closeModals();
      await refreshAll();
      showToast("Paper added to Saved & recommendation seeds");
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  });

  /* Lookup & Form: Researcher */
  $("btn-lookup-author").addEventListener("click", async () => {
    const q = $("lookup-author-q").value.trim();
    if (q.length < 2) return;
    const box = $("lookup-author-results");
    box.innerHTML = `<div class="lookup-meta">Searching OpenAlex…</div>`;
    const data = await api(`/api/lookup/authors?q=${encodeURIComponent(q)}`);
    if (!data.items?.length) {
      box.innerHTML = `<div class="lookup-meta">No authors found. Try manual form below.</div>`;
      return;
    }
    box.innerHTML = data.items
      .map(
        (a, idx) => `
        <div class="lookup-item">
          <div>
            <div><strong>${escapeHtml(a.name)}</strong></div>
            <div class="lookup-meta">${escapeHtml(a.affiliation_hint || "Affiliation unknown")} · ${a.works_count} works</div>
          </div>
          <button type="button" class="btn-primary btn-pick-author" data-idx="${idx}">Follow</button>
        </div>`
      )
      .join("");
    box.querySelectorAll(".btn-pick-author").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const picked = data.items[Number(btn.dataset.idx)];
        await api("/api/researchers", {
          method: "POST",
          body: JSON.stringify({
            name: picked.name,
            openalex_ids: picked.openalex_ids,
            affiliation_hint: picked.affiliation_hint,
            orcid: picked.orcid,
            earth_science_only: true,
          }),
        });
        closeModals();
        pollSyncCompletion();
        await refreshAll();
        showToast(`Following ${picked.name}`);
      });
    });
  });

  $("form-researcher").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/researchers", {
      method: "POST",
      body: JSON.stringify({
        name: $("res-name").value.trim(),
        affiliation_hint: $("res-aff").value.trim(),
        orcid: $("res-orcid").value.trim(),
        earth_science_only: true,
      }),
    });
    $("form-researcher").reset();
    closeModals();
    pollSyncCompletion();
    await refreshAll();
    showToast("Researcher followed");
  });

  /* Lookup & Form: Journal */
  $("btn-lookup-journal").addEventListener("click", async () => {
    const q = $("lookup-journal-q").value.trim();
    if (q.length < 2) return;
    const box = $("lookup-journal-results");
    box.innerHTML = `<div class="lookup-meta">Searching OpenAlex sources…</div>`;
    const data = await api(`/api/lookup/journals?q=${encodeURIComponent(q)}`);
    if (!data.items?.length) {
      box.innerHTML = `<div class="lookup-meta">No journals found. Try manual form below.</div>`;
      return;
    }
    box.innerHTML = data.items
      .map(
        (j, idx) => `
        <div class="lookup-item">
          <div>
            <div><strong>${escapeHtml(j.name)}</strong></div>
            <div class="lookup-meta">${escapeHtml(j.publisher || "")} ${j.issn ? `· ISSN ${escapeHtml(j.issn)}` : ""}</div>
          </div>
          <button type="button" class="btn-primary btn-pick-journal" data-idx="${idx}">Watch</button>
        </div>`
      )
      .join("");
    box.querySelectorAll(".btn-pick-journal").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const picked = data.items[Number(btn.dataset.idx)];
        await api("/api/journals", {
          method: "POST",
          body: JSON.stringify({
            name: picked.name,
            short_name: picked.name.slice(0, 18),
            issn: picked.issn,
            openalex_source_id: picked.openalex_source_id,
          }),
        });
        closeModals();
        pollSyncCompletion();
        await refreshAll();
        showToast(`Watching ${picked.name}`);
      });
    });
  });

  $("form-journal").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/journals", {
      method: "POST",
      body: JSON.stringify({
        name: $("j-name").value.trim(),
        short_name: $("j-short").value.trim(),
        issn: $("j-issn").value.trim(),
        rss_url: $("j-rss").value.trim(),
      }),
    });
    $("form-journal").reset();
    closeModals();
    pollSyncCompletion();
    await refreshAll();
    showToast("Journal added");
  });

  /* Form: Settings */
  $("form-settings").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/config/settings", {
      method: "PUT",
      body: JSON.stringify({
        rss_poll_minutes: Number($("set-rss-min").value),
        api_poll_minutes: Number($("set-api-min").value),
        notify_min_score: Number($("set-notify-score").value),
        orcid_id: $("set-orcid").value.trim(),
        desktop_notifications: $("set-notify-enabled").checked,
        use_llm_triage: $("set-llm-enabled").checked,
        llm_model: $("set-llm-model").value.trim(),
      }),
    });
    closeModals();
    await refreshAll();
    showToast("Settings saved");
  });
}

(async function init() {
  initTheme();
  applyLayoutMode();
  bindEvents();
  await refreshAll();
  if (state.status?.is_syncing) {
    pollSyncCompletion();
  }
})();
