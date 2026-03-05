/* ═══════════════════════════════════════════════════════════════
   Query Optimization Agent — Frontend Script

   WHERE QUERIES ARE STORED
   ────────────────────────
   Queries live in your browser's localStorage under the key
   "qoa_queries".  On the very first load the DEFAULT_QUERIES
   below are written there.  Every add / edit / delete saves
   back automatically — changes survive page refreshes.

   To hard-reset to defaults, run in browser DevTools → Console:
       localStorage.removeItem("qoa_queries"); location.reload();
   ═══════════════════════════════════════════════════════════════ */

const API_BASE = "http://localhost:8000";
const STORAGE_KEY = "qoa_queries";

// ─────────────────────────────────────────────────────────────────────────────
// DEFAULT QUERIES — seeded into localStorage on first load.
// Edit these, then run the reset command above to reload them.
// ─────────────────────────────────────────────────────────────────────────────

const DEFAULT_QUERIES = {

  timeDuration: [
    {
      id: "td-1",
      label: "Long-running session rollup",
      sql:
        `SELECT
  user_id,
  session_id,
  MIN(event_timestamp) AS session_start,
  MAX(event_timestamp) AS session_end,
  COUNT(*) AS event_count
FROM \`your_project.your_dataset.events\`
WHERE DATE(event_timestamp) BETWEEN '2024-01-01' AND '2024-12-31'
GROUP BY 1, 2
ORDER BY session_end DESC`,
    },
    {
      id: "td-2",
      label: "Slow cross-join user report",
      sql:
        `SELECT *
FROM \`your_project.your_dataset.users\` u,
     \`your_project.your_dataset.orders\` o
WHERE u.user_id = o.user_id
  AND o.status = 'completed'`,
    },
  ],

  slotUsage: [
    {
      id: "su-1",
      label: "Heavy aggregation on raw events",
      sql:
        `SELECT
  DATE(created_at) AS day,
  product_id,
  SUM(revenue) AS total_revenue,
  COUNT(DISTINCT user_id) AS unique_buyers
FROM \`your_project.your_dataset.transactions\`
GROUP BY 1, 2`,
    },
    {
      id: "su-2",
      label: "Un-filtered full table scan",
      sql:
        `SELECT *
FROM \`your_project.your_dataset.page_views\`
WHERE page_url LIKE '%checkout%'`,
    },
  ],

  highCost: [
    {
      id: "hc-1",
      label: "SELECT * on large fact table",
      sql:
        `SELECT *
FROM \`your_project.your_dataset.fact_sales\`
WHERE EXTRACT(YEAR FROM sale_date) = 2024`,
    },
    {
      id: "hc-2",
      label: "Repeated subquery with no CTE",
      sql:
        `SELECT
  a.customer_id,
  a.order_total,
  (SELECT AVG(order_total)
   FROM \`your_project.your_dataset.orders\`
   WHERE customer_id = a.customer_id) AS avg_order
FROM \`your_project.your_dataset.orders\` a`,
    },
  ],

  dataScan: [
    {
      id: "ds-1",
      label: "No partition filter on events",
      sql:
        `SELECT
  user_id,
  event_name,
  event_timestamp
FROM \`your_project.your_dataset.events\`
WHERE user_id IN (
  SELECT user_id FROM \`your_project.your_dataset.vip_users\`
)`,
    },
    {
      id: "ds-2",
      label: "Multi-table join without pruning",
      sql:
        `SELECT
  o.order_id,
  u.email,
  p.product_name,
  o.quantity * p.unit_price AS line_total
FROM \`your_project.your_dataset.orders\`   o
JOIN \`your_project.your_dataset.users\`    u ON o.user_id    = u.user_id
JOIN \`your_project.your_dataset.products\` p ON o.product_id = p.product_id`,
    },
  ],
};


// ─────────────────────────────────────────────────────────────────────────────
// localStorage persistence
// ─────────────────────────────────────────────────────────────────────────────

function loadQueries() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore */ }
  saveQueries(DEFAULT_QUERIES);
  return JSON.parse(JSON.stringify(DEFAULT_QUERIES));
}

function saveQueries(data) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
}

let QUERIES = loadQueries();


// ─────────────────────────────────────────────────────────────────────────────
// Bootstrap
// ─────────────────────────────────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", () => {
  checkHealth();
  renderAllSections();
  initEditorModal();
});


// ─────────────────────────────────────────────────────────────────────────────
// Health check
// ─────────────────────────────────────────────────────────────────────────────

async function checkHealth() {
  const dot = document.getElementById("status-dot");
  const text = document.getElementById("status-text");
  const picker = document.getElementById("model-picker");
  try {
    const res = await fetch(`${API_BASE}/health`);
    const data = await res.json();

    if (data.status === "healthy") {
      const geminiOk = data.providers?.gemini?.configured;
      const bedrockOk = data.providers?.bedrock?.configured;
      const anyOk = geminiOk || bedrockOk;

      dot.className = anyOk ? "status-dot ok" : "status-dot error";
      text.textContent = anyOk
        ? "Ready"
        : "No provider configured — add keys to .env";

      // Populate model dropdown with display names
      if (data.available_models && picker) {
        const displayNames = data.model_display_names || {};
        picker.innerHTML = `<option value="">Auto (default model)</option>`;
        data.available_models.forEach(modelId => {
          const opt = document.createElement("option");
          opt.value = modelId;
          opt.textContent = displayNames[modelId] || modelId;
          if (modelId === data.default_model) opt.selected = true;
          picker.appendChild(opt);
        });
      }
    } else {
      dot.className = "status-dot error";
      text.textContent = "Backend error";
    }
  } catch {
    dot.className = "status-dot error";
    text.textContent = "Backend unreachable";
  }
}


// ─────────────────────────────────────────────────────────────────────────────
// Section config
// ─────────────────────────────────────────────────────────────────────────────

const SECTION_MAP = [
  { key: "timeDuration", listId: "list-timeDuration", countId: "count-timeDuration", sectionClass: "section-time" },
  { key: "slotUsage", listId: "list-slotUsage", countId: "count-slotUsage", sectionClass: "section-slot" },
  { key: "highCost", listId: "list-highCost", countId: "count-highCost", sectionClass: "section-cost" },
  { key: "dataScan", listId: "list-dataScan", countId: "count-dataScan", sectionClass: "section-scan" },
];

const SECTION_LABELS = {
  timeDuration: "Time Duration Expensive",
  slotUsage: "High Slot Usage",
  highCost: "High Cost",
  dataScan: "Highest Data Scan",
};


// ─────────────────────────────────────────────────────────────────────────────
// Render
// ─────────────────────────────────────────────────────────────────────────────

function renderAllSections() {
  SECTION_MAP.forEach(({ key, listId, countId, sectionClass }) => {
    renderSection(key, listId, countId, sectionClass);
  });
}

function renderSection(key, listId, countId, sectionClass) {
  const queries = QUERIES[key] || [];
  const listEl = document.getElementById(listId);
  const countEl = document.getElementById(countId);
  countEl.textContent = queries.length;
  listEl.innerHTML = "";
  queries.forEach((q, idx) => {
    listEl.appendChild(buildQueryItem(q, idx + 1, sectionClass, key));
  });
}

function reRenderSection(category) {
  const info = SECTION_MAP.find(s => s.key === category);
  if (info) renderSection(info.key, info.listId, info.countId, info.sectionClass);
}

// ─────────────────────────────────────────────────────────────────────────────
// Build a single query row
// NOTE: all dynamic data goes into data-* attributes or element content —
//       NEVER into inline onclick="..." strings (breaks on quotes/backticks).
// ─────────────────────────────────────────────────────────────────────────────

function buildQueryItem(query, num, sectionClass, category) {
  const item = document.createElement("div");
  item.className = "query-item";
  item.dataset.id = query.id;
  item.dataset.cat = category;

  const preview = query.sql.replace(/\s+/g, " ").trim().slice(0, 55);
  const safeId = "sql-" + query.id.replace(/[^a-zA-Z0-9_-]/g, "_");

  item.innerHTML = `
    <div class="query-header">
      <span class="query-num">${num}</span>
      <span class="query-label">${escHtml(query.label)}</span>
      <span class="query-preview">${escHtml(preview)}…</span>
      <div class="query-header-actions">
        <button class="qh-btn edit-btn" title="Edit query">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
            <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
          </svg>
        </button>
        <button class="qh-btn delete-btn" title="Delete query">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="3 6 5 6 21 6"/>
            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>
            <path d="M10 11v6M14 11v6"/>
            <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
          </svg>
        </button>
      </div>
      <svg class="chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <polyline points="6 9 12 15 18 9"/>
      </svg>
    </div>
    <div class="query-body">
      <div class="query-sql-wrap">
        <button class="copy-sql-btn" title="Copy SQL">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="9" y="9" width="13" height="13" rx="2"/>
            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
          </svg>
          Copy
        </button>
        <pre class="query-sql" id="${safeId}">${escHtml(query.sql)}</pre>
      </div>
      <div class="query-actions">
        <button class="optimize-btn">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
          </svg>
          Optimize with AI
        </button>
      </div>
    </div>
  `;

  // ── Wire up events via addEventListener (avoids HTML-attribute quote issues) ──

  // Toggle expand/collapse — click anywhere on header except action buttons
  item.querySelector(".query-header").addEventListener("click", (e) => {
    if (e.target.closest(".query-header-actions")) return;
    const isOpen = item.classList.contains("expanded");
    item.closest(".query-section")
      .querySelectorAll(".query-item.expanded")
      .forEach(el => el.classList.remove("expanded"));
    if (!isOpen) item.classList.add("expanded");
  });

  // Edit
  item.querySelector(".edit-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    openEditor("edit", category, query.id);
  });

  // Delete
  item.querySelector(".delete-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    deleteQuery(category, query.id);
  });

  // Copy SQL
  item.querySelector(".copy-sql-btn").addEventListener("click", () => {
    const pre = item.querySelector(".query-sql");
    navigator.clipboard.writeText(pre.textContent).then(() => {
      const btn = item.querySelector(".copy-sql-btn");
      const orig = btn.innerHTML;
      btn.textContent = "Copied!";
      setTimeout(() => { btn.innerHTML = orig; }, 1500);
    });
  });

  // Optimize
  item.querySelector(".optimize-btn").addEventListener("click", () => {
    openOptimize(query.id, query.label, category);
  });

  return item;
}


// ─────────────────────────────────────────────────────────────────────────────
// Add / Edit / Delete
// ─────────────────────────────────────────────────────────────────────────────

function openEditor(mode, category, queryId = null) {
  const overlay = document.getElementById("editor-modal-overlay");
  const title = document.getElementById("editor-title");
  const labelIn = document.getElementById("editor-label");
  const sqlIn = document.getElementById("editor-sql");
  const saveBtn = document.getElementById("editor-save-btn");
  const errEl = document.getElementById("editor-error");

  errEl.style.display = "none";
  errEl.textContent = "";

  if (mode === "add") {
    title.textContent = `Add Query — ${SECTION_LABELS[category]}`;
    labelIn.value = "";
    sqlIn.value = "";
    saveBtn.textContent = "Add Query";
  } else {
    const q = (QUERIES[category] || []).find(x => x.id === queryId);
    if (!q) return;
    title.textContent = `Edit Query — ${SECTION_LABELS[category]}`;
    labelIn.value = q.label;
    sqlIn.value = q.sql;
    saveBtn.textContent = "Save Changes";
  }

  saveBtn.dataset.mode = mode;
  saveBtn.dataset.category = category;
  saveBtn.dataset.queryId = queryId || "";

  overlay.style.display = "flex";
  document.body.style.overflow = "hidden";
  labelIn.focus();
}

function initEditorModal() {
  document.getElementById("editor-save-btn").addEventListener("click", saveEditor);
  document.getElementById("editor-cancel-btn").addEventListener("click", closeEditorModal);
  document.getElementById("editor-modal-overlay").addEventListener("click", (e) => {
    if (e.target === document.getElementById("editor-modal-overlay")) closeEditorModal();
  });
}

function saveEditor() {
  const btn = document.getElementById("editor-save-btn");
  const mode = btn.dataset.mode;
  const category = btn.dataset.category;
  const queryId = btn.dataset.queryId;
  const label = document.getElementById("editor-label").value.trim();
  const sql = document.getElementById("editor-sql").value.trim();
  const errEl = document.getElementById("editor-error");

  if (!label) { showEditorError("Query name is required."); return; }
  if (!sql) { showEditorError("SQL query cannot be empty."); return; }
  errEl.style.display = "none";

  if (mode === "add") {
    const newId = category.slice(0, 2) + "-" + Date.now();
    QUERIES[category] = QUERIES[category] || [];
    QUERIES[category].push({ id: newId, label, sql });
  } else {
    const list = QUERIES[category] || [];
    const idx = list.findIndex(x => x.id === queryId);
    if (idx !== -1) { list[idx].label = label; list[idx].sql = sql; }
  }

  saveQueries(QUERIES);
  reRenderSection(category);
  closeEditorModal();
}

function showEditorError(msg) {
  const errEl = document.getElementById("editor-error");
  errEl.textContent = msg;
  errEl.style.display = "block";
}

function closeEditorModal() {
  document.getElementById("editor-modal-overlay").style.display = "none";
  document.body.style.overflow = "";
}

function deleteQuery(category, queryId) {
  if (!confirm("Delete this query? This cannot be undone.")) return;
  QUERIES[category] = (QUERIES[category] || []).filter(q => q.id !== queryId);
  saveQueries(QUERIES);
  reRenderSection(category);
}


// ─────────────────────────────────────────────────────────────────────────────
// Optimize Modal
// ─────────────────────────────────────────────────────────────────────────────

function openOptimize(id, label, category) {
  const q = (QUERIES[category] || []).find(x => x.id === id);
  if (!q) return;

  // Show modal in loading state
  document.getElementById("modal-title").textContent = label;
  document.getElementById("modal-loading").style.display = "flex";
  document.getElementById("modal-error").style.display = "none";
  document.getElementById("modal-result").style.display = "none";
  document.getElementById("modal-overlay").style.display = "flex";
  document.body.style.overflow = "hidden";

  callOptimizeAPI(q.sql);
}

async function callOptimizeAPI(sql) {
  const picker = document.getElementById("model-picker");
  const modelOverride = picker ? picker.value : "";
  const selectedLabel = modelOverride && picker
    ? (picker.options[picker.selectedIndex]?.textContent || modelOverride)
    : "default model";

  setLoadingStep(`Sending query to ${selectedLabel}…`);

  try {
    const body = { query: sql };
    if (modelOverride) body.model_override = modelOverride;

    const res = await fetch(`${API_BASE}/api/optimize`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    setLoadingStep("Processing response…");
    const data = await res.json();
    showResult(data);
  } catch (err) {
    showOptimizeError(err.message || String(err));
  }
}

function setLoadingStep(msg) {
  const el = document.getElementById("modal-loading-msg");
  if (el) el.textContent = msg;
}

function showResult(data) {
  document.getElementById("modal-loading").style.display = "none";
  document.getElementById("modal-error").style.display = "none";
  document.getElementById("modal-result").style.display = "flex";
  document.getElementById("optimized-code").textContent = data.optimized_query || "(No optimized query returned)";
  document.getElementById("reasoning-block").textContent = data.reasoning || "(No reasoning returned)";

  // Show which model answered
  const badge = document.getElementById("result-model-badge");
  const modelEl = document.getElementById("result-model-name");
  if (badge && modelEl && data.model_used) {
    modelEl.textContent = data.model_used;
    badge.style.display = "flex";
  } else if (badge) {
    badge.style.display = "none";
  }

  // Trigger validation if we have an optimized query
  if (data.optimized_query) {
    validateQuery(data.optimized_query);
  } else {
    updateValidationStatus("hidden");
  }
}

async function validateQuery(query) {
  updateValidationStatus("checking");

  try {
    const res = await fetch(`${API_BASE}/api/validate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });

    if (!res.ok) throw new Error("Validation check failed");

    const data = await res.json();
    if (data.valid) {
      updateValidationStatus("valid");
    } else {
      updateValidationStatus("invalid", data.error || "Unknown error", data.error_type);
    }
  } catch (err) {
    console.error("Validation error:", err);
    updateValidationStatus("hidden"); // Hide on network error or similar
  }
}

function updateValidationStatus(state, msg, errorType) {
  const container = document.getElementById("validation-status");
  const iconEl = document.getElementById("validation-icon");
  const textEl = document.getElementById("validation-text");

  if (!container || !iconEl || !textEl) return;

  container.className = "validation-status"; // reset classes
  container.style.display = "flex";

  if (state === "hidden") {
    container.style.display = "none";
    return;
  }

  if (state === "checking") {
    container.classList.add("checking");
    textEl.textContent = "Checking syntax...";
    textEl.className = "validation-text";
    iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>`;
  } else if (state === "valid") {
    container.classList.add("valid");
    textEl.textContent = "No error — syntax is valid.";
    textEl.className = "validation-text";
    iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`;
  } else if (state === "invalid") {
    container.classList.add("invalid");
    const causeLabel = errorType === "forbidden"
      ? "Forbidden keyword"
      : "Syntax error";
    textEl.className = "validation-text validation-text-invalid";
    textEl.innerHTML = `<strong>Caused by: ${escHtml(causeLabel)}</strong><br><span class="validation-detail">${escHtml(msg || "Unknown error")}</span>`;
    iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`;
  }
}

function showOptimizeError(msg) {
  document.getElementById("modal-loading").style.display = "none";
  document.getElementById("modal-result").style.display = "none";
  document.getElementById("modal-error").style.display = "flex";
  document.getElementById("modal-error-msg").textContent = msg;
}

function _doClose() {
  document.getElementById("modal-overlay").style.display = "none";
  document.body.style.overflow = "";
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    _doClose();
    closeEditorModal();
  }
});


// ─────────────────────────────────────────────────────────────────────────────
// Copy (result modal)
// ─────────────────────────────────────────────────────────────────────────────

function copyCode(elId) {
  const el = document.getElementById(elId);
  if (!el) return;
  const btn = el.closest(".code-block-wrap").querySelector(".copy-btn");
  navigator.clipboard.writeText(el.textContent).then(() => {
    btn.classList.add("copied");
    const origHTML = btn.innerHTML;
    btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <polyline points="20 6 9 17 4 12"/></svg> Copied!`;
    setTimeout(() => { btn.classList.remove("copied"); btn.innerHTML = origHTML; }, 1800);
  });
}


// ─────────────────────────────────────────────────────────────────────────────
// Utilities
// ─────────────────────────────────────────────────────────────────────────────

function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
