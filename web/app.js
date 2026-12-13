const API_KEY_STORAGE_KEY = "sentiment-system-api-key";
const USERNAME_STORAGE_KEY = "sentiment-system-username";
const DEFAULT_COMPANIES = ["META", "CRM", "V", "DIS", "WHR", "T", "AMAT"];
const DEFAULT_DATES = {
  META: "2026-08-28",
  V: "2026-08-28",
  DIS: "2022-02-15",
  WHR: "2022-02-15",
  CRM: "2022-02-15",
};
const FALLBACK_FROZEN_DATE = "2026-08-28";

const SCOPE_LABELS = {
  frozen: "Frozen Research",
  operational: "Live Cache",
};

const RISK_LABELS = {
  low: "Low",
  medium: "Moderate",
  high: "High",
};

const HORIZON_LABELS = {
  short_term: "Short-term",
  long_term: "Long-term",
};

const STYLE_LABELS = {
  passive: "Passive",
  active: "Active",
};

const THESIS_PRESETS = {
  conservative: {
    risk_tolerance: "low",
    investment_horizon: "long_term",
    investment_style: "passive",
    description: "Conservative profile",
  },
  balanced: {
    risk_tolerance: "medium",
    investment_horizon: "long_term",
    investment_style: "active",
    description: "Balanced profile",
  },
  aggressive: {
    risk_tolerance: "high",
    investment_horizon: "short_term",
    investment_style: "active",
    description: "Aggressive profile",
  },
};

const state = {
  apiKey: sessionStorage.getItem(API_KEY_STORAGE_KEY),
  username: sessionStorage.getItem(USERNAME_STORAGE_KEY) || "",
  theses: [],
  editingThesisId: null,
  lastPrediction: null,
  evidenceFilter: "all",
  userEditedDate: false,
  busy: false,
};

const sessionTrigger = document.querySelector("#session-trigger");
const sessionModal = document.querySelector("#session-modal");
const closeSessionModal = document.querySelector("#close-session-modal");
const placeholderConnect = document.querySelector("#placeholder-connect");
const connectionState = document.querySelector("#connection-state");
const apiKeyPanel = document.querySelector("#api-key-panel");
const apiKeyValue = document.querySelector("#api-key-value");
const copyApiKeyBtn = document.querySelector("#copy-api-key");
const clearSessionBtn = document.querySelector("#clear-session");
const accountForm = document.querySelector("#account-form");
const fillDemoAccountBtn = document.querySelector("#fill-demo-account");
const connectKeyForm = document.querySelector("#connect-key-form");
const accountMessage = document.querySelector("#account-message");

const batchForm = document.querySelector("#batch-form");
const batchCompanyInput = document.querySelector("#batch-company");
const batchAsOfInput = document.querySelector("#batch-as-of");
const resetDefaultDateBtn = document.querySelector("#reset-default-date");
const batchScopeInput = document.querySelector("#batch-scope");
const loadPredictionBtn = document.querySelector("#load-prediction");
const batchSubmit = document.querySelector("#batch-submit");
const batchMessage = document.querySelector("#batch-message");

const predictionPlaceholder = document.querySelector("#prediction-placeholder");
const predictionCard = document.querySelector("#prediction-card");
const evidenceSection = document.querySelector("#evidence-section");
const stage2Card = document.querySelector("#stage2-card");
const predictionCompanyChip = document.querySelector("#prediction-company-chip");
const predictionCutoffChip = document.querySelector("#prediction-cutoff-chip");
const predictionScopeChip = document.querySelector("#prediction-scope-chip");
const predictionModelChip = document.querySelector("#prediction-model-chip");
const predictionRunId = document.querySelector("#prediction-run-id");
const predictionLatencyChip = document.querySelector("#prediction-latency-chip");
const predictionBaseScore = document.querySelector("#prediction-base-score");
const predictionBase = document.querySelector("#prediction-base");
const predictionPersonalizedScore = document.querySelector("#prediction-personalized-score");
const predictionPersonalized = document.querySelector("#prediction-personalized");
const predictionDeltaBadge = document.querySelector("#prediction-delta-badge");
const baseMarker = document.querySelector("#base-marker");
const persBaseMarker = document.querySelector("#pers-base-marker");
const persMarker = document.querySelector("#pers-marker");
const predictionConfidence = document.querySelector("#prediction-confidence");
const predictionLookback = document.querySelector("#prediction-lookback");
const predictionEvidenceCount = document.querySelector("#prediction-evidence-count");
const predictionReasoning = document.querySelector("#prediction-reasoning");
const predictionThesisTags = document.querySelector("#prediction-thesis-tags");
const predictionMessage = document.querySelector("#prediction-message");
const predictionEvidence = document.querySelector("#prediction-evidence");
const auditContent = document.querySelector("#audit-content");

const thesisForm = document.querySelector("#thesis-form");
const thesisSubmit = document.querySelector("#thesis-submit");
const cancelEdit = document.querySelector("#cancel-edit");
const thesisMessage = document.querySelector("#thesis-message");
const thesisList = document.querySelector("#thesis-list");
const thesisCount = document.querySelector("#thesis-count");
const refreshThesesBtn = document.querySelector("#refresh-theses");

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatScope(scope) {
  return SCOPE_LABELS[scope] || String(scope || "Frozen Research");
}

function formatRisk(value) {
  return RISK_LABELS[value] || String(value || "");
}

function formatHorizon(value) {
  return HORIZON_LABELS[value] || String(value || "").replaceAll("_", " ");
}

function formatStyle(value) {
  return STYLE_LABELS[value] || String(value || "");
}

function setMessage(element, text, kind = "") {
  element.textContent = text;
  element.className = `message ${kind}`.trim();
}

function setBusy(busy, message = "") {
  state.busy = busy;
  document.querySelectorAll(".company-pill, [data-preset]").forEach((btn) => {
    btn.disabled = busy;
  });
  batchAsOfInput.disabled = busy;
  resetDefaultDateBtn.disabled = busy;
  batchScopeInput.disabled = busy;
  loadPredictionBtn.disabled = busy;
  batchSubmit.disabled = busy;
  thesisSubmit.disabled = busy;
  predictionCard.classList.toggle("is-loading", busy);
  evidenceSection.classList.toggle("is-loading", busy);
  predictionCard.setAttribute("aria-busy", busy ? "true" : "false");
  evidenceSection.setAttribute("aria-busy", busy ? "true" : "false");
  if (busy && message) {
    setMessage(batchMessage, message, "loading");
  }
}

function openSessionModal() {
  if (typeof sessionModal.showModal === "function") {
    sessionModal.showModal();
  } else {
    sessionModal.setAttribute("open", "");
  }
}

function closeModal() {
  if (typeof sessionModal.close === "function" && sessionModal.open) {
    sessionModal.close();
  } else {
    sessionModal.removeAttribute("open");
  }
}

function updateSessionView() {
  const hasKey = Boolean(state.apiKey);
  apiKeyPanel.hidden = !hasKey;
  apiKeyValue.textContent = hasKey ? state.apiKey : "";
  const shortKey = hasKey ? `···${state.apiKey.slice(-4)}` : "";
  connectionState.textContent = hasKey ? `${state.username || "Account"} (${shortKey})` : "Sign In";
  sessionTrigger.classList.toggle("ready", hasKey);
  placeholderConnect.hidden = hasKey;
}

function setSession(apiKey, username = "") {
  state.apiKey = apiKey;
  state.username = username;
  if (apiKey) {
    sessionStorage.setItem(API_KEY_STORAGE_KEY, apiKey);
    if (username) {
      sessionStorage.setItem(USERNAME_STORAGE_KEY, username);
    } else {
      sessionStorage.removeItem(USERNAME_STORAGE_KEY);
    }
  } else {
    sessionStorage.removeItem(API_KEY_STORAGE_KEY);
    sessionStorage.removeItem(USERNAME_STORAGE_KEY);
  }
  updateSessionView();
}

function errorMessage(payload, status) {
  if (typeof payload?.detail === "string") {
    return payload.detail;
  }
  if (Array.isArray(payload?.detail)) {
    return payload.detail.map((item) => item.msg || "Invalid value").join("; ");
  }
  return `Request failed (${status})`;
}

async function request(path, options = {}) {
  const headers = { Accept: "application/json", ...(options.headers || {}) };
  if (options.body) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, { ...options, headers });
  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = { detail: text };
    }
  }
  if (!response.ok) {
    throw new Error(errorMessage(payload, response.status));
  }
  return payload;
}

function requireApiKey() {
  if (!state.apiKey) {
    openSessionModal();
    throw new Error("Sign in first.");
  }
  return state.apiKey;
}

function apiKeyQuery() {
  return `?api_key=${encodeURIComponent(requireApiKey())}`;
}

function readQueryBar() {
  const company = batchCompanyInput.value.trim().toUpperCase();
  const asOf = batchAsOfInput.value;
  const sourceScope = batchScopeInput.value;
  if (!company || !asOf) {
    throw new Error("Select a company and date.");
  }
  return { company, asOf, sourceScope };
}

function predictionPath(company, asOf, sourceScope) {
  const params = new URLSearchParams({
    api_key: requireApiKey(),
    as_of: asOf,
    forecast_horizon_days: "20",
  });
  if (sourceScope) {
    params.set("source_scope", sourceScope);
  }
  return `/companies/${encodeURIComponent(company)}/prediction?${params.toString()}`;
}

function polaritySymbol(label) {
  const upper = String(label || "").toUpperCase();
  if (upper === "POSITIVE") return "▲";
  if (upper === "NEGATIVE") return "▼";
  return "●";
}

function polarityClass(label) {
  const lower = String(label || "neutral").toLowerCase();
  if (lower === "positive" || lower === "negative") return lower;
  return "neutral";
}

function clampPercent(score) {
  return `${Math.max(2, Math.min(98, Number(score) * 100)).toFixed(1)}%`;
}

function syncCompanyPills(selected) {
  const normalized = String(selected || "").trim().toUpperCase();
  document.querySelectorAll(".company-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.company === normalized);
  });
}

function normalizeSpacing(text) {
  return String(text || "")
    .replace(/\$\s+([\d(])/g, "$$$1")
    .replace(/\(\s+([\d.,$]+)\s+\)/g, "($1)")
    .replace(/(\d)\s+%/g, "$1%")
    .replace(/[ \f\v]+/g, " ")
    .trim();
}

function mergeTableCells(rawCells) {
  const cleaned = rawCells.map((c) => normalizeSpacing(c)).filter((c) => c !== "");
  const merged = [];
  for (let i = 0; i < cleaned.length; i += 1) {
    const token = cleaned[i];
    if ((token === "$" || token === "(") && i + 1 < cleaned.length) {
      merged.push(`${token}${cleaned[i + 1]}`);
      i += 1;
    } else if ((token === "%" || token === ")") && merged.length > 0) {
      merged[merged.length - 1] += token;
    } else {
      merged.push(token);
    }
  }
  return merged;
}

function isNumericCell(cell) {
  return /^[\s$€£(+-]*\d[\d,.\s%)]*$|^—$|^-$|^>$/.test(cell) || /^[><]?\s*\d+%$/.test(cell);
}

function renderExcerptBody(rawText) {
  const text = String(rawText || "").replace(/\r\n?/g, "\n").trim();
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const tabbedLines = lines.filter((line) => line.includes("\t"));

  if (tabbedLines.length >= 2) {
    const blocks = [];
    let currentRows = [];

    const flushTable = () => {
      if (!currentRows.length) return;
      const maxCols = Math.max(...currentRows.map((row) => row.length));
      const bodyHtml = currentRows
        .map((row, rowIdx) => {
          const isHeader = rowIdx === 0 && row.every((cell) => !isNumericCell(cell) || /^(20\d\d|19\d\d)$/.test(cell));
          const cellsHtml = row
            .map((cell, colIdx) => {
              const align = colIdx > 0 && isNumericCell(cell) ? ' class="num-cell"' : "";
              const tag = isHeader ? "th" : "td";
              return `<${tag}${align}>${escapeHtml(cell)}</${tag}>`;
            })
            .join("");
          const padCount = maxCols - row.length;
          const padding = padCount > 0 ? `<td colspan="${padCount}"></td>` : "";
          return `<tr>${cellsHtml}${padding}</tr>`;
        })
        .join("");
      blocks.push(`<div class="excerpt-table-wrap"><table class="excerpt-table"><tbody>${bodyHtml}</tbody></table></div>`);
      currentRows = [];
    };

    for (const line of lines) {
      if (line.includes("\t")) {
        const cells = mergeTableCells(line.split("\t"));
        if (cells.length) currentRows.push(cells);
      } else {
        flushTable();
        blocks.push(`<p class="evidence-excerpt-caption">${escapeHtml(normalizeSpacing(line))}</p>`);
      }
    }
    flushTable();
    return `<div class="evidence-excerpt evidence-excerpt-structured">${blocks.join("")}</div>`;
  }

  const formattedProse = lines.map(normalizeSpacing).join("\n");
  return `<p class="evidence-excerpt">${escapeHtml(formattedProse)}</p>`;
}

function renderEvidenceList(evidence, filter = "all") {
  const filtered = filter === "all"
    ? evidence
    : evidence.filter((item) => polarityClass(item.sentiment?.label) === filter);

  if (!filtered.length) {
    predictionEvidence.innerHTML = '<div class="empty-state">No excerpts match this filter.</div>';
    return;
  }

  const renderEvidenceItem = (item, idx) => {
    const label = String(item.sentiment.label).toUpperCase();
    const tone = polarityClass(label);
    const importancePct = Math.round(Number(item.importance_score) * 100);
    const contextBlock = item.generated_context
      ? `<div class="evidence-context"><strong>AI Context</strong>${escapeHtml(item.generated_context)}</div>`
      : "";
    return `
      <article class="evidence-item evidence-${tone}">
        <div class="evidence-meta">
          <div class="evidence-meta-left">
            <span class="evidence-rank">#${idx + 1}</span>
            <span class="evidence-date">${escapeHtml(item.published_at)}</span>
            <span class="evidence-sentiment evidence-sentiment-${tone}" aria-label="Excerpt sentiment: ${escapeHtml(label)}">
              ${polaritySymbol(label)} ${escapeHtml(label)} · ${Number(item.sentiment.score).toFixed(2)}
            </span>
          </div>
          <div class="evidence-meta-right">
            <span class="importance-meter">
              <span class="label-row">
                Relevance
                <span class="tip" tabindex="0" role="note" aria-label="About Relevance" data-tip="AI-assigned importance weight (0–100%) measuring how material this excerpt is to the overall score.">?</span>
              </span>
              <span class="importance-bar" aria-hidden="true"><span style="width: ${importancePct}%"></span></span>
              <strong class="num">${importancePct}%</strong>
            </span>
          </div>
        </div>
        ${contextBlock}
        ${renderExcerptBody(item.excerpt)}
      </article>
    `;
  };

  const preview = filtered.slice(0, 5).map((item, idx) => renderEvidenceItem(item, idx)).join("");
  const remaining = filtered.slice(5);
  const more = remaining.length
    ? `<details class="evidence-more"><summary><span class="show-more-label">Show ${remaining.length} more excerpts</span><span class="show-less-label">Show fewer</span></summary><div class="evidence-more-body"></div></details>`
    : "";
  predictionEvidence.innerHTML = preview + more;

  if (remaining.length) {
    const detailsEl = predictionEvidence.querySelector(".evidence-more");
    const bodyEl = detailsEl?.querySelector(".evidence-more-body");
    let renderedCount = 0;
    const renderBatch = () => {
      if (!bodyEl) return;
      const chunk = remaining.slice(renderedCount, renderedCount + 40);
      if (!chunk.length) return;
      bodyEl.insertAdjacentHTML(
        "beforeend",
        chunk.map((item, offset) => renderEvidenceItem(item, 5 + renderedCount + offset)).join(""),
      );
      renderedCount += chunk.length;
      const existingBtn = bodyEl.querySelector(".load-more-excerpts");
      if (existingBtn) existingBtn.remove();
      if (renderedCount < remaining.length) {
        const left = remaining.length - renderedCount;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-outline load-more-excerpts";
        btn.textContent = `Load next ${Math.min(40, left)} of ${left} remaining`;
        btn.addEventListener("click", renderBatch);
        bodyEl.appendChild(btn);
      }
    };
    detailsEl?.addEventListener("toggle", () => {
      if (detailsEl.open && renderedCount === 0) {
        renderBatch();
      }
    });
  }
}

function renderAuditTrace(prediction) {
  const meta = prediction.run_metadata || {};
  const cfg = meta.configuration || {};
  const rows = [
    ["Analysis ID", prediction.prediction_id || "—"],
    ["Run ID", prediction.run_id || "—"],
    ["Rule Version", prediction.rule_version || "—"],
    ["AI Model", [cfg.provider, cfg.model].filter(Boolean).join(" / ") || "—"],
    ["Dataset", formatScope(cfg.source_scope || batchScopeInput.value)],
    ["Cutoff Rule", cfg.publication_rule || "published_at < as_of"],
    ["Manifest", cfg.source_manifest_version || "—"],
    ["Horizon", `${prediction.forecast_horizon_days}d`],
  ];
  const dl = rows
    .map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd class="num">${escapeHtml(value)}</dd></div>`)
    .join("");
  const thesisJson = JSON.stringify(prediction.thesis_parameters || {}, null, 2);
  auditContent.innerHTML = `
    <dl class="audit-grid">${dl}</dl>
    <pre class="audit-json">${escapeHtml(thesisJson)}</pre>
  `;
}

function renderPrediction(prediction, elapsedMs = null) {
  state.lastPrediction = prediction;
  predictionCard.hidden = false;
  evidenceSection.hidden = false;
  predictionPlaceholder.hidden = true;

  const meta = prediction.run_metadata || {};
  const cfg = meta.configuration || {};
  const base = prediction.base_sentiment;
  const pers = prediction.personalized_sentiment;
  const baseScore = Number(base.score);
  const persScore = Number(pers.score);
  const delta = persScore - baseScore;

  predictionCompanyChip.textContent = prediction.company;
  predictionCutoffChip.textContent = `Before ${prediction.as_of}`;
  predictionScopeChip.textContent = formatScope(cfg.source_scope || batchScopeInput.value);
  predictionModelChip.textContent = cfg.model || "Saved";
  predictionRunId.textContent = `#${String(prediction.run_id).slice(0, 8)}`;
  predictionRunId.title = `Run ID: ${prediction.run_id}`;
  predictionLatencyChip.textContent = elapsedMs !== null ? `${Math.round(elapsedMs)} ms · 0 AI calls` : "0 AI calls";

  const baseTone = polarityClass(base.label);
  const persTone = polarityClass(pers.label);

  predictionBaseScore.textContent = baseScore.toFixed(2);
  predictionBase.textContent = `${polaritySymbol(base.label)} ${base.label}`;
  predictionBase.className = `sentiment-badge sentiment-${baseTone}`;
  baseMarker.style.left = clampPercent(baseScore);

  predictionPersonalizedScore.textContent = persScore.toFixed(2);
  predictionPersonalized.textContent = `${polaritySymbol(pers.label)} ${pers.label}`;
  predictionPersonalized.className = `sentiment-badge sentiment-${persTone}`;
  persBaseMarker.style.left = clampPercent(baseScore);
  persMarker.style.left = clampPercent(persScore);

  if (base.label !== pers.label) {
    predictionDeltaBadge.textContent = `${base.label} → ${pers.label}`;
  } else if (Math.abs(delta) >= 0.005) {
    const sign = delta > 0 ? "+" : "−";
    predictionDeltaBadge.textContent = `${sign}${Math.abs(delta).toFixed(2)} vs. Base`;
  } else {
    predictionDeltaBadge.textContent = "0 AI calls";
  }

  predictionConfidence.textContent = `${(Number(prediction.confidence) * 100).toFixed(0)}%`;
  predictionLookback.textContent = `${prediction.lookback_days}d`;
  const evidence = prediction.evidence || [];
  predictionEvidenceCount.textContent = String(evidence.length);

  predictionReasoning.textContent = prediction.reasoning || "";

  const params = prediction.thesis_parameters || {};
  const tags = [
    params.risk_tolerance ? `Risk: ${formatRisk(params.risk_tolerance)}` : null,
    params.investment_horizon ? `Horizon: ${formatHorizon(params.investment_horizon)}` : null,
    params.investment_style ? `Style: ${formatStyle(params.investment_style)}` : null,
  ].filter(Boolean);
  predictionThesisTags.innerHTML = tags.map((tag) => `<span class="chip chip-accent">${escapeHtml(tag)}</span>`).join("");

  stage2Card.classList.remove("recomputed");
  void stage2Card.offsetWidth;
  stage2Card.classList.add("recomputed");

  renderEvidenceList(evidence, state.evidenceFilter);
  renderAuditTrace(prediction);
}

function readThesisForm() {
  const companies = document.querySelector("#thesis-companies").value
    .split(",")
    .map((company) => company.trim().toUpperCase())
    .filter(Boolean);
  return {
    companies,
    risk_tolerance: document.querySelector("#risk-tolerance").value,
    investment_horizon: document.querySelector("#investment-horizon").value,
    investment_style: document.querySelector("#investment-style").value,
    description: document.querySelector("#thesis-description").value.trim() || null,
  };
}

function syncPresetHighlight() {
  const risk = document.querySelector("#risk-tolerance").value;
  const horizon = document.querySelector("#investment-horizon").value;
  const style = document.querySelector("#investment-style").value;
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    const preset = THESIS_PRESETS[btn.dataset.preset];
    const matches =
      preset &&
      preset.risk_tolerance === risk &&
      preset.investment_horizon === horizon &&
      preset.investment_style === style;
    btn.classList.toggle("active", Boolean(matches));
  });
}

function resetThesisForm() {
  state.editingThesisId = null;
  document.querySelector("#thesis-companies").value = DEFAULT_COMPANIES.join(", ");
  document.querySelector("#risk-tolerance").value = "medium";
  document.querySelector("#investment-horizon").value = "long_term";
  document.querySelector("#investment-style").value = "passive";
  document.querySelector("#thesis-description").value = "";
  thesisSubmit.textContent = "Apply";
  cancelEdit.hidden = true;
  syncPresetHighlight();
}

function editThesis(thesis) {
  state.editingThesisId = thesis.thesis_id;
  document.querySelector("#thesis-companies").value = thesis.companies.join(", ");
  document.querySelector("#risk-tolerance").value = thesis.risk_tolerance;
  document.querySelector("#investment-horizon").value = thesis.investment_horizon;
  document.querySelector("#investment-style").value = thesis.investment_style;
  document.querySelector("#thesis-description").value = thesis.description || "";
  thesisSubmit.textContent = "Apply";
  cancelEdit.hidden = false;
  syncPresetHighlight();
}

function renderTheses(theses) {
  state.theses = theses;
  thesisCount.textContent = String(theses.length);
  if (!theses.length) {
    thesisList.innerHTML = '<div class="empty-state">No saved profiles.</div>';
    return;
  }
  thesisList.innerHTML = theses
    .map(
      (thesis) => `
    <article class="thesis-card">
      <h3>${escapeHtml(thesis.companies.join(", "))}</h3>
      <div class="thesis-meta">
        <span class="chip">${escapeHtml(formatRisk(thesis.risk_tolerance))}</span>
        <span class="chip">${escapeHtml(formatHorizon(thesis.investment_horizon))}</span>
        <span class="chip">${escapeHtml(formatStyle(thesis.investment_style))}</span>
      </div>
      ${thesis.description ? `<p>${escapeHtml(thesis.description)}</p>` : ""}
      <button class="btn-inline edit-thesis" type="button" data-thesis-id="${escapeHtml(thesis.thesis_id)}">Load</button>
    </article>
  `,
    )
    .join("");
  thesisList.querySelectorAll(".edit-thesis").forEach((button) => {
    button.addEventListener("click", () => {
      const thesis = theses.find((item) => item.thesis_id === button.dataset.thesisId);
      if (thesis) editThesis(thesis);
    });
  });
}

async function loadTheses() {
  if (!state.apiKey) {
    renderTheses([]);
    return [];
  }
  try {
    const payload = await request(`/user/strategy${apiKeyQuery()}`);
    const theses = payload.theses || [];
    renderTheses(theses);
    return theses;
  } catch (error) {
    setMessage(thesisMessage, error.message, "error");
    return [];
  }
}

async function ensureThesisCovers(company) {
  const ticker = String(company || "").trim().toUpperCase();
  if (!ticker) return;
  if (state.theses.some((t) => t.companies.includes(ticker))) {
    return;
  }
  const existing = state.theses[0] || null;
  if (existing) {
    const companies = Array.from(new Set([...existing.companies, ...DEFAULT_COMPANIES, ticker]));
    await request(`/user/strategy/${encodeURIComponent(existing.thesis_id)}${apiKeyQuery()}`, {
      method: "PUT",
      body: JSON.stringify({
        companies,
        risk_tolerance: existing.risk_tolerance,
        investment_horizon: existing.investment_horizon,
        investment_style: existing.investment_style,
        description: existing.description || null,
      }),
    });
  } else {
    const form = readThesisForm();
    const companies = Array.from(new Set([...DEFAULT_COMPANIES, ...form.companies, ticker]));
    await request(`/user/strategy${apiKeyQuery()}`, {
      method: "POST",
      body: JSON.stringify({
        companies,
        risk_tolerance: form.risk_tolerance || "medium",
        investment_horizon: form.investment_horizon || "long_term",
        investment_style: form.investment_style || "active",
        description: form.description || "Default profile",
      }),
    });
  }
  const updated = await loadTheses();
  if (updated.length) {
    editThesis(updated[0]);
  }
}

async function loadCachedPrediction({ silentIfMissing = false } = {}) {
  const { company, asOf, sourceScope } = readQueryBar();
  requireApiKey();
  await ensureThesisCovers(company);
  const t0 = performance.now();
  try {
    const prediction = await request(predictionPath(company, asOf, sourceScope));
    const elapsed = performance.now() - t0;
    renderPrediction(prediction, elapsed);
    setMessage(batchMessage, "");
    setMessage(predictionMessage, "");
    return true;
  } catch (error) {
    if (!silentIfMissing) {
      setMessage(batchMessage, error.message, "error");
    }
    return false;
  }
}

async function saveThesisAndRefresh({ targetThesisId = null } = {}) {
  const payload = readThesisForm();
  const thesisId = targetThesisId || state.editingThesisId;
  const path = thesisId
    ? `/user/strategy/${encodeURIComponent(thesisId)}${apiKeyQuery()}`
    : `/user/strategy${apiKeyQuery()}`;
  const response = await request(path, {
    method: thesisId ? "PUT" : "POST",
    body: JSON.stringify(payload),
  });
  await loadTheses();
  if (response?.thesis_id) {
    state.editingThesisId = response.thesis_id;
  }
  return response;
}

// --- Events ---
sessionTrigger.addEventListener("click", openSessionModal);
placeholderConnect.addEventListener("click", openSessionModal);
closeSessionModal.addEventListener("click", closeModal);
sessionModal.addEventListener("click", (event) => {
  if (event.target === sessionModal) closeModal();
});

fillDemoAccountBtn.addEventListener("click", () => {
  const suffix = Math.random().toString(36).slice(2, 7);
  document.querySelector("#account-email").value = `demo-${suffix}@sentiment-ai.local`;
  document.querySelector("#account-username").value = `analyst_${suffix}`;
});

accountForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setMessage(accountMessage, "Creating account…");
  try {
    const username = document.querySelector("#account-username").value.trim();
    const payload = await request("/user/account", {
      method: "POST",
      body: JSON.stringify({
        email: document.querySelector("#account-email").value.trim(),
        username,
      }),
    });
    setSession(payload.api_key, username);
    setMessage(accountMessage, "Account created. Loading default analysis…", "success");
    await loadTheses();
    await loadCachedPrediction({ silentIfMissing: true });
    setMessage(accountMessage, "Account ready. Copy your key if you want to reuse it later.", "success");
  } catch (error) {
    setMessage(accountMessage, error.message, "error");
  }
});

connectKeyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const key = document.querySelector("#existing-api-key").value.trim();
  if (!key) return;
  setMessage(accountMessage, "Signing in…");
  try {
    const payload = await request(`/user/strategy?api_key=${encodeURIComponent(key)}`);
    const theses = payload.theses || [];
    setSession(key, "Account");
    renderTheses(theses);
    document.querySelector("#existing-api-key").value = "";
    setMessage(accountMessage, "");
    if (theses.length) {
      editThesis(theses[0]);
      await loadCachedPrediction({ silentIfMissing: true });
    }
    closeModal();
  } catch (error) {
    setMessage(accountMessage, error.message, "error");
  }
});

copyApiKeyBtn.addEventListener("click", async () => {
  if (!state.apiKey) return;
  try {
    await navigator.clipboard.writeText(state.apiKey);
    setMessage(accountMessage, "Key copied.", "success");
  } catch {
    setMessage(accountMessage, "Select and copy the key manually.");
  }
});

clearSessionBtn.addEventListener("click", () => {
  setSession(null, "");
  resetThesisForm();
  renderTheses([]);
  setMessage(accountMessage, "Signed out.");
  setMessage(thesisMessage, "");
});

function defaultDateFor(company) {
  return DEFAULT_DATES[String(company || "").trim().toUpperCase()] || FALLBACK_FROZEN_DATE;
}

function updateDefaultDateButton() {
  const ticker = String(batchCompanyInput.value || "").trim().toUpperCase();
  const hasScored = Object.prototype.hasOwnProperty.call(DEFAULT_DATES, ticker);
  const targetDate = defaultDateFor(ticker);
  const isCustom = batchAsOfInput.value !== targetDate || batchScopeInput.value !== "frozen";
  resetDefaultDateBtn.textContent = hasScored ? `Scored: ${targetDate}` : `Default: ${targetDate}`;
  resetDefaultDateBtn.classList.toggle("is-custom", isCustom);
  resetDefaultDateBtn.title = isCustom
    ? `Click to reset ${ticker} back to ${targetDate} (Frozen Research)`
    : `Using ${hasScored ? "pre-scored" : "default"} date ${targetDate} for ${ticker}`;
}

function applyDefaultQueryState(ticker = batchCompanyInput.value) {
  const normalized = String(ticker || "META").trim().toUpperCase();
  const targetDate = defaultDateFor(normalized);
  batchCompanyInput.value = normalized;
  syncCompanyPills(normalized);
  batchAsOfInput.value = targetDate;
  batchScopeInput.value = "frozen";
  state.userEditedDate = false;
  updateDefaultDateButton();
  return targetDate;
}

document.querySelectorAll(".company-pill").forEach((pill) => {
  pill.addEventListener("click", async () => {
    if (state.busy) return;
    const ticker = pill.dataset.company;
    const dateVal = applyDefaultQueryState(ticker);
    setMessage(batchMessage, "");
    if (state.apiKey) {
      setBusy(true, `Loading ${ticker} (${dateVal})…`);
      try {
        const loaded = await loadCachedPrediction({ silentIfMissing: true });
        if (!loaded) {
          setMessage(
            batchMessage,
            `No saved analysis for ${ticker} on ${dateVal}. Click Run AI to score.`,
          );
        }
      } finally {
        setBusy(false);
      }
    }
  });
});

batchAsOfInput.addEventListener("change", () => {
  state.userEditedDate = true;
  updateDefaultDateButton();
});

batchScopeInput.addEventListener("change", updateDefaultDateButton);

resetDefaultDateBtn.addEventListener("click", async () => {
  if (state.busy) return;
  const ticker = String(batchCompanyInput.value || "META").trim().toUpperCase();
  const dateVal = applyDefaultQueryState(ticker);
  setMessage(batchMessage, "");
  if (state.apiKey && state.theses.length) {
    setBusy(true, `Loading ${ticker} (${dateVal})…`);
    try {
      const loaded = await loadCachedPrediction({ silentIfMissing: true });
      if (!loaded) {
        setMessage(
          batchMessage,
          `No saved analysis for ${ticker} on ${dateVal}. Click Run AI to score.`,
        );
      }
    } finally {
      setBusy(false);
    }
  }
});

loadPredictionBtn.addEventListener("click", async () => {
  if (state.busy) return;
  const { company, asOf } = readQueryBar();
  setBusy(true, `Loading ${company} (${asOf})…`);
  try {
    await loadCachedPrediction();
  } catch (error) {
    setMessage(batchMessage, error.message, "error");
  } finally {
    setBusy(false);
  }
});

batchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.busy) return;
  const { company, asOf, sourceScope } = readQueryBar();
  setBusy(true, `Scoring ${company} (${asOf}) with AI…`);
  setMessage(predictionMessage, "");
  try {
    requireApiKey();
    await ensureThesisCovers(company);
    const batch = await request("/batch/run", {
      method: "POST",
      body: JSON.stringify({ company, as_of: asOf, source_scope: sourceScope }),
    });
    const t0 = performance.now();
    const prediction = await request(predictionPath(company, asOf, sourceScope));
    renderPrediction(prediction, performance.now() - t0);
    setMessage(
      batchMessage,
      `Scored ${batch.document_count} doc(s), ${batch.scored_chunk_count} excerpts.`,
      "success",
    );
  } catch (error) {
    setMessage(batchMessage, error.message, "error");
  } finally {
    setBusy(false);
  }
});

thesisForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.busy) return;
  setBusy(true, "Applying investor profile…");
  setMessage(thesisMessage, "Applying…");
  try {
    requireApiKey();
    const existingForCompany = state.theses.find((t) =>
      t.companies.includes(batchCompanyInput.value.trim().toUpperCase()),
    );
    await saveThesisAndRefresh({ targetThesisId: state.editingThesisId || existingForCompany?.thesis_id || null });
    const loaded = await loadCachedPrediction({ silentIfMissing: true });
    setMessage(thesisMessage, loaded ? "" : "Profile saved.", loaded ? "" : "success");
    if (!loaded) setMessage(batchMessage, "");
  } catch (error) {
    setMessage(thesisMessage, error.message, "error");
    setMessage(batchMessage, "");
  } finally {
    setBusy(false);
  }
});

document.querySelectorAll("[data-preset]").forEach((button) => {
  button.addEventListener("click", async () => {
    if (state.busy) return;
    const preset = THESIS_PRESETS[button.dataset.preset];
    if (!preset) return;
    document.querySelector("#risk-tolerance").value = preset.risk_tolerance;
    document.querySelector("#investment-horizon").value = preset.investment_horizon;
    document.querySelector("#investment-style").value = preset.investment_style;
    document.querySelector("#thesis-description").value = preset.description;
    syncPresetHighlight();
    if (!state.apiKey) {
      setMessage(thesisMessage, "Sign in to apply profile.");
      return;
    }
    const label = button.textContent.trim();
    setBusy(true, `Applying ${label} profile…`);
    setMessage(thesisMessage, "Applying…");
    try {
      const company = batchCompanyInput.value.trim().toUpperCase();
      const match = state.theses.find((t) => t.companies.includes(company));
      await saveThesisAndRefresh({ targetThesisId: match?.thesis_id || state.editingThesisId || null });
      const loaded = await loadCachedPrediction({ silentIfMissing: true });
      setMessage(thesisMessage, loaded ? "" : "Profile saved.", loaded ? "" : "success");
      if (!loaded) setMessage(batchMessage, "");
    } catch (error) {
      setMessage(thesisMessage, error.message, "error");
      setMessage(batchMessage, "");
    } finally {
      setBusy(false);
    }
  });
});

["#risk-tolerance", "#investment-horizon", "#investment-style"].forEach((selector) => {
  document.querySelector(selector).addEventListener("change", syncPresetHighlight);
});

document.querySelectorAll(".filter-pill").forEach((pill) => {
  pill.addEventListener("click", () => {
    state.evidenceFilter = pill.dataset.filter || "all";
    document.querySelectorAll(".filter-pill").forEach((el) => {
      el.classList.toggle("active", el === pill);
    });
    if (state.lastPrediction) {
      renderEvidenceList(state.lastPrediction.evidence || [], state.evidenceFilter);
    }
  });
});

refreshThesesBtn.addEventListener("click", (event) => {
  event.preventDefault();
  loadTheses();
});
cancelEdit.addEventListener("click", resetThesisForm);

// Boot
updateSessionView();
syncPresetHighlight();
applyDefaultQueryState("META");
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    applyDefaultQueryState(batchCompanyInput.value || "META");
  }
});
loadTheses().then(async (theses) => {
  if (theses.length) {
    editThesis(theses[0]);
  }
  if (state.apiKey) {
    const { company, asOf } = readQueryBar();
    setBusy(true, `Loading ${company} (${asOf})…`);
    try {
      await loadCachedPrediction({ silentIfMissing: true });
    } finally {
      setBusy(false);
    }
  }
});
