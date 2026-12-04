// Pure helpers shared by app.js and the node tests. No DOM access here.

export const STAGES = [
  ["perception", "Perception", "Reads the text and builds a first problem graph"],
  ["structural_extraction", "Structure", "Roles, dynamics and constraints of the problem"],
  ["structural_dna", "Structural DNA", "Numeric fingerprint of the structure"],
  ["cross_domain_search", "Cross-domain search", "Finds candidate systems in other domains"],
  ["structural_matching", "Matching", "Scores candidates on six structural dimensions"],
  ["mechanism_mapping", "Mechanism mapping", "Maps elements and relations to each analog"],
  ["transformation", "Transformations", "Design concepts transferred from the analogs"],
  ["hypothesis_generation", "Hypotheses", "Testable statements with falsifiers"],
  ["validation", "Validation", "Simulates only with a model fitted to the problem's parameters"],
];

export const TERMINAL = ["done", "failed", "cancelled"];

export const PROVENANCE = {
  source: "From a cited source in the knowledge base",
  computation: "Computed deterministically by the engine",
  user: "Stated or edited by you",
  ai_hypothesis: "Proposed by an AI provider, unverified",
};

export const DISCLAIMER =
  "Everything here is a hypothesis from structural analogy. Nothing is proven, and simulation results are not real-world evidence.";

// Text-only examples. The roller demo, with its labelled parameter records, is served by GET /api/v1/examples from
// data/demo/roller_problem.json so the app and scripts/run_demo.py use the same problem data.
export const EXAMPLES = [
  {
    id: "pump",
    title: "Pump and pipe energy loss",
    text: "A pump moves fluid. The pipe constrains the fluid flow. Friction dissipates energy at the wall. The goal is to minimise energy loss.",
  },
  {
    id: "queue",
    title: "Support queue overload",
    text: "Customers send requests to the support desk. Agents answer requests. The queue holds waiting requests. Demand peaks cause the queue to overflow. The goal is to reduce the number of abandoned requests.",
  },
];

export const UPLOAD_MAX_BYTES = 200 * 1024;
export const UPLOAD_TYPES = [".txt", ".md", ".json"];

/** Check a file chosen for upload. Returns an error string or null. */
export function checkUpload(name, size) {
  const lower = String(name || "").toLowerCase();
  if (!UPLOAD_TYPES.some((t) => lower.endsWith(t))) {
    return "Only .txt, .md and .json files can be read. PDF and images are not interpreted.";
  }
  if (size > UPLOAD_MAX_BYTES) return "That file is larger than 200 KB. Paste the relevant part instead.";
  return null;
}

/** Turn an uploaded file body into problem text. JSON may be {"statement"|"text": "..."} or a plain string. */
export function textFromUpload(name, body) {
  if (!String(name).toLowerCase().endsWith(".json")) return String(body).trim();
  let doc;
  try {
    doc = JSON.parse(body);
  } catch (e) {
    throw new Error("That file is not valid JSON.");
  }
  if (typeof doc === "string") return doc.trim();
  if (doc && typeof doc === "object") {
    for (const k of ["statement", "text", "description", "problem"]) {
      if (typeof doc[k] === "string" && doc[k].trim()) return doc[k].trim();
    }
  }
  throw new Error('JSON files need a "statement" or "text" string field.');
}

/** Message a person can act on, from an HTTP status and parsed error envelope. */
export function errorMessage(status, body) {
  const detail = body && body.error && body.error.message ? body.error.message : "";
  if (status === 0) return "Cannot reach the ISOMORPH server. Is it still running?";
  if (status === 401) return "This server needs an access token.";
  if (status === 404) return detail || "That item no longer exists.";
  if (status === 409) return detail || "That action conflicts with the current state.";
  if (status === 413) return "That input is too large for the server.";
  if (status === 422 || status === 400) return detail || "The input was not accepted.";
  if (status >= 500) return "The server hit an internal error. Check its terminal output.";
  return detail || `Request failed (HTTP ${status}).`;
}

/** Incremental SSE parser. Feed text, get complete events and the unparsed rest. */
export function parseSse(buffer) {
  const events = [];
  const parts = buffer.split("\n\n");
  const rest = parts.pop();
  for (const block of parts) {
    let event = "message";
    let id = null;
    const data = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) continue;
    try {
      events.push({ event, id, data: JSON.parse(data.join("\n")) });
    } catch (e) {
      /* ignore malformed event */
    }
  }
  return { events, rest };
}

export function stageIndex(name) {
  return STAGES.findIndex((s) => s[0] === name);
}

export function stageLabel(name) {
  const i = stageIndex(name);
  return i < 0 ? name : STAGES[i][1];
}

/** Share of stages that are done, 0..1. */
export function progressFraction(stages) {
  if (!stages || !stages.length) return 0;
  return stages.filter((s) => s.status === "done").length / stages.length;
}

export function statusTone(status) {
  return { done: "ok", running: "run", queued: "run", failed: "bad", cancelled: "mute", stale: "warn", pending: "mute" }[status] || "mute";
}

/** Bands for a 0..100 match score. Thresholds are display only and do not change scoring. */
export function scoreBand(score) {
  if (score >= 70) return "strong";
  if (score >= 45) return "moderate";
  if (score >= 25) return "weak";
  return "very weak";
}

export function fmtScore(n, digits = 1) {
  return typeof n === "number" && isFinite(n) ? n.toFixed(digits) : "n/a";
}

export function fmtPercent(n) {
  return typeof n === "number" && isFinite(n) ? Math.round(n * 100) + "%" : "n/a";
}

export function fmtTime(epochSeconds) {
  if (typeof epochSeconds !== "number") return "";
  const d = new Date(epochSeconds * 1000);
  return d.toISOString().replace("T", " ").slice(0, 16) + " UTC";
}

export function relTime(epochSeconds, now = Date.now() / 1000) {
  if (typeof epochSeconds !== "number") return "";
  const s = Math.max(0, now - epochSeconds);
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  return Math.floor(s / 86400) + " d ago";
}

/** Dimension breakdown rows sorted by contribution, with width fractions of the weight. */
export function breakdownRows(components) {
  return Object.entries(components || {})
    .map(([name, c]) => ({
      name,
      score: c.score,
      weight: c.weight,
      contribution: c.contribution,
      explanation: c.explanation || "",
      fill: c.weight ? Math.min(1, Math.max(0, c.contribution / c.weight)) : 0,
    }))
    .sort((a, b) => b.contribution - a.contribution);
}

/** Two column layout for the mapping graph. Returns node and link geometry for an SVG of the given width. */
export function layoutMapping(mapping, width = 640, rowH = 34, pad = 20) {
  const pairs = (mapping && mapping.node_pairs) || [];
  const left = [];
  const right = [];
  for (const [s, t] of pairs) {
    if (!left.includes(s)) left.push(s);
    if (!right.includes(t)) right.push(t);
  }
  const unL = ((mapping && mapping.unmapped_source) || []).filter((x) => !left.includes(x));
  const unR = ((mapping && mapping.unmapped_target) || []).filter((x) => !right.includes(x));
  const L = left.concat(unL);
  const R = right.concat(unR);
  const rows = Math.max(L.length, R.length, 1);
  const lx = pad + 110;
  const rx = width - pad - 110;
  const nodes = [];
  const pos = { L: {}, R: {} };
  L.forEach((id, i) => {
    const y = pad + i * rowH + rowH / 2;
    pos.L[id] = y;
    nodes.push({ id, side: "L", x: lx, y, mapped: i < left.length });
  });
  R.forEach((id, i) => {
    const y = pad + i * rowH + rowH / 2;
    pos.R[id] = y;
    nodes.push({ id, side: "R", x: rx, y, mapped: i < right.length });
  });
  const links = pairs.map(([s, t, score]) => ({ from: s, to: t, score, x1: lx, y1: pos.L[s], x2: rx, y2: pos.R[t] }));
  return { width, height: pad * 2 + rows * rowH, nodes, links };
}

/** Case-insensitive filter over knowledge systems. */
export function filterSystems(items, text, domain) {
  const q = String(text || "").trim().toLowerCase();
  return items.filter(
    (s) => (!domain || s.domain === domain) && (!q || (s.name + " " + s.summary + " " + s.domain).toLowerCase().includes(q))
  );
}

/** Hypotheses with their validation outcome and your decision merged into one list. */
export function mergeHypotheses(validationOutput, generationOutput, annotations) {
  const base = (validationOutput && validationOutput.hypotheses) || (generationOutput && generationOutput.hypotheses) || [];
  const vals = {};
  for (const v of (validationOutput && validationOutput.validations) || []) vals[v.hypothesis_id] = v;
  const notes = annotations || {};
  return base.map((h) => ({
    hypothesis: h,
    validation: vals[h.id] || null,
    decision: (notes[h.id] && notes[h.id].decision) || "none",
    note: (notes[h.id] && notes[h.id].note) || "",
  }));
}

/** Parse the hash route. */
export function parseRoute(hash) {
  const parts = String(hash || "").replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (!parts.length) return { name: "home" };
  if (parts[0] === "new") return { name: "new" };
  if (parts[0] === "atlas") return { name: "atlas", runId: parts[1] || null };
  if (parts[0] === "knowledge") return { name: "knowledge", id: parts[1] || null };
  if (parts[0] === "settings") return { name: "settings" };
  if (parts[0] === "learning") return { name: "learning" };
  if (parts[0] === "run" && parts[1]) return { name: "run", id: parts[1], tab: parts[2] || "progress" };
  return { name: "notfound" };
}

export const LEARNING_LIMITS =
  "Learning is limited to a lexicon overlay (words you corrected to a role) and conditional priors (small nudges that apply only under the recorded conditions). " +
  "A gate on frozen sets rejects any candidate that lowers a metric. The gate cannot detect harm those sets do not cover, " +
  "and a pass on metrics that did not change is not evidence that a change helps.";

/** Rows for the gate before/after table. Delta sign and a text verdict are included so color is never the only signal. */
export function gateRows(metrics) {
  return Object.entries(metrics || {}).map(([name, r]) => ({
    name,
    before: r.before,
    after: r.after,
    delta: r.delta,
    verdict: r.delta < -1e-9 ? "dropped" : r.delta > 1e-9 ? "improved" : "unchanged",
  }));
}

/** Plain words for a version status. */
export function versionStatusText(status) {
  return { active: "active", superseded: "superseded (kept in history)", rejected: "rejected by the gate", rolled_back: "rolled back" }[status] || String(status);
}

/** Entities of a perception output whose role is a guess or unknown, so the user can correct them. */
export function correctableEntities(perceptionOutput) {
  const nodes = (((perceptionOutput || {}).problem || {}).graph || {}).nodes || [];
  return nodes
    .filter((n) => !n.role || (n.attrs && n.attrs.role_source))
    .map((n) => ({ id: n.id, label: n.label, role: n.role || null, source: (n.attrs && n.attrs.role_source) || null }));
}

/** Lower-case a label the way the server does, and say whether it can be learned (1 to 4 alphabetic words). */
export function learnableTerm(label) {
  const t = String(label || "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  return /^[a-z]+( [a-z]+){0,3}$/.test(t) ? t : null;
}

// ---------------------------------------------------------------- parameter records (form helpers)
// Mirrors the server rules in backend/experiments/parameters.py and models.py. The server checks everything again.

export const PARAM_KINDS = ["user_input", "measured", "handbook", "assumption"];
export const PARAM_CONFIDENCES = ["low", "medium", "high"];
export const PARAM_LIMITS = { records: 100, nodes: 30, edges: 60, name: 80, unit: 40, source: 500, notes: 1000, label: 80 };
export const KIND_TEXT = {
  user_input: "Entered by you",
  measured: "Measured (needs a source)",
  handbook: "From a handbook or standard (needs a source)",
  assumption: "Assumption",
};
export const USER_VERIFICATION = "user_supplied_unverified";
const ID_RE = /^[A-Za-z][A-Za-z0-9_-]{0,39}$/;

/** Number from a form string. Returns NaN for empty or non-numeric text (so "12abc" is rejected, not read as 12). */
export function parseNum(s) {
  const t = String(s === undefined || s === null ? "" : s).trim();
  if (!t || !/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(t)) return NaN;
  return Number(t);
}

/** Map name -> {spec, model} from the GET /models items. */
export function specIndex(models) {
  const out = {};
  for (const m of models || []) for (const s of m.parameters || []) out[s.name] = { spec: s, model: m.name };
  return out;
}

function checkNumbers(row, errs, prefix) {
  const v = parseNum(row.nominal), lo = parseNum(row.low), hi = parseNum(row.high);
  for (const [k, x] of [["value", v], ["low", lo], ["high", hi]]) if (!Number.isFinite(x)) errs.push(prefix + k + " must be a number");
  if ([v, lo, hi].every(Number.isFinite) && !(lo <= v && v <= hi)) errs.push(prefix + "needs low <= value <= high");
  return { v, lo, hi };
}

function checkProvenance(row, errs, prefix) {
  if (!PARAM_KINDS.includes(row.kind)) errs.push(prefix + "kind must be one of " + PARAM_KINDS.join(", "));
  if (!PARAM_CONFIDENCES.includes(row.confidence)) errs.push(prefix + "confidence must be low, medium or high");
  if ((row.kind === "measured" || row.kind === "handbook") && !String(row.source || "").trim()) errs.push(prefix + "a " + row.kind + " value needs a source note");
  if (String(row.source || "").length > PARAM_LIMITS.source) errs.push(prefix + "source note is longer than " + PARAM_LIMITS.source + " characters");
}

/** Errors for one record row of the form. `index` comes from specIndex(models). */
export function validateRecordRow(row, index) {
  const errs = [];
  const name = String(row.name || "").trim();
  if (!name) errs.push("name is required");
  if (name.length > PARAM_LIMITS.name) errs.push("name is longer than " + PARAM_LIMITS.name + " characters");
  if (name.includes(":")) errs.push("':' is reserved for network entries");
  const p = name ? name + ": " : "";
  const { v, lo, hi } = checkNumbers(row, errs, p);
  const unit = String(row.unit || "").trim();
  if (unit.length > PARAM_LIMITS.unit) errs.push(p + "unit is longer than " + PARAM_LIMITS.unit + " characters");
  checkProvenance(row, errs, p);
  const hit = (index || {})[name];
  if (hit && [v, lo, hi].every(Number.isFinite)) {
    const s = hit.spec;
    if (s.unit_required && !unit) errs.push(p + "the " + hit.model + " model needs a unit (" + s.unit_hint + ")");
    if (s.fixed && hi > lo) errs.push(p + "this is a simulation setting, give one value (low = value = high)");
    if (s.integer && v !== Math.trunc(v)) errs.push(p + "must be a whole number");
    if (s.minimum !== null && s.minimum !== undefined && (lo < s.minimum || (!s.min_inclusive && lo === s.minimum)))
      errs.push(p + "low end must be " + (s.min_inclusive ? "at least " : "above ") + s.minimum);
    if (s.maximum !== null && s.maximum !== undefined && (hi > s.maximum || (!s.max_inclusive && hi === s.maximum)))
      errs.push(p + "high end must be " + (s.max_inclusive ? "at most " : "below ") + s.maximum);
    if (s.nonzero && !(lo > 0 || hi < 0)) errs.push(p + "the range must not include zero (the sign must be known)");
  }
  return errs;
}

/** Errors for the network table (null network is fine: the flow model then reports what it needs). */
export function validateNetwork(net) {
  if (!net) return [];
  const errs = [];
  if (!String(net.unit || "").trim()) errs.push("network: the flow unit is required (for example ML/day)");
  const nodes = net.nodes || [], edges = net.edges || [];
  if (nodes.length > PARAM_LIMITS.nodes) errs.push("network: at most " + PARAM_LIMITS.nodes + " nodes");
  if (edges.length > PARAM_LIMITS.edges) errs.push("network: at most " + PARAM_LIMITS.edges + " edges");
  const ids = new Set();
  for (const n of nodes) {
    const p = "node " + (n.id || "?") + ": ";
    if (!ID_RE.test(String(n.id || ""))) errs.push(p + "id must start with a letter and use letters, digits, - or _");
    if (ids.has(n.id)) errs.push(p + "duplicate id");
    ids.add(n.id);
    if (!["source", "sink", "junction"].includes(n.type)) errs.push(p + "type must be source, sink or junction");
    if (n.type !== "junction") {
      const { lo } = checkNumbers(n, errs, p);
      if (Number.isFinite(lo) && lo < 0) errs.push(p + "supply or demand cannot be negative");
      checkProvenance(n, errs, p);
    }
  }
  const eids = new Set();
  for (const e of edges) {
    const p = "edge " + (e.id || "?") + ": ";
    if (!ID_RE.test(String(e.id || ""))) errs.push(p + "id must start with a letter and use letters, digits, - or _");
    if (eids.has(e.id)) errs.push(p + "duplicate id");
    eids.add(e.id);
    if (!ids.has(e.from) || !ids.has(e.to)) errs.push(p + "from and to must be node ids");
    if (e.from === e.to) errs.push(p + "must join two different nodes");
    const { lo } = checkNumbers(e, errs, p);
    if (Number.isFinite(lo) && lo <= 0) errs.push(p + "capacity must be above 0");
    checkProvenance(e, errs, p);
  }
  return errs;
}

function recFields(row) {
  const out = { nominal: parseNum(row.nominal), low: parseNum(row.low), high: parseNum(row.high), kind: row.kind,
    confidence: row.confidence, source: String(row.source || "").trim(), notes: String(row.notes || "").trim(),
    verification: row.verification || USER_VERIFICATION };
  out.range_basis = row.range_basis || (out.high > out.low ? "analyst_judgment" : "none");
  if (out.high <= out.low) out.range_basis = "none";
  return out;
}

/** The API `parameters` object from form state {rows, network, categorical, note}. */
export function formToParameters(state) {
  const p = { records: (state.rows || []).map((r) => Object.assign({ name: String(r.name).trim(), unit: String(r.unit || "").trim() }, recFields(r))) };
  if (state.categorical && Object.keys(state.categorical).length) p.categorical = state.categorical;
  const net = state.network;
  if (net && ((net.nodes || []).length || (net.edges || []).length)) {
    p.network = {
      unit: String(net.unit || "").trim(),
      nodes: net.nodes.map((n) => n.type === "junction" ? { id: n.id, label: n.label || "", type: n.type }
        : Object.assign({ id: n.id, label: n.label || "", type: n.type }, recFields(n))),
      edges: net.edges.map((e) => Object.assign({ id: e.id, from: e.from, to: e.to, bidirectional: !!e.bidirectional, proposed: !!e.proposed }, recFields(e))),
    };
  }
  if (state.note) p.note = state.note;
  return p;
}

const str = (x) => (x === undefined || x === null ? "" : String(x));
function rowFrom(r) {
  return { nominal: str(r.nominal), low: str(r.low), high: str(r.high), kind: r.kind || "user_input", confidence: r.confidence || "low",
    source: r.source || "", notes: r.notes || "", verification: r.verification || USER_VERIFICATION, range_basis: r.range_basis || "" };
}

/** Form state from an API `parameters` object (inverse of formToParameters). */
export function parametersToForm(p) {
  p = p || {};
  const net = p.network ? {
    unit: p.network.unit || "",
    nodes: (p.network.nodes || []).map((n) => Object.assign(rowFrom(n), { id: n.id, label: n.label || "", type: n.type })),
    edges: (p.network.edges || []).map((e) => Object.assign(rowFrom(e), { id: e.id, from: e.from, to: e.to, bidirectional: !!e.bidirectional, proposed: !!e.proposed })),
  } : null;
  return { rows: (p.records || []).map((r) => Object.assign(rowFrom(r), { name: r.name, unit: r.unit || "" })), network: net,
    categorical: p.categorical || null, note: p.note || "" };
}

/** Every parameter that would make a 'No fitted model' hypothesis testable: [{hypothesis_id, model, model_name, missing:[...], problems:[...], network}] */
export function missingParameters(validationOutput) {
  const out = [];
  for (const v of (validationOutput && validationOutput.validations) || []) {
    const req = (v.evidence || {}).requirements;
    if (!req) continue;
    for (const c of req.covering_models || []) {
      out.push({ hypothesis_id: v.hypothesis_id, model: c.model, model_name: c.model_name, missing: c.missing_records || [],
        problems: c.unit_problems || [], network: (c.structured_inputs || []).includes("network") && (c.missing || []).some((m) => m.startsWith("network")),
        missing_text: c.missing || [] });
    }
  }
  return out;
}

/** Add empty rows for `needs` (from missingParameters) that the form does not have yet. Returns the names added. */
export function addMissingRows(form, needs) {
  const have = new Set((form.rows || []).map((r) => String(r.name).trim()));
  const added = [];
  for (const m of needs || []) {
    if (have.has(m.name)) continue;
    // values and units stay empty: they must come from the user, the example unit is only shown as a placeholder
    form.rows.push(Object.assign(rowFrom({}), { name: m.name, unit: "", hint: m.unit_hint, label: m.label, example_unit: m.example_unit }));
    have.add(m.name);
    added.push(m.name);
  }
  return added;
}

/** Short provenance text for a record: kind, confidence and where it came from. */
export function provenanceText(r) {
  const kind = KIND_TEXT[r.kind] || r.kind || "unlabelled";
  return kind + ", " + (r.confidence || "?") + " confidence" + (r.source ? ". Source: " + r.source : "");
}

// ---------------------------------------------------------------- design system data helpers (phase 13)

/** The 12 knowledge-base domains: short label shown next to every domain colour, so colour is never the only cue.
 * The colours themselves live in styles.css (--d-<id>), the only place they are defined. */
export const DOMAINS = {
  biology: ["BIO", "Biology"], physics: ["PHY", "Physics"], mechanical_engineering: ["MECH", "Mechanical engineering"],
  mathematics: ["MATH", "Mathematics"], chemistry: ["CHEM", "Chemistry"], architecture: ["ARCH", "Architecture"],
  economics: ["ECON", "Economics"], ecology: ["ECOL", "Ecology"], transportation: ["TRAN", "Transportation"],
  energy_systems: ["ENRG", "Energy systems"], computer_science: ["CS", "Computer science"], logistics: ["LOG", "Logistics"],
};

/** {id, abbr, name, cls} for a domain id. Unknown or missing domains get a neutral class and their id as the name. */
export function domainInfo(id) {
  const d = DOMAINS[id];
  if (!d) return { id: id || "", abbr: id ? String(id).slice(0, 4).toUpperCase() : "?", name: id ? String(id).replace(/_/g, " ") : "unknown domain", cls: "d-none" };
  return { id, abbr: d[0], name: d[1], cls: "d-" + id };
}

/** Glyph features from a structural_dna fingerprint, the same slices the server's overview.glyph_features takes. */
export function glyphFromFingerprint(fp, metrics, schema) {
  if (!fp || !Array.isArray(fp.topological) || fp.topological.length !== 12 || !schema) return null;
  const pick = (names, vec) => names.filter((_, i) => vec && vec[i]);
  const roles = {};
  schema.roles.forEach((r, i) => { const x = (fp.functional || [])[i]; if (x) roles[r] = x; });
  const m = metrics || {};
  return { version: fp.schema_version, topological: fp.topological.slice(), dynamics: pick(schema.dynamics, fp.dynamic),
    constraints: pick(schema.constraints, fp.constraint), roles, nodes: m.node_count ?? null, edges: m.edge_count ?? null,
    cycles: m.cycle_count ?? null, hash: String(fp.hash || "").slice(0, 12) };
}

/** Geometry of the fingerprint glyph in a size x size box.
 * Shape: 12 spokes, one per topological feature in schema order, radius = feature value (0..1).
 * Ring: one mark per dynamics tag then per constraint tag, at fixed angles, present = filled. */
export function glyphGeometry(glyph, schema, size = 64) {
  const c = size / 2, R = size / 2 - 1, ring = R - 3, r0 = R * 0.12, rMax = ring - 6;
  const topo = glyph.topological;
  const pts = topo.map((v, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / topo.length;
    const r = r0 + Math.max(0, Math.min(1, v)) * (rMax - r0);
    return [c + r * Math.cos(a), c + r * Math.sin(a)];
  });
  const tags = schema.dynamics.map((t) => ["dynamic", t]).concat(schema.constraints.map((t) => ["constraint", t]));
  const have = new Set(glyph.dynamics.map((t) => "dynamic:" + t).concat(glyph.constraints.map((t) => "constraint:" + t)));
  const marks = tags.map(([kind, t], i) => {
    const a = -Math.PI / 2 + ((i + 0.5) * 2 * Math.PI) / tags.length;
    return { kind, tag: t, present: have.has(kind + ":" + t), x: c + ring * Math.cos(a), y: c + ring * Math.sin(a), angle: a };
  });
  const spokes = topo.map((_, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / topo.length;
    return [c + r0 * Math.cos(a), c + r0 * Math.sin(a), c + rMax * Math.cos(a), c + rMax * Math.sin(a)];
  });
  return { size, c, ring, rMax, points: pts, spokes, marks };
}

/** Plain-words description of a glyph for its aria-label. */
export function glyphText(glyph) {
  const parts = [];
  if (glyph.nodes !== null && glyph.nodes !== undefined) parts.push(glyph.nodes + " elements, " + glyph.edges + " relationships" + (glyph.cycles ? ", " + glyph.cycles + " cycles" : ""));
  parts.push(glyph.dynamics.length ? "dynamics: " + glyph.dynamics.join(", ").replace(/_/g, " ") : "no dynamics tags");
  parts.push(glyph.constraints.length ? "constraints: " + glyph.constraints.join(", ").replace(/_/g, " ") : "no constraint tags");
  return "Structural fingerprint. " + parts.join("; ") + ".";
}

/** Order nodes by a breadth-first walk from the nodes nothing points to, so connected elements sit close together. */
function walkOrder(graph) {
  const nodes = (graph.nodes || []).map((n) => n.id);
  const adj = {}, indeg = {};
  for (const n of nodes) { adj[n] = []; indeg[n] = 0; }
  for (const e of graph.edges || []) {
    if (!(e.source in adj) || !(e.target in adj)) continue;
    adj[e.source].push(e.target); adj[e.target].push(e.source); indeg[e.target]++;
  }
  const seen = new Set(), out = [];
  const starts = nodes.filter((n) => !indeg[n]).concat(nodes);
  for (const s of starts) {
    if (seen.has(s)) continue;
    const q = [s]; seen.add(s);
    while (q.length) { const x = q.shift(); out.push(x); for (const y of adj[x]) if (!seen.has(y)) { seen.add(y); q.push(y); } }
  }
  return out;
}

/** Side-by-side isomorphism layout.
 * Each mapped pair shares a row (problem element left, analog element right, joined by a link whose width is the pair
 * score). Unmapped elements follow on their own side. Relationships inside each structure are arcs on the outer side.
 * Edge status: preserved / modified (from mapping.edge_pairs) or lost / unmatched. */
export function layoutIsomorphism(problem, analog, mapping, opts = {}) {
  const rowH = opts.rowH || 30, pill = opts.pill || 168, gap = opts.gap || 150, arc = opts.arc || 64, pad = 10;
  const mp = mapping || {};
  const pairs = (mp.node_pairs || []).filter(([s, t]) => (problem.nodes || []).some((n) => n.id === s) && (analog.nodes || []).some((n) => n.id === t));
  const order = walkOrder(problem);
  const rank = Object.fromEntries(order.map((id, i) => [id, i]));
  pairs.sort((a, b) => (rank[a[0]] ?? 1e9) - (rank[b[0]] ?? 1e9));
  const leftIds = pairs.map((p) => p[0]), rightIds = pairs.map((p) => p[1]);
  for (const id of order) if (!leftIds.includes(id)) leftIds.push(id);
  for (const id of walkOrder(analog)) if (!rightIds.includes(id)) rightIds.push(id);
  let hiddenL = 0, hiddenR = 0;
  if (opts.maxUnmapped !== undefined) {
    const keep = pairs.length + opts.maxUnmapped;
    hiddenL = Math.max(0, leftIds.length - keep); hiddenR = Math.max(0, rightIds.length - keep);
    leftIds.length = Math.min(leftIds.length, keep); rightIds.length = Math.min(rightIds.length, keep);
  }
  const lx = pad + arc, rx = lx + pill + gap;
  const width = opts.single ? lx + pill + pad : rx + pill + arc + pad;
  const rows = Math.max(leftIds.length, rightIds.length, 1);
  const height = pad * 2 + rows * rowH;
  const y = (i) => pad + i * rowH + rowH / 2;
  const lab = (g) => Object.fromEntries((g.nodes || []).map((n) => [n.id, n]));
  const L = lab(problem), R = lab(analog);
  const nPairs = pairs.length;
  const nodes = leftIds.map((id, i) => ({ side: "L", id, label: (L[id] && L[id].label) || id, role: L[id] && L[id].role, x: lx, y: y(i), w: pill, mapped: i < nPairs }))
    .concat(rightIds.map((id, i) => ({ side: "R", id, label: (R[id] && R[id].label) || id, role: R[id] && R[id].role, x: rx, y: y(i), w: pill, mapped: i < nPairs })));
  const links = pairs.map(([s, t, score], i) => ({ from: s, to: t, score: Number(score) || 0, x1: lx + pill, x2: rx, y: y(i) }));
  const status = {}, tstatus = {};
  for (const ep of mp.edge_pairs || []) { status[ep.source_edge] = ep.status; tstatus[ep.target_edge] = ep.status; }
  const rowOf = (ids) => Object.fromEntries(ids.map((id, i) => [id, i]));
  const lr = rowOf(leftIds), rr = rowOf(rightIds);
  const arcs = [];
  const addArcs = (g, rowmap, side, st, missing) => {
    for (const e of g.edges || []) {
      const a = rowmap[e.source], b = rowmap[e.target];
      if (a === undefined || b === undefined || a === b) continue;
      const x = side === "L" ? lx : rx + pill;
      const bulge = Math.min(arc - 6, 10 + Math.abs(a - b) * 9) * (side === "L" ? -1 : 1);
      arcs.push({ side, id: e.id, relation: e.relation, source: e.source, target: e.target, status: st[e.id] || missing,
        d: `M${x},${y(a)} C${x + bulge},${y(a)} ${x + bulge},${y(b)} ${x},${y(b)}` });
    }
  };
  addArcs(problem, lr, "L", status, opts.single ? "plain" : "lost");
  addArcs(analog, rr, "R", tstatus, "unmatched");
  const preserved = (mp.edge_pairs || []).filter((e) => e.status === "preserved").length;
  return { width, height, nodes, links, arcs, pairs: nPairs, preserved, problemEdges: (problem.edges || []).length, hiddenL, hiddenR };
}

/** Axis-aligned box intersection with an optional margin. Boxes are {x, y, w, h}. */
export function boxesOverlap(a, b, margin = 0) {
  return a.x < b.x + b.w + margin && b.x < a.x + a.w + margin && a.y < b.y + b.h + margin && b.y < a.y + a.h + margin;
}

/** Greedy label placement. `fixed` boxes cannot move (nodes, already placed labels); each label offers candidate
 * boxes in order of preference and takes the first that overlaps nothing placed so far (or its least-overlapping one). */
export function placeLabels(fixed, labels, margin = 2, bounds = null) {
  const placed = fixed.slice();
  const outside = (c) => bounds && (c.x < 0 || c.y < 0 || c.x + c.w > bounds.w || c.y + c.h > bounds.h);
  const area = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return labels.map((lab) => {
    let best = null, bestCost = Infinity;
    for (const c of lab.candidates) {
      const cost = placed.filter((p) => boxesOverlap(c, p, margin)).reduce((s, p) => s + area(c, p) + 1, 0) + (outside(c) ? 1e6 : 0);
      if (cost === 0) { best = c; bestCost = 0; break; }
      if (cost < bestCost) { best = c; bestCost = cost; }
    }
    placed.push(best);
    return Object.assign({}, best, { id: lab.id, clean: bestCost === 0 });
  });
}

/** Split record fields into values every record shares and fields that vary, so a table can state shared text once. */
export function groupShared(records, keys) {
  const shared = {}, varying = [];
  for (const k of keys) {
    const vals = new Set((records || []).map((r) => (r[k] === undefined || r[k] === null ? "" : String(r[k]))));
    if ((records || []).length > 1 && vals.size === 1) shared[k] = [...vals][0];
    else varying.push(k);
  }
  return { shared, varying };
}

/** Short note for a domain detection that is not confident or was set by hand; null when the detection is confident. */
export function domainNoteText(d) {
  if (!d) return null;
  if (d.forced) return "set by the run configuration";
  if (!d.low_confidence) return null;
  if (!d.domain || d.domain === "unknown") return "domain not determined";
  const alts = ((d.also_plausible && d.also_plausible.length) ? d.also_plausible : (d.runner_up ? [d.runner_up] : [])).map((x) => domainInfo(x).name);
  return "low confidence" + (alts.length ? ", also plausible: " + alts.join(", ") : "");
}

/** Eyebrow, note and tone for the home page's featured panel, from overview.featured.selection. */
export function featuredHeading(f) {
  const sel = (f && f.selection) || { kind: "latest" };
  if (sel.kind === "latest_weak_older_shown") return { eyebrow: "Latest meaningful finding", note: sel.reason || "", tone: "warn" };
  if (sel.kind === "latest_weak") return { eyebrow: "Latest finding (weak match)", note: sel.reason || "", tone: "warn" };
  return { eyebrow: "Latest finding", note: null, tone: "" };
}

/** One line per perception decision (a candidate element that was dropped or merged), for the Progress tab. */
export function decisionRows(perception) {
  return ((perception && perception.entity_decisions) || []).map((d) => ({
    candidate: d.candidate, action: d.action, rule: String(d.rule || "").replace(/_/g, " "),
    text: d.action === "merged" ? "merged into '" + d.into + "'" : "dropped", reason: d.reason,
  }));
}

/** Main finding of a run as text segments ([text, bold?]), built only from stored outputs. */
export function findingSegments(s) {
  const seg = [];
  const top = s.top_match;
  if (top) {
    seg.push(["Closest analog: ", false], [top.system_name, true], [" (" + domainInfo(top.domain).name + "), ", false],
      [fmtScore(top.score) + " of 100", true], [", a " + scoreBand(top.score) + " structural match. ", false]);
  } else if (s.status === "done") {
    seg.push(["No analog passed the structural filters. ", false]);
  } else {
    seg.push(["Matching has not finished (" + (s.stages_done || 0) + " of " + (s.stages_total || 9) + " stages done). ", false]);
  }
  const o = s.outcomes;
  if (o) {
    const n = o.supported + o.refuted + o.inconclusive + o.untested;
    if (!n) seg.push(["No hypotheses were generated.", false]);
    else {
      const parts = [[o.supported, "supported in simulation"], [o.refuted, "refuted"], [o.inconclusive, "inconclusive"], [o.untested, "untested"]].filter((p) => p[0]);
      seg.push(["Of " + n + " hypotheses, ", false]);
      parts.forEach(([k, t], i) => seg.push([String(k), true], [" " + t + (i < parts.length - 2 ? ", " : i === parts.length - 2 ? " and " : "."), false]));
    }
  } else if (top) {
    seg.push(["Validation has not finished.", false]);
  }
  return seg;
}

/** WCAG relative luminance contrast ratio of two #rrggbb colours. */
export function contrastRatio(a, b) {
  const lum = (hex) => {
    const v = String(hex).replace("#", "");
    const ch = [0, 2, 4].map((i) => parseInt(v.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  };
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** Short stage labels for the compact stage rail. */
export const STAGE_SHORT = {
  perception: "Read", structural_extraction: "Structure", structural_dna: "DNA", cross_domain_search: "Search",
  structural_matching: "Match", mechanism_mapping: "Map", transformation: "Transfer", hypothesis_generation: "Hypothesise", validation: "Validate",
};

/** 3D Euler rotation + perspective projection for the Structural DNA Atlas. */
export function project3d(xyz, yaw = 0.55, pitch = 0.35, zoom = 1.0, width = 840, height = 520) {
  const [x0, y0, z0] = [Number(xyz[0]) || 0, Number(xyz[1]) || 0, Number(xyz[2]) || 0];
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const x1 = cy * x0 + sy * z0;
  const z1 = -sy * x0 + cy * z0;
  const y2 = cp * y0 - sp * z1;
  const z2 = sp * y0 + cp * z1;
  const fov = 9.0;
  const scale = (fov / Math.max(1.2, fov - z2)) * Math.max(0.35, zoom);
  const pxScale = Math.min(width, height) * 0.095;
  return {
    sx: width * 0.5 + x1 * scale * pxScale,
    sy: height * 0.5 - y2 * scale * pxScale,
    z: z2,
    scale,
  };
}

/** Filter Atlas 3D items by domain id and free-text query. */
export function filterAtlasItems(items, domain = "", query = "") {
  const q = String(query || "").trim().toLowerCase();
  const d = String(domain || "").trim();
  return (items || []).filter((item) => {
    if (d && item.domain !== d) return false;
    if (!q) return true;
    const hay = [item.name, item.domain, item.summary, ...(item.dynamics || []), ...(item.behaviours || [])].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

/** Build a Structural Transplant plan: find unmapped analog mechanism nodes connected to mapped anchors and graft them. */
export function buildTransplantPlan(problem, analog, mapping) {
  const mp = mapping || {};
  const pNodes = Object.fromEntries((problem.nodes || []).map((n) => [n.id, n]));
  const aNodes = Object.fromEntries((analog.nodes || []).map((n) => [n.id, n]));
  const p2a = {}, a2p = {};
  for (const [s, t] of mp.node_pairs || []) {
    if (pNodes[s] && aNodes[t] && !(s in p2a) && !(t in a2p)) {
      p2a[s] = t;
      a2p[t] = s;
    }
  }
  const preservedTargets = new Set((mp.edge_pairs || []).filter((e) => e.status === "preserved").map((e) => e.target_edge));
  const mechOrder = { controller: 0, regulator: 1, switch: 2, sensor: 3, buffer: 4, actuator: 5 };
  const candidateAnchors = {};
  for (const e of analog.edges || []) {
    const sMapped = e.source in a2p, tMapped = e.target in a2p;
    if (sMapped && !tMapped && aNodes[e.target]) {
      (candidateAnchors[e.target] = candidateAnchors[e.target] || []).push(a2p[e.source]);
    } else if (!sMapped && tMapped && aNodes[e.source]) {
      (candidateAnchors[e.source] = candidateAnchors[e.source] || []).push(a2p[e.target]);
    }
  }
  const graftIds = Object.keys(candidateAnchors).sort((a, b) => {
    const ra = mechOrder[aNodes[a].role] ?? 9, rb = mechOrder[aNodes[b].role] ?? 9;
    return ra !== rb ? ra - rb : a.localeCompare(b);
  }).slice(0, 5);
  const graftSet = new Set(graftIds);
  const graftedNodes = graftIds.map((aid) => ({
    id: "graft:" + aid,
    analogId: aid,
    label: aNodes[aid].label,
    role: aNodes[aid].role,
    anchorId: candidateAnchors[aid][0],
    grafted: true,
  }));
  const graftedEdges = [];
  for (const e of analog.edges || []) {
    if (preservedTargets.has(e.id)) continue;
    const sOk = (e.source in a2p) || graftSet.has(e.source);
    const tOk = (e.target in a2p) || graftSet.has(e.target);
    if (!sOk || !tOk) continue;
    const isDirectAnchorBridge = (e.source in a2p) && (e.target in a2p);
    if (!graftSet.has(e.source) && !graftSet.has(e.target) && !isDirectAnchorBridge) continue;
    const src = (e.source in a2p) ? a2p[e.source] : ("graft:" + e.source);
    const dst = (e.target in a2p) ? a2p[e.target] : ("graft:" + e.target);
    if (src === dst) continue;
    graftedEdges.push({
      id: "graft-e:" + e.id,
      source: src,
      target: dst,
      relation: e.relation || "couples_to",
      grafted: true,
      reanchored: isDirectAnchorBridge,
    });
  }
  return { graftedNodes, graftedEdges, mappedAnchors: p2a, totalAdded: graftedNodes.length + graftedEdges.length };
}

/** Deterministic SVG geometry for Structural Transplant mode. */
export function layoutTransplant(problem, analog, mapping, opts = {}) {
  const width = opts.width || 660, rowH = opts.rowH || 34, pill = opts.pill || 185, pad = 16;
  const plan = buildTransplantPlan(problem, analog, mapping);
  const baseNodes = walkOrder(problem).map((id) => (problem.nodes || []).find((n) => n.id === id)).filter(Boolean);
  const leftX = pad + 72, rightX = width - pad - pill - 48;
  const rows = [];
  const pos = {};
  let r = 0;
  for (const pn of baseNodes) {
    const y = pad + r * rowH + rowH / 2;
    rows.push({ id: pn.id, label: pn.label, role: pn.role, side: "P", x: leftX, y, w: pill, mapped: pn.id in plan.mappedAnchors, grafted: false });
    pos[pn.id] = { x: leftX, y, w: pill, side: "P" };
    const attached = plan.graftedNodes.filter((g) => g.anchorId === pn.id);
    for (const gn of attached) {
      const gy = y + attached.indexOf(gn) * rowH;
      rows.push({ id: gn.id, label: gn.label, role: gn.role, side: "G", x: rightX, y: gy, w: pill, mapped: false, grafted: true, anchorId: gn.anchorId });
      pos[gn.id] = { x: rightX, y: gy, w: pill, side: "G" };
    }
    r += Math.max(1, attached.length);
  }
  // Place any unattached grafted nodes cleanly on the right column
  for (const gn of plan.graftedNodes) {
    if (pos[gn.id]) continue;
    const y = pad + r * rowH + rowH / 2;
    rows.push({ id: gn.id, label: gn.label, role: gn.role, side: "G", x: rightX, y, w: pill, mapped: false, grafted: true, anchorId: gn.anchorId });
    pos[gn.id] = { x: rightX, y, w: pill, side: "G" };
    r += 1;
  }
  const height = Math.max(120, pad * 2 + r * rowH);
  const arcs = [];
  for (const e of problem.edges || []) {
    const a = pos[e.source], b = pos[e.target];
    if (!a || !b || e.source === e.target) continue;
    const bulge = Math.min(64, 14 + Math.abs(a.y - b.y) * 0.25);
    arcs.push({ id: e.id, source: e.source, target: e.target, relation: e.relation, grafted: false,
      d: `M${a.x},${a.y} C${a.x - bulge},${a.y} ${b.x - bulge},${b.y} ${b.x},${b.y}` });
  }
  for (const e of plan.graftedEdges) {
    const a = pos[e.source], b = pos[e.target];
    if (!a || !b) continue;
    if (a.side === b.side) {
      const bulge = 28 + Math.abs(a.y - b.y) * 0.25;
      const sx = a.side === "P" ? a.x + a.w : a.x + b.w;
      arcs.push({ id: e.id, source: e.source, target: e.target, relation: e.relation, grafted: true,
        d: `M${sx},${a.y} C${sx + bulge},${a.y} ${sx + bulge},${b.y} ${sx},${b.y}` });
    } else {
      const sx = a.side === "P" ? a.x + a.w : a.x;
      const tx = b.side === "P" ? b.x + b.w : b.x;
      const mx = (sx + tx) / 2;
      arcs.push({ id: e.id, source: e.source, target: e.target, relation: e.relation, grafted: true,
        d: `M${sx},${a.y} C${mx},${a.y} ${mx},${b.y} ${tx},${b.y}` });
    }
  }
  return { width, height, nodes: rows, arcs, plan };
}

/** Project a calibrated 3D equatorial reference manifold (concentric rings + radial spokes) behind Atlas points. */
export function manifoldGrid3d(yaw = 0.55, pitch = 0.35, zoom = 1.0, width = 840, height = 520) {
  const yPlane = -1.35;
  const rings = [1.5, 2.75].map((radius) => {
    const pts = [];
    for (let i = 0; i <= 48; i++) {
      const th = (i / 48) * Math.PI * 2;
      const p = project3d([Math.cos(th) * radius, yPlane, Math.sin(th) * radius], yaw, pitch, zoom, width, height);
      pts.push(p.sx.toFixed(1) + "," + p.sy.toFixed(1));
    }
    return pts.join(" ");
  });
  const spokes = [];
  for (let i = 0; i < 6; i++) {
    const th = (i / 6) * Math.PI;
    const a = project3d([Math.cos(th) * 2.75, yPlane, Math.sin(th) * 2.75], yaw, pitch, zoom, width, height);
    const b = project3d([-Math.cos(th) * 2.75, yPlane, -Math.sin(th) * 2.75], yaw, pitch, zoom, width, height);
    spokes.push({ x1: a.sx, y1: a.sy, x2: b.sx, y2: b.sy });
  }
  return { rings, spokes };
}

/** SVG polyline and delta-area geometry for computed baseline-vs-proposed simulation trajectories. */
export function layoutTrajectoryChart(traj, width = 560, height = 210) {
  if (!traj || !Array.isArray(traj.x) || !traj.x.length) return null;
  const pad = { l: 56, r: 20, t: 20, b: 34 };
  const pw = width - pad.l - pad.r, ph = height - pad.t - pad.b;
  const xs = traj.x.map(Number), yb = (traj.baseline || []).map(Number), yp = (traj.proposed || []).map(Number);
  const allY = yb.concat(yp).concat(traj.reference && Number.isFinite(Number(traj.reference.value)) ? [Number(traj.reference.value)] : []).filter(Number.isFinite);
  if (!allY.length) return null;
  let yMin = Math.min(...allY), yMax = Math.max(...allY);
  if (Math.abs(yMax - yMin) < 1e-9) { yMin -= 1; yMax += 1; }
  const ySpan = yMax - yMin;
  yMin = yMin >= 0 ? Math.max(0, yMin - ySpan * 0.06) : (yMin - ySpan * 0.08);
  yMax += ySpan * 0.08;
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const xSpan = Math.abs(xMax - xMin) < 1e-9 ? 1 : (xMax - xMin);
  const sx = (v) => pad.l + ((v - xMin) / xSpan) * pw;
  const sy = (v) => pad.t + ph - ((v - yMin) / (yMax - yMin)) * ph;
  const toPts = (ys) => xs.map((xv, i) => sx(xv).toFixed(1) + "," + sy(ys[i] ?? 0).toFixed(1)).join(" ");
  const bandTop = xs.map((xv, i) => sx(xv).toFixed(1) + "," + sy(yp[i] ?? 0).toFixed(1));
  const bandBot = xs.slice().reverse().map((xv, i) => {
    const val = yb[xs.length - 1 - i] ?? 0;
    return sx(xv).toFixed(1) + "," + sy(val).toFixed(1);
  });
  const deltaBandPath = bandTop.length ? ("M" + bandTop.join(" L") + " L" + bandBot.join(" L") + " Z") : "";
  const floorY = (pad.t + ph).toFixed(1);
  const propAreaPath = bandTop.length
    ? ("M" + bandTop[0].split(",")[0] + "," + floorY + " L" + bandTop.join(" L") + " L" + bandTop[bandTop.length - 1].split(",")[0] + "," + floorY + " Z")
    : "";
  const lastBVal = yb[yb.length - 1], lastPVal = yp[yp.length - 1];
  const pctDelta = Math.abs(lastBVal) > 1e-9 ? ((lastPVal - lastBVal) / Math.abs(lastBVal)) * 100 : 0;
  const yTicks = [0, 0.5, 1].map((t) => {
    const val = yMin + t * (yMax - yMin);
    return { y: sy(val), label: Math.abs(val) >= 100 ? val.toFixed(0) : Math.abs(val) >= 1 ? val.toFixed(2) : val.toFixed(3) };
  });
  const xTicks = [0, 0.5, 1].map((t) => {
    const val = xMin + t * xSpan;
    return { x: sx(val), label: Math.abs(val) >= 100 ? val.toFixed(0) : val.toFixed(1) };
  });
  return {
    width, height, pad, pw, ph,
    basePts: toPts(yb), propPts: toPts(yp), deltaBandPath, propAreaPath, pctDelta,
    refY: traj.reference && Number.isFinite(Number(traj.reference.value)) ? sy(Number(traj.reference.value)) : null,
    refLabel: traj.reference ? traj.reference.label : "",
    yTicks, xTicks,
    lastB: { x: sx(xs[xs.length - 1]), y: sy(lastBVal), v: lastBVal },
    lastP: { x: sx(xs[xs.length - 1]), y: sy(lastPVal), v: lastPVal },
  };
}

/** Build bounded What-If slider specs from a fitted model definition and supplied records. */
export function extractSliderSpecs(modelDef, records) {
  if (!modelDef || !Array.isArray(records) || !records.length) return [];
  const specs = Object.fromEntries((modelDef.parameters || []).map((p) => [p.name, p]));
  const out = [];
  for (const r of records) {
    const sp = specs[r.name];
    if (!sp || sp.fixed) continue;
    const v = Number(r.nominal);
    if (!Number.isFinite(v)) continue;
    let lo = r.low < r.high ? Number(r.low) : (v > 0 ? v * 0.5 : v - 1);
    let hi = r.low < r.high ? Number(r.high) : (v > 0 ? v * 1.6 : v + 1);
    // Widen slightly for interactive exploration while strictly respecting hard model bounds
    const span = Math.max(Math.abs(v) * 0.4, (hi - lo) * 1.5, sp.integer ? 2 : 0.2);
    lo = Math.min(lo, v - span * 0.5);
    hi = Math.max(hi, v + span * 0.5);
    if (sp.min_val !== null && sp.min_val !== undefined) {
      const m = Number(sp.min_val) + (sp.min_inc ? 0 : (sp.integer ? 1 : Math.max(1e-4, Math.abs(v) * 0.05 || 0.05)));
      lo = Math.max(lo, m);
    }
    if (sp.max_val !== null && sp.max_val !== undefined) {
      const m = Number(sp.max_val) - (sp.max_inc ? 0 : (sp.integer ? 1 : Math.max(1e-4, Math.abs(v) * 0.05 || 0.05)));
      hi = Math.min(hi, m);
    }
    if (!(hi > lo)) hi = lo + (sp.integer ? 1 : Math.max(0.1, Math.abs(lo) * 0.25));
    const step = sp.integer ? 1 : Number(((hi - lo) / 40).toPrecision(2));
    out.push({
      name: r.name, label: sp.label || r.name.replace(/_/g, " "),
      unit: r.unit || sp.example_unit || "",
      min: Number(lo.toFixed(4)), max: Number(hi.toFixed(4)),
      step: sp.integer ? 1 : Math.max(1e-4, step),
      value: sp.integer ? Math.round(v) : v,
      integer: Boolean(sp.integer),
      nominal: v,
    });
  }
  return out.slice(0, 6);
}

/** Plain-language practical action guides mapped faithfully to ISOMORPH's 7 mechanism classes. */
export const MECHANISM_PLAYBOOKS = {
  add_overload_protection: {
    title: "Cap intake before saturation collapse",
    action: "Hold excess arrivals in a short intake gate or reject overflow early so active jobs finish fast instead of jamming the whole line.",
    everyday: "Airport arrival stacks, highway ramp meters, API rate limiters, ER fast-track triage",
  },
  add_buffer: {
    title: "Add a surge buffer between supply and demand",
    action: "Keep spare slack storage between erratic upstream arrivals and steady downstream work so minor delays do not cascade into stockouts.",
    everyday: "Warehouse safety stock, emergency battery reserves, surge cash buffers",
  },
  close_feedback_loop: {
    title: "Measure output continuously and tune feedback damping",
    action: "Compare actual output against target frequently with proportional adjustments instead of reacting late after large overshoot swings build up.",
    everyday: "Smart thermostats, cruise control, autopilots, cloud autoscalers",
  },
  add_sensing: {
    title: "Detect upstream surges early (feedforward sensing)",
    action: "Measure incoming load or disturbances upstream before delay lets errors accumulate at the output.",
    everyday: "Weather-aware heating, early surge warnings, queue depth alerts",
  },
  add_dissipation_path: {
    title: "Provide a passive pressure or overflow relief channel",
    action: "Give built-up heat, traffic, or backlog a dedicated bypass valve or secondary release channel so peak pressure vents safely.",
    everyday: "Pressure relief valves, overflow bypass roads, spillover escalation desks",
  },
  distribute_load: {
    title: "Split flow across parallel redundant paths",
    action: "Re-balance demand across multiple routes or workers with spare headroom so single-link bottlenecks fail gracefully.",
    everyday: "Dual power feeds, multi-region load balancers, alternate delivery spokes",
  },
  allocate_resources: {
    title: "Shift scarce budget toward highest marginal payoff",
    action: "Stop pouring extra budget into saturated winners with shrinking incremental return; move marginal units to underserved high-yield uses.",
    everyday: "Ad spend rebalancing, staff scheduling, portfolio capacity splits",
  },
};

export function playbookFor(conceptType) {
  return MECHANISM_PLAYBOOKS[String(conceptType || "").trim()] || null;
}

/** Concise plain-English explanation of why an analog matches based only on recorded mapped pairs and dynamics. */
export function analogyBridge(analogName, analogDomain, mp, problemNodes, analogNodes) {
  const nameMap = Object.fromEntries((problemNodes || []).map((n) => [n.id, n.label || n.id]));
  const aMap = Object.fromEntries((analogNodes || []).map((n) => [n.id, n.label || n.id]));
  const pairs = (mp && mp.node_pairs) || [];
  if (!pairs.length) {
    return "Structural outline comparison to " + analogName + " (" + domainInfo(analogDomain).name + "); describe causal flows or limits between parts for sharper element alignment.";
  }
  const ex = pairs.slice(0, 2).map(([s, t]) => "'" + (nameMap[s] || s).replace(/_/g, " ") + "' maps to '" + (aMap[t] || t).replace(/_/g, " ") + "'").join(" and ");
  return "Shared mechanism parallel: " + ex + " (pattern seen in " + analogName + ").";
}

const STARTER_SRC = "illustrative starter template (replace with measurements)";
function srec(name, nominal, low, high, unit, notes) {
  return { name, nominal, low, high, unit, kind: "user_input", confidence: "medium", source: STARTER_SRC, notes: notes || "" };
}

export const STARTER_TEMPLATES = {
  queue_service: {
    id: "queue_service",
    label: "Queue & retries",
    description: "Arrival rate vs workers, retries on timeout, and load shedding",
    parameters: {
      note: "Illustrative starter template for queue_service. Replace with measurements from your system before concluding.",
      records: [
        srec("arrival_rate", 18.5, 17.5, 19.5, "req/s", "External arrivals per second"),
        srec("service_rate", 5.0, 4.7, 5.3, "req/s", "Completions per worker per second"),
        srec("servers", 4, 4, 4, "servers", "Parallel workers or checkout lanes"),
        srec("queue_capacity", 60, 60, 60, "requests", "Maximum active plus waiting slots"),
        srec("retry_probability", 0.75, 0.65, 0.85, "-", "Share of timed-out calls that retry"),
        srec("timeout_threshold", 0.8, 0.75, 0.85, "s", "Client timeout threshold"),
        srec("shed_threshold", 6, 6, 6, "requests", "Overload admission cap"),
        srec("added_servers", 2, 2, 2, "servers", "Extra workers if scaling out"),
        srec("max_p95_latency", 0.8, 0.8, 0.8, "s", "Target p95 latency ceiling"),
      ],
    },
  },
  resource_allocation: {
    id: "resource_allocation",
    label: "Resource allocation",
    description: "Split fixed budget across competing channels with diminishing returns",
    parameters: {
      note: "Illustrative starter template for resource_allocation. Replace with measurements from your budget or channels.",
      records: [
        srec("budget", 10000, 9000, 11000, "USD", "Total allocatable budget"),
        srec("num_uses", 5, 5, 5, "uses", "Number of competing channels or uses"),
        srec("top_marginal_gain", 120, 100, 140, "points", "Asymptotic return of top use"),
        srec("decay_ratio", 0.65, 0.55, 0.75, "-", "Geometric falloff across ranked uses"),
        srec("saturation_scale", 2500, 2000, 3000, "USD", "Half-saturation spend per use"),
        srec("min_utility", 165, 165, 165, "points", "Minimum target total return"),
      ],
    },
  },
  feedback_control: {
    id: "feedback_control",
    label: "Feedback & delay",
    description: "Regulate a lagged system with dead time under disturbances",
    parameters: {
      note: "Illustrative starter template for feedback_control. Replace with measured plant gain and delays.",
      records: [
        srec("plant_gain", 0.25, 0.2, 0.33, "degC/kW", "Steady-state output change per input unit"),
        srec("time_constant", 180, 120, 240, "min", "Dominant thermal or system lag"),
        srec("dead_time", 10, 6, 16, "min", "Delay before output responds"),
        srec("sample_time", 2, 2, 2, "min", "Controller update interval"),
        srec("horizon", 2880, 2880, 2880, "min", "Simulated horizon"),
        srec("disturbance_sd", 2.0, 1.5, 3.0, "degC", "Disturbance swing size"),
        srec("disturbance_time_constant", 240, 120, 480, "min", "Disturbance persistence time"),
        srec("measurement_noise_sd", 0.1, 0.05, 0.2, "degC", "Feedback sensor noise"),
        srec("disturbance_measurement_sd", 0.5, 0.3, 1.0, "degC", "Feedforward disturbance sensor error"),
        srec("error_tolerance", 1.0, 1.0, 1.0, "degC", "Max allowable output deviation"),
      ],
    },
  },
  buffer_store: {
    id: "buffer_store",
    label: "Buffer & storage",
    description: "Balance holding cost against shortage risk across erratic supply/demand",
    parameters: {
      note: "Illustrative starter template for buffer_store. Replace with measured flows, capacity, and unit costs.",
      records: [
        srec("inflow_mean", 1000, 900, 1100, "L/day", "Mean daily inflow"),
        srec("inflow_sd", 260, 210, 310, "L/day", "Daily inflow standard deviation"),
        srec("demand_mean", 950, 880, 1020, "L/day", "Mean daily demand"),
        srec("demand_sd", 240, 190, 290, "L/day", "Daily demand standard deviation"),
        srec("buffer_capacity", 500, 500, 500, "L", "Baseline storage capacity"),
        srec("added_capacity", 800, 800, 800, "L", "Proposed extra buffer volume"),
        srec("initial_level", 250, 250, 250, "L", "Starting stored volume"),
        srec("periods", 365, 365, 365, "day", "Simulated days"),
        srec("holding_cost", 0.02, 0.015, 0.025, "EUR/L/day", "Holding cost per stored unit per day"),
        srec("capacity_cost", 0.01, 0.008, 0.012, "EUR/L/day", "Amortized cost per unit of capacity per day"),
        srec("shortage_cost", 2.5, 2.0, 3.0, "EUR/L", "Penalty per unserved unit"),
        srec("overflow_cost", 0.4, 0.3, 0.5, "EUR/L", "Penalty per spilled unit"),
        srec("max_shortfall_fraction", 0.05, 0.05, 0.05, "-", "Max allowed unmet demand share"),
      ],
    },
  },
  newton_cooling: {
    id: "newton_cooling",
    label: "Cooling & dissipation",
    description: "Newton exponential cooling toward ambient with added dissipation",
    parameters: {
      note: "Illustrative starter template for newton_cooling. Replace with measured temperatures and cooling rates.",
      records: [
        srec("initial_temp", 90, 85, 95, "degC", "Starting temperature"),
        srec("ambient_temp", 21, 18, 24, "degC", "Surrounding temperature"),
        srec("cooling_rate", 0.034, 0.025, 0.045, "1/min", "Baseline cooling constant k"),
        srec("added_cooling_rate", 0.05, 0.035, 0.065, "1/min", "Extra cooling rate from intervention"),
        srec("target_temp", 60, 60, 60, "degC", "Target safe temperature"),
        srec("sim_duration", 30, 30, 30, "min", "Simulation duration"),
        srec("sim_step", 0.1, 0.1, 0.1, "min", "Time step"),
        srec("max_wait", 10, 10, 10, "min", "Deadline to reach target temperature"),
      ],
    },
  },
  flow_network: {
    id: "flow_network",
    label: "Redundant network flow",
    description: "Capacitated supply-to-demand network resilient to N-1 link loss",
    parameters: {
      note: "Illustrative starter template for flow_network. Replace with node supplies, demands, and link capacities.",
      network: {
        unit: "ML/day",
        nodes: [
          { id: "source_a", label: "Primary source", type: "source", nominal: 90, low: 80, high: 95, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "hub", label: "Central hub", type: "junction" },
          { id: "demand_1", label: "Zone North", type: "sink", nominal: 30, low: 26, high: 34, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "demand_2", label: "Zone East", type: "sink", nominal: 25, low: 22, high: 28, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "demand_3", label: "Zone South", type: "sink", nominal: 20, low: 17, high: 23, kind: "user_input", confidence: "medium", source: STARTER_SRC },
        ],
        edges: [
          { id: "trunk_link", from: "source_a", to: "hub", nominal: 80, low: 75, high: 85, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "branch_1", from: "hub", to: "demand_1", nominal: 40, low: 35, high: 45, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "branch_2", from: "hub", to: "demand_2", nominal: 30, low: 27, high: 33, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "branch_3", from: "hub", to: "demand_3", nominal: 25, low: 22, high: 28, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "cross_link", from: "demand_2", to: "demand_3", bidirectional: true, nominal: 10, low: 8, high: 12, kind: "user_input", confidence: "medium", source: STARTER_SRC },
          { id: "backup_bypass", from: "source_a", to: "demand_2", proposed: true, nominal: 30, low: 25, high: 35, kind: "user_input", confidence: "medium", source: STARTER_SRC },
        ],
      },
      records: [
        srec("max_n1_unmet_fraction", 0.5, 0.5, 0.5, "-", "Max allowable unmet share under single-link loss"),
      ],
    },
  },
  strip_rolling: {
    id: "strip_rolling",
    label: "Strip cold rolling",
    description: "Plane-strain rolling pass force, bite limit, and gauge tolerance",
    parameters: {
      note: "Illustrative starter template for strip_rolling. Replace with measured mill geometry and material specs.",
      categorical: { material: ["copper", "silver"] },
      records: [
        srec("thickness_mm", 2.0, 1.95, 2.05, "mm", "Entry strip thickness"),
        srec("width_mm", 50.0, 48.0, 52.0, "mm", "Strip width"),
        srec("reduction_percent", 20.0, 19.0, 21.0, "%", "Pass reduction target"),
        srec("roll_radius_mm", 100.0, 98.0, 102.0, "mm", "Work roll radius"),
        srec("friction", 0.08, 0.06, 0.1, "-", "Roll bite friction coefficient"),
        srec("mill_modulus_kn_per_mm", 200.0, 180.0, 220.0, "kN/mm", "Stand elastic stiffness"),
        srec("tolerance_mm", 0.02, 0.02, 0.02, "mm", "Target exit gauge tolerance"),
        srec("roll_force_limit_kn", 90.0, 90.0, 90.0, "kN", "Mill separating force cap"),
      ],
    },
  },
};

/** Return a deep-cloned editable starter template matching model ID or partial name, or null if unknown. */
export function starterTemplateFor(modelIdOrName) {
  const key = String(modelIdOrName || "").trim().toLowerCase();
  if (!key) return null;
  if (STARTER_TEMPLATES[key]) return JSON.parse(JSON.stringify(STARTER_TEMPLATES[key]));
  for (const [id, tpl] of Object.entries(STARTER_TEMPLATES)) {
    if (key === id || key.includes(id) || key.includes(tpl.label.toLowerCase())) {
      return JSON.parse(JSON.stringify(tpl));
    }
  }
  return null;
}
