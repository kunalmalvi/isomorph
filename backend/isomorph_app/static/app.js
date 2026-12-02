// ISOMORPH web UI. Vanilla ES modules, no build step, no network requests except to this server's /api/v1.
// All dynamic text is inserted with textContent or text nodes. innerHTML is never used.
import {
  STAGES, TERMINAL, PROVENANCE, DISCLAIMER, EXAMPLES, checkUpload, textFromUpload, errorMessage, parseSse, stageLabel,
  progressFraction, statusTone, scoreBand, fmtScore, fmtPercent, fmtTime, relTime, breakdownRows, layoutMapping,
  filterSystems, mergeHypotheses, parseRoute, LEARNING_LIMITS, gateRows, versionStatusText, correctableEntities, learnableTerm,
  PARAM_KINDS, PARAM_CONFIDENCES, PARAM_LIMITS, KIND_TEXT, specIndex, validateRecordRow, validateNetwork, formToParameters,
  parametersToForm, missingParameters, addMissingRows, provenanceText,
} from "./lib.js";

const API = "/api/v1";
const DEMO_ID = "roller_strip_demo";
const SVG_NS = "http://www.w3.org/2000/svg";
const root = document.getElementById("app");
let cleanup = [];

// ---------------------------------------------------------------- DOM helpers
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "style") throw new Error("inline style attributes are blocked by the Content-Security-Policy; use a class");
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  append(el, kids);
  return el;
}
function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
}
function mount(...nodes) {
  clear(root);
  append(root, nodes);
}
function toast(message, tone = "") {
  const t = h("div", { class: "toast " + tone, text: message });
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), tone === "bad" ? 7000 : 3500);
}
const pill = (text, tone = "mute") => h("span", { class: "pill " + tone, text });
const provLabel = (p) => h("span", { class: "pill prov", title: PROVENANCE[p] || "", text: p || "unlabelled" });
const disclaimer = () => h("p", { class: "disclaimer", text: DISCLAIMER });
const loading = () => h("div", {}, h("div", { class: "skeleton" }), h("div", { class: "skeleton" }), h("div", { class: "skeleton" }));
// Bar fill. The width is set through the CSSOM (allowed by the CSP), never through a style attribute.
function fill(frac) {
  const i = h("i");
  i.style.width = (Math.max(0, Math.min(1, Number(frac) || 0)) * 100).toFixed(2) + "%";
  return i;
}
function notice(text, tone = "") {
  return h("div", { class: "notice " + tone, role: tone === "bad" ? "alert" : null, text });
}

// ---------------------------------------------------------------- API
class ApiError extends Error {
  constructor(status, body) {
    super(errorMessage(status, body));
    this.status = status;
  }
}
const tokenStore = {
  get: () => { try { return sessionStorage.getItem("isomorph_token") || ""; } catch (e) { return ""; } },
  set: (v) => { try { sessionStorage.setItem("isomorph_token", v); } catch (e) { /* storage blocked */ } },
};
function authHeaders(extra) {
  const t = tokenStore.get();
  return Object.assign({}, t ? { Authorization: "Bearer " + t } : {}, extra || {});
}
async function api(method, path, body, raw) {
  let res;
  try {
    res = await fetch(API + path, {
      method,
      headers: authHeaders(body !== undefined ? { "Content-Type": "application/json" } : {}),
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new ApiError(0, null);
  }
  if (res.status === 204) return null;
  if (raw && res.ok) return res.text();
  let parsed = null;
  try { parsed = await res.json(); } catch (e) { /* not json */ }
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed;
}

async function uploadFile(f) {
  let res;
  try {
    res = await fetch(API + "/uploads?filename=" + encodeURIComponent(f.name), { method: "POST", headers: authHeaders(), body: f });
  } catch (e) { throw new ApiError(0, null); }
  let parsed = null;
  try { parsed = await res.json(); } catch (e) { /* not json */ }
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed;
}

function tokenForm(retry) {
  const input = h("input", { type: "password", id: "tok", class: "narrow", autocomplete: "off" });
  mount(
    h("h1", { text: "Access token required" }),
    h("p", { class: "sub", text: "This server was started with ISOMORPH_TOKEN. Enter it to continue. It is kept for this browser tab only." }),
    h("form", { onsubmit: (e) => { e.preventDefault(); tokenStore.set(input.value.trim()); retry(); } },
      h("label", { for: "tok", text: "Token" }), input, h("p", {}, h("button", { class: "primary", type: "submit", text: "Continue" })))
  );
  input.focus();
}

// ---------------------------------------------------------------- router
function setNav(name) {
  for (const a of document.querySelectorAll("#nav a")) {
    if (a.dataset.nav === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}
async function route() {
  for (const f of cleanup) f();
  cleanup = [];
  const r = parseRoute(location.hash);
  setNav(r.name === "run" ? "home" : r.name);
  mount(loading());
  document.title = "ISOMORPH";
  try {
    if (r.name === "home") await viewHome();
    else if (r.name === "new") await viewNew();
    else if (r.name === "run") await viewRun(r);
    else if (r.name === "knowledge") await viewKnowledge(r);
    else if (r.name === "settings") await viewSettings();
    else if (r.name === "learning") await viewLearning();
    else mount(h("h1", { text: "Page not found" }), h("p", {}, h("a", { href: "#/", text: "Back to investigations" })));
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return tokenForm(route);
    mount(h("h1", { text: "Something went wrong" }), notice(e.message || String(e), "bad"),
      h("p", {}, h("button", { onclick: route, text: "Try again" }), " ", h("a", { class: "btn", href: "#/", text: "Investigations" })));
  } finally {
    const main = document.getElementById("main");
    if (main && !location.hash.includes("/progress")) main.focus({ preventScroll: true });
  }
}
window.addEventListener("hashchange", route);

// ---------------------------------------------------------------- home
function runTitle(run) {
  const inp = run.input || {};
  if (inp.title) return inp.title;
  const t = (inp.text || (inp.problem && inp.problem.statement) || "").trim();
  return t ? (t.length > 70 ? t.slice(0, 70) + "..." : t) : "Untitled investigation";
}

async function startRun(text, title, parameters) {
  const res = await api("POST", "/discoveries", parameters ? { text, title, parameters } : { text, title });
  location.hash = "#/run/" + res.id + "/progress";
}

async function viewHome() {
  const data = await api("GET", "/discoveries?limit=50");
  document.title = "Investigations | ISOMORPH";
  const list = h("div", { class: "grid" });
  const body = h("div");
  const header = h("div", { class: "row spread" },
    h("div", {}, h("h1", { text: "Investigations" }), h("p", { class: "sub", text: "Each investigation turns a problem into ranked cross-domain analogies and testable hypotheses." })),
    h("a", { class: "btn primary", href: "#/new", text: "New discovery" }));
  mount(header, body, disclaimer());

  function draw(d) {
    clear(body);
    if (!d.items.length) {
      body.append(h("div", { class: "empty" },
        h("h2", { text: "Start with a worked example" }),
        h("p", { class: "muted", text: "Load the roller demo to see every stage on a real problem in a few seconds, or describe your own problem." }),
        h("div", { class: "row center" },
          h("button", { class: "primary", id: "demo", text: "Load the roller demo", onclick: async (e) => {
            e.target.disabled = true;
            try {
              const ex = (await api("GET", "/examples")).items.find((x) => x.id === DEMO_ID);
              if (!ex) throw new Error("The roller demo data (data/demo/roller_problem.json) was not found on the server.");
              await startRun(ex.statement, ex.title, ex.parameters);
            } catch (err) { e.target.disabled = false; toast(err.message, "bad"); }
          } }),
          h("a", { class: "btn", href: "#/new", text: "Describe my problem" }))));
      return;
    }
    clear(list);
    for (const r of d.items) {
      list.append(h("a", { class: "card link", href: "#/run/" + encodeURIComponent(r.id) + "/progress" },
        h("div", { class: "row spread" }, pill(r.status, statusTone(r.status)), h("span", { class: "muted", title: fmtTime(r.created_at), text: relTime(r.created_at) })),
        h("h3", { text: r.title || "Untitled investigation" }),
        h("span", { class: "muted mono", text: r.id.slice(0, 8) })));
    }
    body.append(list, h("p", { class: "muted", text: d.total + " investigation" + (d.total === 1 ? "" : "s") }));
  }
  draw(data);
  const timer = setInterval(async () => {
    try {
      const d = await api("GET", "/discoveries?limit=50");
      if (d.items.some((i) => !TERMINAL.includes(i.status)) || d.total !== data.total) draw(d);
    } catch (e) { /* keep last view */ }
  }, 2500);
  cleanup.push(() => clearInterval(timer));
}

// ---------------------------------------------------------------- new discovery
async function viewNew() {
  document.title = "New discovery | ISOMORPH";
  const title = h("input", { type: "text", id: "title", maxlength: "200", placeholder: "Optional name" });
  const text = h("textarea", { id: "text", maxlength: "50000", placeholder: "Describe the system, how its parts relate, and what you want to improve. Plain sentences work best: \"The pump moves fluid. Friction dissipates energy.\"" });
  const msg = h("div");
  const go = h("button", { class: "primary", type: "submit", text: "Run analysis" });
  const count = h("span", { class: "muted", text: "0 / 50000" });
  text.addEventListener("input", () => { count.textContent = text.value.length + " / 50000"; });
  const file = h("input", { type: "file", id: "file", accept: ".txt,.md,.json", "aria-label": "Upload a .txt, .md or .json file" });
  file.addEventListener("change", async () => {
    clear(msg);
    const f = file.files[0];
    if (!f) return;
    const bad = checkUpload(f.name, f.size);
    if (bad) return msg.append(notice(bad, "warn"));
    try {
      text.value = textFromUpload(f.name, await f.text());
      if (!title.value) title.value = f.name.replace(/\.[^.]+$/, "");
      text.dispatchEvent(new Event("input"));
    } catch (e) { msg.append(notice(e.message, "warn")); }
  });
  const serverFile = h("input", { type: "file", id: "serverfile", accept: ".pdf,.csv,.png,.jpg,.jpeg", "aria-label": "Upload a PDF, CSV or image to be read by the server" });
  const serverMsg = h("div");
  serverFile.addEventListener("change", async () => {
    clear(serverMsg);
    const f = serverFile.files[0];
    if (!f) return;
    try {
      const rec = await uploadFile(f);
      if (!rec.interpreted) return serverMsg.append(notice("Not interpreted: " + (rec.note || "this file was not read") + " Nothing was taken from it.", "warn"));
      serverMsg.append(notice("Read " + rec.extraction.chars + " characters via " + rec.extraction.method + ". Preview: " + rec.extraction.preview, "info"),
        h("p", {}, h("button", { type: "button", class: "primary", text: "Run analysis from this file", onclick: async () => {
          try {
            const res = await api("POST", "/discoveries", { upload_id: rec.sha256, title: title.value.trim() || f.name.replace(/\.[^.]+$/, "") });
            location.hash = "#/run/" + res.id + "/progress";
          } catch (err) { serverMsg.append(notice(err.message, "bad")); }
        } })));
    } catch (e) { serverMsg.append(notice(e.message || String(e), "bad")); }
  });
  // Worked examples with labelled parameter records come from the server (data/demo). The others are text only.
  // Their parameters are loaded into the editor below, so you see (and can change) every value that will be used.
  const models = await loadModels();
  const editorBox = h("div");
  const paramSource = h("div");
  let editor = null;
  function setParams(p, label, illustrative) {
    editor = paramEditor(parametersToForm(p), models);
    clear(editorBox);
    editorBox.append(editor.el);
    clear(paramSource);
    if (p && label) {
      paramSource.append(h("div", { class: "notice " + (illustrative ? "warn" : "info") },
        h("b", { text: "Parameters loaded from " + label + "." }),
        illustrative ? " These are illustrative user inputs written for the example, not measurements." : " Each record shows its kind, confidence and source.",
        " ", h("button", { type: "button", class: "small", id: "clear-params", text: "Remove all parameters", onclick: () => setParams(null) })));
      paramDetails.open = true;
    }
  }
  const paramDetails = h("details", { class: "card mt12", id: "param-details" },
    h("summary", { text: "Parameters for fitted models (optional)" }),
    h("p", { class: "muted", text: "A hypothesis is simulated only when the parameters a model needs are given here. Without them it is reported as untested with the list of what is missing. You can also add them later on the run's Parameters tab." }),
    paramSource, editorBox);
  setParams(null);
  let serverExamples = [];
  try { serverExamples = (await api("GET", "/examples")).items; } catch (e) { /* text examples still work */ }
  const pick = (t, ti, p, label, illustrative) => () => {
    text.value = t; title.value = ti; text.dispatchEvent(new Event("input")); setParams(p, label, illustrative); text.focus();
  };
  const examples = h("div", { class: "row" },
    serverExamples.map((ex) => {
      const p = ex.parameters || {};
      const nrec = (p.records || []).length + (p.network ? (p.network.nodes || []).filter((n) => n.type !== "junction").length + (p.network.edges || []).length : 0);
      return h("button", { type: "button", class: "excard", "data-example": ex.id, onclick: pick(ex.statement, ex.title, ex.parameters, "data/demo (" + ex.id + ")", ex.illustrative) },
        h("b", { text: ex.title }),
        h("span", { class: "row" }, pill(nrec + " parameters" + (p.network ? ", network table" : "")), ex.illustrative ? pill("illustrative inputs", "warn") : pill("labelled records", "run")));
    }),
    EXAMPLES.map((ex) => h("button", { type: "button", class: "small", text: ex.title, onclick: pick(ex.text, ex.title, null) })));
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault();
    clear(msg);
    if (text.value.trim().length < 20) return msg.append(notice("Write at least a couple of sentences so there is structure to analyse.", "warn"));
    if (editor.errors().length) { paramDetails.open = true; return msg.append(notice("Some parameter records are not valid; see the list above the upload section.", "warn")); }
    go.disabled = true; go.textContent = "Starting...";
    try { await startRun(text.value, title.value.trim(), hasParams(editor.form) || editor.form.note ? formToParameters(editor.form) : null); }
    catch (err) { go.disabled = false; go.textContent = "Run analysis"; msg.append(notice(err.message, "bad")); }
  } },
    h("label", { for: "title", text: "Name" }), title,
    h("label", { for: "text", text: "Problem description" }), text,
    h("div", { class: "row spread" }, h("span", { class: "hint", text: "The default engine reads keywords and sentence patterns. It does not understand free-form prose deeply." }), count),
    h("h3", { text: "Try an example" }), examples, paramDetails,
    h("h3", { text: "Or upload a file" }), file,
    h("p", { class: "hint", text: ".txt, .md or .json (a \"statement\" or \"text\" field), up to 200 KB. Use the server option below for PDF and CSV." }),
    h("h3", { text: "Or let the server read a PDF, CSV or image" }), serverFile,
    h("p", { class: "hint", text: "Text PDFs and CSV files are read. Scanned PDFs and images are not interpreted (no OCR). The result says what was read." }), serverMsg,
    msg, h("p", {}, go));
  mount(h("h1", { text: "New discovery" }), h("p", { class: "sub", text: "Describe a problem. ISOMORPH extracts its structure and searches other domains for similar systems." }), form, disclaimer());
  text.focus();
}

// ---------------------------------------------------------------- parameter editor
let modelsCache = null;
async function loadModels() {
  if (!modelsCache) modelsCache = await api("GET", "/models");
  return modelsCache;
}
const kindPill = (kind) => h("span", { class: "pill kind kind-" + (kind || "none"), title: KIND_TEXT[kind] || "", text: (kind || "unlabelled").replace(/_/g, " ") });

function selectEl(value, options, label, onchange) {
  const s = h("select", { "aria-label": label, onchange: (e) => onchange(e.target.value) },
    options.map(([v, t]) => h("option", { value: v, text: t, selected: v === value ? "" : null })));
  return s;
}
function cellInput(row, key, label, extra) {
  const i = h("input", Object.assign({ type: "text", class: "pin", "data-field": key, "aria-label": label, value: row[key] === undefined ? "" : row[key] }, extra || {}));
  i.addEventListener("input", () => { row[key] = i.value; });
  return i;
}
function provenanceCells(row, what) {
  return [
    h("td", {}, selectEl(row.kind, PARAM_KINDS.map((k) => [k, k.replace(/_/g, " ")]), "Kind of " + what, (v) => { row.kind = v; })),
    h("td", {}, selectEl(row.confidence, PARAM_CONFIDENCES.map((k) => [k, k]), "Confidence of " + what, (v) => { row.confidence = v; })),
    h("td", {}, cellInput(row, "source", "Source note for " + what, { maxlength: String(PARAM_LIMITS.source), placeholder: "where the value comes from" })),
  ];
}

/** Editable parameter records and network table. Returns {el, form, errors()} where errors() validates client side. */
function paramEditor(form, models, opts) {
  const index = specIndex(models.items);
  const el = h("div", { class: "peditor" });
  const errBox = h("div", { "aria-live": "polite" });
  function draw() {
    clear(el);
    if (form.note) el.append(notice(form.note, "warn"));
    const rows = h("tbody");
    form.rows.forEach((r, i) => {
      const hit = index[String(r.name).trim()];
      const hint = hit ? hit.spec.label + ". Unit: " + hit.spec.unit_hint + (hit.spec.fixed ? ". One value, no range." : "") : (r.hint || "");
      rows.append(h("tr", { "data-param": r.name },
        h("td", {}, cellInput(r, "name", "Parameter name", { maxlength: String(PARAM_LIMITS.name), placeholder: "name" }), hint ? h("small", { class: "muted phint", text: hint }) : null),
        h("td", {}, cellInput(r, "nominal", "Value of " + (r.name || "parameter"), { inputmode: "decimal" })),
        h("td", {}, cellInput(r, "low", "Low end of " + (r.name || "parameter"), { inputmode: "decimal" })),
        h("td", {}, cellInput(r, "high", "High end of " + (r.name || "parameter"), { inputmode: "decimal" })),
        h("td", {}, cellInput(r, "unit", "Unit of " + (r.name || "parameter"), { maxlength: String(PARAM_LIMITS.unit), placeholder: (hit && hit.spec.example_unit) || r.example_unit || "unit" })),
        provenanceCells(r, r.name || "parameter"),
        h("td", {}, h("button", { type: "button", class: "small", "aria-label": "Remove " + (r.name || "row"), text: "Remove", onclick: () => { form.rows.splice(i, 1); draw(); } }))));
    });
    el.append(h("div", { class: "tablewrap" }, h("table", { class: "ptable rec" },
      h("thead", {}, h("tr", {}, ["Name", "Value", "Low", "High", "Unit", "Kind", "Confidence", "Source note", ""].map((t) => h("th", { text: t })))), rows)));
    if (!form.rows.length) el.append(h("p", { class: "muted", text: "No parameter records yet." }));
    const modelSel = h("select", { "aria-label": "Model and idea to add parameters for" }, h("option", { value: "", text: "Add the parameters a model needs..." }),
      models.items.flatMap((m) => m.plans.map((p) => h("option", { value: m.id + "|" + p.concept_type, text: m.name + ": " + p.concept_type.replace(/_/g, " ") }))));
    modelSel.addEventListener("change", () => {
      const [mid, ct] = modelSel.value.split("|");
      const m = models.items.find((x) => x.id === mid);
      const p = m && m.plans.find((x) => x.concept_type === ct);
      if (!p) return;
      const specs = Object.fromEntries(m.parameters.map((s) => [s.name, s]));
      addMissingRows(form, p.needs.filter((n) => specs[n]).map((n) => ({ name: n, label: specs[n].label, unit_hint: specs[n].unit_hint, example_unit: specs[n].example_unit })));
      if (p.needs.includes("network") && !form.network) form.network = { unit: "", nodes: [], edges: [] };
      draw();
    });
    el.append(h("div", { class: "row mt12" },
      h("button", { type: "button", class: "small", id: "add-param", disabled: form.rows.length >= PARAM_LIMITS.records ? "" : null, text: "Add parameter",
        onclick: () => { form.rows.push({ name: "", nominal: "", low: "", high: "", unit: "", kind: "user_input", confidence: "low", source: "" }); draw(); } }),
      h("div", { class: "minw200 grow" }, modelSel),
      form.network ? null : h("button", { type: "button", class: "small", id: "add-network", text: "Add a network table", onclick: () => { form.network = { unit: "", nodes: [], edges: [] }; draw(); } })));
    if (form.network) el.append(networkEditor(form, draw));
    el.append(h("p", { class: "hint", text: "Values you enter are labelled 'user input' unless you choose another kind. Measured and handbook values need a source note. " +
      "Give a low and high end to have the value sampled in the sensitivity analysis; equal ends mean a fixed value. Nothing is filled in for you." }), errBox);
  }
  function errors() {
    const errs = [];
    if (form.rows.length > PARAM_LIMITS.records) errs.push("at most " + PARAM_LIMITS.records + " parameter records");
    const seen = new Set();
    for (const r of form.rows) {
      errs.push(...validateRecordRow(r, index));
      const n = String(r.name).trim();
      if (n && seen.has(n)) errs.push(n + ": duplicate name");
      seen.add(n);
    }
    errs.push(...validateNetwork(form.network && (form.network.nodes.length || form.network.edges.length || form.network.unit) ? form.network : null));
    clear(errBox);
    if (errs.length) errBox.append(h("div", { class: "notice bad", role: "alert" }, h("b", { text: "Fix these before saving:" }), h("ul", { class: "plain" }, errs.map((e) => h("li", { text: e })))));
    return errs;
  }
  draw();
  return { el, form, errors, redraw: draw };
}

function networkEditor(form, redraw) {
  const net = form.network;
  const box = h("div", { class: "card mt12 netbox" },
    h("div", { class: "row spread" }, h("h3", { class: "m0", text: "Network table (flow network model)" }),
      h("button", { type: "button", class: "small", text: "Remove network", onclick: () => { form.network = null; redraw(); } })),
    h("p", { class: "muted", text: "Sources have a supply, sinks a demand, junctions neither. Edges carry flow up to their capacity; mark the edges of the idea you want to test as proposed. All numbers use one flow unit." }));
  const unit = h("input", { type: "text", id: "net-unit", class: "pin narrow", "aria-label": "Network flow unit", maxlength: "40", placeholder: "e.g. ML/day", value: net.unit || "" });
  unit.addEventListener("input", () => { net.unit = unit.value; });
  box.append(h("label", { for: "net-unit", text: "Flow unit" }), unit);
  const nb = h("tbody");
  net.nodes.forEach((n, i) => {
    const amount = n.type !== "junction";
    nb.append(h("tr", { "data-node": n.id },
      h("td", {}, cellInput(n, "id", "Node id", { maxlength: "40", placeholder: "id" })),
      h("td", {}, cellInput(n, "label", "Node label", { maxlength: "80", placeholder: "label" })),
      h("td", {}, selectEl(n.type, [["source", "source"], ["sink", "sink"], ["junction", "junction"]], "Node type", (v) => { n.type = v; redraw(); })),
      amount ? [h("td", {}, cellInput(n, "nominal", (n.type === "source" ? "Supply" : "Demand") + " of " + (n.id || "node"), { inputmode: "decimal" })),
        h("td", {}, cellInput(n, "low", "Low end", { inputmode: "decimal" })), h("td", {}, cellInput(n, "high", "High end", { inputmode: "decimal" })),
        provenanceCells(n, n.id || "node")] : h("td", { colspan: "6", class: "muted", text: "no supply or demand" }),
      h("td", {}, h("button", { type: "button", class: "small", text: "Remove", onclick: () => { net.nodes.splice(i, 1); redraw(); } }))));
  });
  box.append(h("h3", { text: "Nodes" }), h("div", { class: "tablewrap" }, h("table", { class: "ptable net" },
    h("thead", {}, h("tr", {}, ["Id", "Label", "Type", "Supply or demand", "Low", "High", "Kind", "Confidence", "Source note", ""].map((t) => h("th", { text: t })))), nb)),
  h("button", { type: "button", class: "small mt12", id: "add-node", disabled: net.nodes.length >= PARAM_LIMITS.nodes ? "" : null, text: "Add node",
    onclick: () => { net.nodes.push({ id: "", label: "", type: "junction", nominal: "", low: "", high: "", kind: "user_input", confidence: "low", source: "" }); redraw(); } }));
  const eb = h("tbody");
  const ids = net.nodes.map((n) => n.id).filter(Boolean);
  net.edges.forEach((e, i) => {
    const flag = (key, label) => {
      const c = h("input", { type: "checkbox", "aria-label": label + " " + (e.id || "edge"), checked: e[key] ? "" : null });
      c.addEventListener("change", () => { e[key] = c.checked; });
      return c;
    };
    eb.append(h("tr", { "data-edge": e.id },
      h("td", {}, cellInput(e, "id", "Edge id", { maxlength: "40", placeholder: "id" })),
      h("td", {}, selectEl(e.from, [["", "from"]].concat(ids.map((x) => [x, x])), "Edge start", (v) => { e.from = v; })),
      h("td", {}, selectEl(e.to, [["", "to"]].concat(ids.map((x) => [x, x])), "Edge end", (v) => { e.to = v; })),
      h("td", {}, cellInput(e, "nominal", "Capacity of " + (e.id || "edge"), { inputmode: "decimal" })),
      h("td", {}, cellInput(e, "low", "Low end", { inputmode: "decimal" })), h("td", {}, cellInput(e, "high", "High end", { inputmode: "decimal" })),
      h("td", { class: "center" }, flag("bidirectional", "Both directions")), h("td", { class: "center" }, flag("proposed", "Proposed")),
      provenanceCells(e, e.id || "edge"),
      h("td", {}, h("button", { type: "button", class: "small", text: "Remove", onclick: () => { net.edges.splice(i, 1); redraw(); } }))));
  });
  box.append(h("h3", { text: "Edges" }), h("div", { class: "tablewrap" }, h("table", { class: "ptable net" },
    h("thead", {}, h("tr", {}, ["Id", "From", "To", "Capacity", "Low", "High", "Both ways", "Proposed", "Kind", "Confidence", "Source note", ""].map((t) => h("th", { text: t })))), eb)),
  h("button", { type: "button", class: "small mt12", id: "add-edge", disabled: net.edges.length >= PARAM_LIMITS.edges ? "" : null, text: "Add edge",
    onclick: () => { net.edges.push({ id: "", from: "", to: "", nominal: "", low: "", high: "", kind: "user_input", confidence: "low", source: "", bidirectional: false, proposed: false }); redraw(); } }));
  return box;
}

const hasParams = (form) => form.rows.length > 0 || !!(form.network && (form.network.nodes.length || form.network.edges.length));

// ---------------------------------------------------------------- run view
const TABS = [["progress", "Progress"], ["matches", "Matches"], ["transformations", "Transformations"], ["hypotheses", "Hypotheses"], ["validation", "Validation"], ["parameters", "Parameters"], ["report", "Report"]];
let pendingNeeds = null; // set by "Add the missing parameters" on the Validation tab, consumed by the Parameters tab

async function viewRun(r) {
  const id = r.id;
  let run = await api("GET", "/discoveries/" + encodeURIComponent(id) + "?outputs=1");
  const state = { run, selected: null, notes: null };
  const frame = h("div");
  const tabbody = h("div");
  let tab = r.tab;
  if (!TABS.some((t) => t[0] === tab)) tab = "progress";

  function stageOut(name) {
    const st = state.run.stages.find((s) => s.name === name);
    return st && st.status !== "pending" ? st.output : null;
  }
  async function reload() {
    state.run = await api("GET", "/discoveries/" + encodeURIComponent(id) + "?outputs=1");
    drawAll();
  }
  async function act(fn, okMsg) {
    try { await fn(); if (okMsg) toast(okMsg, "ok"); await reload(); watch(); } catch (e) { toast(e.message, "bad"); }
  }

  function drawAll() {
    const rn = state.run;
    document.title = runTitle(rn) + " | ISOMORPH";
    const active = !TERMINAL.includes(rn.status);
    clear(frame);
    append(frame, [
      h("div", { class: "row spread" },
        h("div", {}, h("h1", { text: runTitle(rn) }), h("div", { class: "row" }, pill(rn.status, statusTone(rn.status)), h("span", { class: "muted mono", text: rn.id }))),
        h("div", { class: "row" },
          active ? h("button", { text: "Cancel", onclick: () => act(() => api("POST", "/discoveries/" + id + "/cancel"), "Cancel requested") }) : null,
          !active && rn.status !== "done" ? h("button", { text: "Resume", onclick: () => act(() => api("POST", "/discoveries/" + id + "/resume"), "Resumed") }) : null,
          h("button", { class: "danger", disabled: active, text: "Delete", onclick: async () => {
            if (!confirm("Delete this investigation and its notes? This cannot be undone.")) return;
            try { await api("DELETE", "/discoveries/" + id); location.hash = "#/"; } catch (e) { toast(e.message, "bad"); }
          } }))),
      rn.error ? notice("Run " + rn.status + ": " + rn.error, "bad") : null,
      h("nav", { class: "tabs", "aria-label": "Investigation sections" }, TABS.map(([k, label]) =>
        h("a", { href: "#/run/" + encodeURIComponent(id) + "/" + k, "aria-current": k === tab ? "page" : null, text: label }))),
      tabbody]);
    drawTab();
  }

  async function drawTab() {
    clear(tabbody);
    const fn = { progress: tabProgress, matches: tabMatches, transformations: tabTransformations, hypotheses: tabHypotheses, validation: tabValidation, parameters: tabParameters, report: tabReport }[tab];
    try { await fn(tabbody, state, { stageOut, act, reload, id }); } catch (e) { clear(tabbody); tabbody.append(notice(e.message, "bad")); }
    tabbody.append(disclaimer());
  }

  mount(frame);
  drawAll();

  // live progress over SSE (fetch based so the bearer token can be sent), with polling as a fallback
  let stop = false;
  cleanup.push(() => { stop = true; });
  let watching = false;
  async function watch() {
    if (watching || TERMINAL.includes(state.run.status)) return;
    watching = true;
    let failures = 0;
    while (!stop && !TERMINAL.includes(state.run.status)) {
      try {
        const res = await fetch(API + "/discoveries/" + encodeURIComponent(id) + "/events", { headers: authHeaders() });
        if (!res.ok) throw new Error("stream " + res.status);
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        failures = 0;
        for (;;) {
          const { value, done } = await reader.read();
          if (done || stop) break;
          buf += dec.decode(value, { stream: true });
          const p = parseSse(buf);
          buf = p.rest;
          for (const ev of p.events) onProgress(ev);
        }
      } catch (e) {
        failures += 1;
        if (failures >= 3) { await pollOnce(); await sleep(1500); }
      }
      if (!stop && !TERMINAL.includes(state.run.status)) await sleep(500);
    }
    watching = false;
  }
  function onProgress(ev) {
    const p = ev.data;
    if (!p || !Array.isArray(p.stages)) return;
    for (const s of p.stages) {
      const cur = state.run.stages.find((x) => x.name === s.name);
      if (cur) { cur.status = s.status; cur.version = s.version; cur.source = s.source; }
    }
    state.run.status = p.status;
    state.run.error = p.error;
    if (TERMINAL.includes(p.status)) { reload(); return; }
    if (tab === "progress") drawAll();
  }
  async function pollOnce() {
    try { state.run = await api("GET", "/discoveries/" + encodeURIComponent(id) + "?outputs=1"); drawAll(); } catch (e) { /* retry next loop */ }
  }
  watch();
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function jsonBlock(obj) {
  return h("pre", { class: "md mono", tabindex: "0", text: JSON.stringify(obj, null, 2) });
}

async function tabProgress(body, state, ctx) {
  const rn = state.run;
  const frac = progressFraction(rn.stages);
  body.append(h("div", { class: "row spread" }, h("strong", { text: Math.round(frac * 100) + "% complete" }),
    h("span", { class: "muted", text: rn.stages.filter((s) => s.status === "done").length + " of " + rn.stages.length + " stages" })),
    h("div", { class: "bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": Math.round(frac * 100), "aria-label": "Run progress", "data-fill": String(frac) }, fill(frac)));
  const pipe = h("div", { class: "pipeline mt16" });
  for (const [name, label, blurb] of STAGES) {
    const st = rn.stages.find((s) => s.name === name) || { status: "pending" };
    const tone = statusTone(st.status);
    pipe.append(h("button", { class: "stage", "aria-current": state.selected === name ? "true" : "false", onclick: () => {
      state.selected = state.selected === name ? null : name; clear(body); tabProgress(body, state, ctx).then(() => body.append(disclaimer()));
    } },
      h("span", { class: "dot " + tone, "aria-hidden": "true" }),
      h("span", {}, h("b", { text: label }), h("small", { text: blurb })),
      h("span", { class: "row" }, st.status === "done" ? provLabel(st.source) : null, pill(st.status, tone))));
  }
  body.append(pipe);
  if (state.selected) body.append(inspector(state, ctx));
  await entityCorrections(body, state, ctx);
}

// Role correction on perceived entities whose role is a guess or unknown. Each correction is evidence for the learning loop.
async function entityCorrections(body, state, ctx) {
  const ents = correctableEntities(ctx.stageOut("perception"));
  if (!ents.length) return;
  const roles = (await api("GET", "/settings")).roles || [];
  const card = h("div", { class: "card mt16" },
    h("h3", { text: "Roles the engine guessed or could not place" }),
    h("p", { class: "muted", text: "Tell ISOMORPH the right role. A correction is recorded as evidence. A word is learned only after agreeing corrections from 2 different investigations pass the gate on the Learning page." }));
  for (const e of ents) {
    const sel = h("select", { "aria-label": "Role of " + e.label }, h("option", { value: "", text: "Choose a role" }),
      roles.map((r) => h("option", { value: r, text: r, selected: r === e.role ? "" : null })));
    const term = learnableTerm(e.label);
    const msg = h("div", { class: "muted corr-msg", "aria-live": "polite" });
    const btn = h("button", { type: "button", class: "small", text: "Record correction", disabled: term ? null : "", onclick: async () => {
      if (!sel.value) return (msg.textContent = "Pick a role first.");
      try {
        const res = await api("POST", "/learning/corrections", { run_id: ctx.id, term: e.label, role: sel.value });
        msg.textContent = res.clarification;
      } catch (err) { msg.textContent = ""; toast(err.message, "bad"); }
    } });
    card.append(h("div", { class: "corr-row" },
      h("span", { class: "corr-label" }, h("b", { text: e.label }), " ", e.role ? pill(e.role + " (guessed by " + e.source.replace(/_/g, " ") + ")", "warn") : pill("role unknown", "bad"),
        term ? null : h("span", { class: "muted", text: " cannot be learned (not 1 to 4 plain words)" })),
      sel, btn, msg));
  }
  body.append(card);
}

function inspector(state, ctx) {
  const name = state.selected;
  const st = state.run.stages.find((s) => s.name === name);
  const box = h("div", { class: "card mt16" });
  box.append(h("div", { class: "row spread" }, h("h3", { class: "m0", text: stageLabel(name) + " output" }),
    h("span", { class: "muted", text: "version " + (st.version || 0) + " | source " + (st.source || "none") })));
  if (st.error) box.append(notice(st.error, "bad"));
  if (st.status === "stale") box.append(notice("An earlier stage changed, so this output is out of date. Rerun it to refresh.", "warn"));
  if (!st.output) {
    box.append(h("p", { class: "muted", text: "No output yet." }));
  } else {
    const area = h("textarea", { class: "code", id: "stage-json", "aria-label": "Stage output JSON", spellcheck: "false" });
    area.value = JSON.stringify(st.output, null, 2);
    const msg = h("div");
    box.append(area, msg, h("div", { class: "row" },
      h("button", { text: "Save edit", onclick: async () => {
        clear(msg);
        let parsed;
        try { parsed = JSON.parse(area.value); } catch (e) { return msg.append(notice("That is not valid JSON: " + e.message, "warn")); }
        ctx.act(() => api("PUT", "/discoveries/" + ctx.id + "/stages/" + name, { output: parsed }), "Saved. Later stages are now marked stale.");
      } }),
      h("button", { text: "Rerun downstream", onclick: () => ctx.act(() => api("POST", "/discoveries/" + ctx.id + "/stages/" + name + "/rerun?mode=downstream"), "Rerunning later stages") }),
      h("button", { text: "Rerun from here", onclick: () => ctx.act(() => api("POST", "/discoveries/" + ctx.id + "/stages/" + name + "/rerun?mode=from"), "Rerunning from this stage") })),
      h("p", { class: "hint", text: "Edits are labelled as user input. Rerun downstream keeps your edit and refreshes later stages. Rerun from here recomputes this stage too and discards the edit." }));
  }
  return box;
}

// ---------------------------------------------------------------- matches
function mappingSvg(mapping) {
  const g = layoutMapping(mapping, 640);
  if (!g.nodes.length) return null;
  const el = svg("svg", { class: "graph", viewBox: `0 0 ${g.width} ${g.height}`, role: "img", "aria-label": "Mapping between problem elements (left) and analog elements (right)" });
  for (const l of g.links) {
    el.append(svg("line", { x1: l.x1 + 54, y1: l.y1, x2: l.x2 - 54, y2: l.y2, "stroke-width": 1 + 3 * (l.score || 0), "stroke-opacity": 0.4 + 0.6 * (l.score || 0) }));
  }
  for (const n of g.nodes) {
    el.append(svg("g", { class: "node" + (n.mapped ? "" : " un"), transform: `translate(${n.x - 54},${n.y - 12})` },
      svg("rect", { width: 108, height: 24, rx: 6 }),
      svg("text", { x: 54, y: 16, "text-anchor": "middle" }, n.id.length > 16 ? n.id.slice(0, 15) + "..." : n.id)));
  }
  return el;
}

function matchCard(m, rank) {
  const rows = breakdownRows(m.components);
  const mp = m.mapping || {};
  const body = h("div", { class: "body" },
    h("h3", { text: "Score breakdown" }),
    rows.map((r) => h("div", {}, h("div", { class: "dim" }, h("span", { text: r.name }), h("div", { class: "bar", role: "img", "aria-label": r.name + " " + fmtScore(r.contribution) + " of " + r.weight, "data-fill": String(r.fill) }, fill(r.fill)),
      h("span", { class: "mono", text: fmtScore(r.contribution) + " / " + r.weight })), h("div", { class: "dim" }, h("span"), h("span", { class: "dim-ex", text: r.explanation })))),
    h("h3", { text: "Mapping" }),
    h("p", { class: "muted", text: "Node coverage " + fmtPercent(mp.node_coverage) + ", edge F1 " + fmtScore(mp.edge_f1, 2) + ", mapping confidence " + fmtScore(mp.confidence, 2) + ". Left: your problem. Right: the analog. Dashed boxes are unmapped." }),
    mappingSvg(mp) || h("p", { class: "notice warn", text: "No problem element maps onto this analog: every role compatible pair was rejected because its relationships disagree. The score comes only from role counts, graph shape, dynamics and constraint tags." }),
    (mp.rejected_pairs || []).length ? h("details", {}, h("summary", { text: "Pairs the mapper rejected (" + mp.rejected_pairs.length + ")" }),
      h("ul", { class: "plain" }, mp.rejected_pairs.map((p) => h("li", {}, h("b", { class: "mono", text: p.source + " -> " + p.target }), " ", h("span", { class: "muted", text: p.reason }))))) : null,
    (mp.lost_edges || []).length ? h("div", {}, h("h3", { text: "Relationships lost in the mapping" }), h("ul", { class: "plain" }, mp.lost_edges.map((e) => h("li", { text: e.relation + " (" + e.source_edge + "): " + e.reason })))) : null,
    (m.differences || []).length ? h("div", {}, h("h3", { text: "Differences" }), h("ul", { class: "plain" }, m.differences.slice(0, 12).map((d) => h("li", { text: d })))) : null,
    (m.limitations || []).length ? h("div", {}, h("h3", { text: "Limitations" }), h("ul", { class: "plain" }, m.limitations.map((d) => h("li", { text: d })))) : null,
    (m.flags || []).length ? h("p", {}, (m.flags).map((f) => pill(f, "warn")), " ") : null);
  return h("details", { class: "card match" },
    h("summary", {}, h("span", { class: "rank", text: rank }),
      h("span", {}, h("b", { text: m.system_name }), h("br"), h("span", { class: "muted", text: m.domain + " | domain distance " + fmtScore(m.domain_distance, 2) })),
      h("span", { class: "score" }, fmtScore(m.score), h("small", { text: "of 100, " + scoreBand(m.score) }))),
    body);
}

async function tabMatches(body, state, ctx) {
  const out = ctx.stageOut("structural_matching");
  if (!out) return body.append(notice("Matches appear once the matching stage finishes.", ""));
  const ms = out.matches || [];
  if (!ms.length) return body.append(notice("No analog passed the structural filters. Add more detail about roles and relationships and rerun.", "warn"));
  body.append(h("p", { class: "muted", text: "Scores are heuristic structural similarity on a 0 to 100 scale. A high score is a lead worth checking, not evidence that the analogy holds." }));
  ms.forEach((m, i) => body.append(matchCard(m, i + 1)));
  if ((out.excluded || []).length) {
    body.append(h("details", { class: "card mt12" }, h("summary", { text: out.excluded.length + " candidates filtered out" }),
      h("ul", { class: "plain" }, out.excluded.slice(0, 40).map((e) => h("li", { text: e.system_id + ": " + e.reason })))));
  }
}

// ---------------------------------------------------------------- transformations
async function tabTransformations(body, state, ctx) {
  const out = ctx.stageOut("transformation");
  if (!out) return body.append(notice("Transformations appear once that stage finishes.", ""));
  const cs = out.concepts || [];
  if (!cs.length) return body.append(notice("No design concepts could be derived from these analogs.", "warn"));
  body.append(h("p", { class: "muted", text: out.note || "" }));
  for (const c of cs) {
    body.append(h("div", { class: "card mb12" },
      h("div", { class: "row spread" }, h("h3", { class: "m0", text: c.name }), h("span", { class: "row" }, pill(c.concept_type), pill(c.status, c.status === "ok" ? "ok" : "warn"))),
      h("p", { text: c.rationale }),
      h("p", {}, h("b", { text: "Expected effect: " }), c.expected_effect),
      h("p", { class: "muted", text: "From analog: " + c.analog_name + " (match score " + fmtScore(c.analog_score) + ")" }),
      (c.steps || []).length ? h("ol", { class: "plain" }, c.steps.map((s) => h("li", { text: s.action }))) : null,
      (c.preconditions || []).length ? h("div", {}, h("b", { text: "Preconditions" }), h("ul", { class: "plain" }, c.preconditions.map((p) => h("li", { text: p })))) : null,
      (c.caveats || []).length ? h("div", {}, h("b", { text: "Caveats" }), h("ul", { class: "plain" }, c.caveats.map((p) => h("li", { text: p })))) : null));
  }
}

// ---------------------------------------------------------------- hypotheses arena
const DECISION_LABEL = { none: "Undecided", saved: "Save", rejected: "Reject", promoted: "Accept" };
async function tabHypotheses(body, state, ctx) {
  const gen = ctx.stageOut("hypothesis_generation");
  if (!gen) return body.append(notice("Hypotheses appear once that stage finishes.", ""));
  const annots = (await api("GET", "/discoveries/" + ctx.id + "/annotations")).items;
  const items = mergeHypotheses(ctx.stageOut("validation"), gen, annots);
  if (!items.length) return body.append(notice("No hypotheses were generated for this problem.", "warn"));
  body.append(h("p", { class: "muted", text: "Your decisions and notes are saved on this server and appear in the exported report." }));
  for (const it of items) {
    const hyp = it.hypothesis;
    let decision = it.decision;
    const note = h("textarea", { class: "note", rows: "2", maxlength: "5000", "aria-label": "Note for " + hyp.id, placeholder: "Your notes" });
    note.value = it.note;
    const status = h("span", { class: "muted", "aria-live": "polite" });
    const buttons = {};
    const save = async () => {
      status.textContent = "Saving...";
      try { await api("PUT", "/discoveries/" + ctx.id + "/annotations/" + encodeURIComponent(hyp.id), { decision, note: note.value }); status.textContent = "Saved"; }
      catch (e) { status.textContent = ""; toast(e.message, "bad"); }
    };
    const dec = h("div", { class: "decisions", role: "group", "aria-label": "Decision for " + hyp.id });
    for (const d of ["saved", "rejected", "promoted"]) {
      buttons[d] = h("button", { type: "button", "data-d": d, "aria-pressed": String(decision === d), text: DECISION_LABEL[d], onclick: () => {
        decision = decision === d ? "none" : d;
        for (const [k, b] of Object.entries(buttons)) b.setAttribute("aria-pressed", String(decision === k));
        save();
      } });
      dec.append(buttons[d]);
    }
    let timer = null;
    note.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(save, 700); });
    note.addEventListener("blur", () => { clearTimeout(timer); if (note.value !== it.note) { it.note = note.value; save(); } });
    const v = it.validation;
    body.append(h("div", { class: "card mb14" },
      h("div", { class: "row spread" }, h("span", { class: "row" }, h("b", { text: hyp.id }), pill(hyp.category || "hypothesis"), provLabel(hyp.provenance)),
        v ? pill("validation: " + v.outcome, v.outcome === "supported" ? "ok" : v.outcome === "refuted" ? "bad" : "warn") : pill(hyp.status || "untested")),
      h("p", { text: hyp.statement }),
      h("p", {}, h("b", { text: "Prediction: " }), hyp.prediction),
      h("p", {}, h("b", { text: "Falsifier: " }), hyp.falsifier),
      v ? h("p", { class: "muted", text: v.method === "none" ? "Not simulated: " + ((v.evidence || {}).requirements ? "no fitted model for this problem (see Validation)." : "no applicable experiment.") : "Validated with " + v.method + ". Details in the Validation tab." }) : null,
      v && v.caveats ? h("details", {}, h("summary", { text: "Caveats" }), h("p", { class: "muted", text: v.caveats })) : null,
      h("div", { class: "row spread" }, dec, status), note));
  }
}

// ---------------------------------------------------------------- validation
const OUTCOME_TONE = { supported: "ok", refuted: "bad", inconclusive: "warn", untested: "mute" };
function fracRow(label, frac) {
  return h("div", { class: "frac" }, h("span", { text: label }),
    h("div", { class: "bar", role: "img", "aria-label": label + " " + fmtPercent(frac), "data-fill": String(frac) }, fill(frac)),
    h("span", { class: "mono", text: fmtPercent(frac) }));
}
function recordsTable(records) {
  const rows = (records || []).map((r) => h("tr", {},
    h("td", { class: "mono", text: r.name + (r.unit && r.unit !== "-" ? " (" + r.unit + ")" : "") }),
    h("td", { class: "mono", text: String(r.nominal) }),
    h("td", { class: "mono", text: r.high > r.low ? r.low + " to " + r.high : "fixed" }),
    h("td", {}, kindPill(r.kind)), h("td", { text: r.confidence }), h("td", { class: "muted", text: r.verification }),
    h("td", { class: "muted", text: r.source || "" })));
  return h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Parameter", "Nominal", "Range", "Provenance", "Confidence", "Verification", "Source"].map((t) => h("th", { text: t })))), h("tbody", {}, rows)));
}
function networkSummary(net) {
  const lab = Object.fromEntries((net.nodes || []).map((n) => [n.id, n.label || n.id]));
  return h("div", {}, h("h3", { text: "Network (" + net.unit + ")" }),
    h("ul", { class: "plain" }, (net.edges || []).map((e) => h("li", {}, h("span", { class: "mono", text: e.id }), ": " + lab[e.from] + (e.bidirectional ? " <-> " : " -> ") + lab[e.to] + " ",
      e.proposed ? pill("proposed", "run") : pill("existing")))));
}
function sensitivityBlock(sens) {
  const crit = (sens.criteria || []).map((c) => c.metric + " " + c.op + " " + c.value + (c.from ? " (" + c.from + ")" : "")).join(", ");
  return h("div", {},
    h("h3", { text: "Sensitivity over the stated parameter ranges" }),
    h("p", { class: "muted", text: "Both arms are run on the same sampled parameter sets and run seeds. 'Supported' needs the proposed arm to be better in at least " +
      fmtPercent(sens.robust_fraction_required) + " of samples in every scenario." + (crit ? " Limits checked per sample: " + crit + "." : "") }),
    sens.scenarios.map((sc) => h("div", { class: "card mb12" },
      h("div", { class: "row spread" }, h("b", { text: sc.scenario ? "Scenario: " + sc.scenario : "Scenario" }),
        h("span", { class: "muted", text: sc.samples + " samples, " + sc.sampling + " sampling, seed " + sc.seed })),
      h("p", { class: "muted", text: "Sampled: " + (sc.ranges.map((r) => r.record + " " + fmtScore(r.low, 3) + " to " + fmtScore(r.high, 3) + " (" + r.range_basis.replace(/_/g, " ") + ", " + r.confidence + " confidence)").join("; ") || "nothing (no ranged inputs)") }),
      fracRow("Proposed better than baseline", sc.fraction_proposed_better),
      sc.baseline_pass_fraction !== null && sc.baseline_pass_fraction !== undefined ? fracRow("Baseline meets the limits", sc.baseline_pass_fraction) : null,
      sc.proposed_pass_fraction !== null && sc.proposed_pass_fraction !== undefined ? fracRow("Proposed meets the limits", sc.proposed_pass_fraction) : null,
      h("p", { class: "mono", text: sens.metric + " p05 / median / p95: baseline " + [sc.baseline.p05, sc.baseline.median, sc.baseline.p95].map((x) => fmtScore(x, 4)).join(" / ") +
        ", proposed " + [sc.proposed.p05, sc.proposed.median, sc.proposed.p95].map((x) => fmtScore(x, 4)).join(" / ") }))));
}
// Baseline versus proposed: p05 to p95 band and median of each arm over the sensitivity samples, on one shared axis.
function armChart(sc, metric, direction, arms) {
  const W = 680, L = 200, R = 24, rowH = 34;
  const lo = Math.min(sc.baseline.p05, sc.proposed.p05), hi = Math.max(sc.baseline.p95, sc.proposed.p95);
  const span = hi - lo || Math.abs(hi) || 1;
  const x = (v) => L + ((v - (lo - 0.04 * span)) / (span * 1.08)) * (W - L - R);
  const el = svg("svg", { class: "armchart", viewBox: `0 0 ${W} ${rowH * 2 + 34}`, role: "img",
    "aria-label": metric + ": baseline median " + fmtScore(sc.baseline.median, 4) + ", proposed median " + fmtScore(sc.proposed.median, 4) + ", " + direction + " is better" });
  [["baseline", sc.baseline, arms[0]], ["proposed", sc.proposed, arms[1]]].forEach(([cls, p, label], i) => {
    const y = 18 + i * rowH;
    el.append(svg("text", { x: 0, y: y + 4, class: "arm-label" }, (label || cls).slice(0, 32)),
      svg("line", { x1: L, x2: W - R, y1: y, y2: y, class: "arm-track" }),
      svg("line", { x1: x(p.p05), x2: x(p.p95), y1: y, y2: y, class: "arm-band " + cls }),
      svg("circle", { cx: x(p.median), cy: y, r: 6, class: "arm-dot " + cls }),
      svg("text", { x: x(p.median), y: y - 10, "text-anchor": "middle", class: "arm-val" }, fmtScore(p.median, 3)));
  });
  const yb = rowH * 2 + 22;
  el.append(svg("text", { x: L, y: yb, class: "arm-axis" }, fmtScore(lo, 3)),
    svg("text", { x: W - R, y: yb, "text-anchor": "end", class: "arm-axis" }, fmtScore(hi, 3)),
    svg("text", { x: (L + W - R) / 2, y: yb, "text-anchor": "middle", class: "arm-axis" }, metric + " (p05 to p95, dot = median; " + direction + " is better)"));
  return el;
}

// Layered drawing of a network table: columns by distance from the sources, proposed edges dashed.
function networkGraph(net) {
  const nodes = net.nodes || [], edges = net.edges || [];
  const depth = {};
  const q = nodes.filter((n) => n.type === "source").map((n) => n.id);
  q.forEach((id) => { depth[id] = 0; });
  for (let i = 0; i < q.length; i++) {
    for (const e of edges) {
      const nexts = e.from === q[i] ? [e.to] : e.bidirectional && e.to === q[i] ? [e.from] : [];
      for (const t of nexts) if (depth[t] === undefined && !e.proposed) { depth[t] = depth[q[i]] + 1; q.push(t); }
    }
  }
  const maxD = Math.max(0, ...Object.values(depth));
  for (const n of nodes) if (depth[n.id] === undefined) depth[n.id] = maxD + 1;
  const cols = {};
  for (const n of nodes) (cols[depth[n.id]] = cols[depth[n.id]] || []).push(n);
  const ncol = Object.keys(cols).length, rows = Math.max(...Object.values(cols).map((c) => c.length));
  const W = 680, H = Math.max(160, rows * 80 + 60), pos = {};
  Object.keys(cols).sort((a, b) => a - b).forEach((d, ci) => {
    cols[d].forEach((n, ri) => { pos[n.id] = { x: 70 + (ncol > 1 ? ci * (W - 140) / (ncol - 1) : (W - 140) / 2), y: (H / (cols[d].length + 1)) * (ri + 1) }; });
  });
  const el = svg("svg", { class: "netgraph", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Network: " + nodes.length + " nodes, " + edges.length + " edges, " + edges.filter((e) => e.proposed).length + " proposed" },
    svg("defs", {}, svg("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" },
      svg("path", { d: "M0,0 L10,5 L0,10 z", class: "net-arrow" }))));
  let bend = 0;
  for (const e of edges) {
    const a = pos[e.from], b = pos[e.to];
    if (!a || !b) continue;
    // edges that skip a column or are proposed are bent so they do not run through other nodes or edges
    const skip = Math.abs(depth[e.from] - depth[e.to]) !== 1 || e.proposed;
    const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1, r = 21;
    const off = skip ? (bend++ % 2 ? -1 : 1) * Math.min(70, 0.35 * len) : 0;
    const cx = (a.x + b.x) / 2 - dy / len * off, cy = (a.y + b.y) / 2 + dx / len * off;
    const sx = a.x + (cx - a.x) / Math.hypot(cx - a.x, cy - a.y) * r, sy = a.y + (cy - a.y) / Math.hypot(cx - a.x, cy - a.y) * r;
    const ex = b.x + (cx - b.x) / Math.hypot(cx - b.x, cy - b.y) * r, ey = b.y + (cy - b.y) / Math.hypot(cx - b.x, cy - b.y) * r;
    const attrs = { d: `M${sx.toFixed(1)},${sy.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${ex.toFixed(1)},${ey.toFixed(1)}`, class: "net-edge" + (e.proposed ? " proposed" : "") };
    if (!e.bidirectional) attrs["marker-end"] = "url(#arrow)";
    el.append(svg("path", attrs));
    const mx = (a.x + 2 * cx + b.x) / 4, my = (a.y + 2 * cy + b.y) / 4;
    el.append(svg("text", { x: mx.toFixed(1), y: (my - 7).toFixed(1), "text-anchor": "middle", class: "net-elabel" + (e.proposed ? " proposed" : "") },
      (e.proposed ? e.id + " (proposed)" : e.id) + (e.bidirectional ? " <->" : "")));
  }
  for (const n of nodes) {
    const p = pos[n.id];
    el.append(svg("g", { class: "net-node " + n.type, transform: `translate(${p.x},${p.y})` },
      svg("circle", { r: 18 }), svg("text", { y: 34, "text-anchor": "middle" }, (n.label || n.id).slice(0, 18)),
      svg("text", { y: 4, "text-anchor": "middle", class: "net-type" }, n.type === "source" ? "S" : n.type === "sink" ? "D" : "J")));
  }
  return el;
}

// One strip summarising every validation outcome, including the ideas that only wait for parameters.
function outcomeLedger(vs, ctx) {
  const count = (o) => vs.filter((v) => v.outcome === o).length;
  const waiting = vs.filter((v) => ((v.evidence || {}).requirements || {}).covering_models && v.evidence.requirements.covering_models.length);
  const cell = (n, label, tone) => h("div", { class: "ledger-cell " + tone }, h("b", { text: String(n) }), h("span", { text: label }));
  return h("div", { class: "ledger", role: "group", "aria-label": "Validation outcomes" },
    cell(count("supported"), "supported in simulation", "ok"), cell(count("inconclusive"), "inconclusive", "warn"),
    cell(count("refuted"), "refuted", "bad"), cell(waiting.length, "need parameters to be tested", "run"),
    cell(count("untested") - waiting.length, "no model covers them", "mute"));
}

function validationCard(v, hyp, ctx) {
  const e = v.evidence || {};
  const card = h("div", { class: "card mb14 model-card", "data-hypothesis": v.hypothesis_id },
    h("div", { class: "row spread" }, h("span", { class: "row" }, h("b", { class: "mono", text: v.hypothesis_id }), pill(v.outcome, OUTCOME_TONE[v.outcome] || "mute")),
      h("span", { class: "muted", text: v.method === "none" ? "not simulated" : v.method })),
    hyp ? h("p", { text: hyp.statement }) : null);
  if (e.requirements) {
    const req = e.requirements;
    const box = h("div", { class: "notice needs" }, h("b", { text: "No fitted model for this problem. Nothing was simulated." }));
    for (const c of req.covering_models || []) {
      const needs = (c.missing_records || []);
      box.append(h("p", { text: "The " + c.model_name + " model covers this idea but needs: " + c.missing.concat(c.unit_problems || []).join(", ") + "." }));
      if (ctx && (needs.length || (c.structured_inputs || []).length)) {
        box.append(h("p", {}, h("button", { type: "button", class: "small primary add-missing", "data-model": c.model, text: "Add these parameters to this investigation",
          onclick: () => {
            pendingNeeds = { runId: ctx.id, hypothesis: v.hypothesis_id, model: c.model_name, needs, network: (c.structured_inputs || []).includes("network") };
            location.hash = "#/run/" + encodeURIComponent(ctx.id) + "/parameters";
          } })));
      }
    }
    if (!(req.covering_models || []).length) box.append(h("p", { text: "No registered model covers this idea." }));
    box.append(h("p", { class: "muted", text: "A model for it would need " + req.generic_need + "." }));
    card.append(box);
    return card;
  }
  if (e.model) {
    const arms = e.model.arms || ["baseline", "proposed"];
    append(card, [h("dl", { class: "kv" },
      h("dt", { text: "Model" }), h("dd", { text: e.model.name }),
      h("dt", { text: "Method" }), h("dd", { class: "muted", text: e.model.description }),
      h("dt", { text: "Arms" }), h("dd", { text: "baseline: " + arms[0] + "; proposed: " + arms[1] }),
      h("dt", { text: "Inputs" }), h("dd", {}, (e.model.parameter_kinds || []).map((k) => kindPill(k)), " ",
        h("span", { class: "muted", text: (e.model.low_confidence_parameters || []).length ? (e.model.low_confidence_parameters.length + " of " + e.model.parameter_records.length + " inputs are low confidence") : "" })),
      e.model.scenarios && e.model.scenarios.length ? [h("dt", { text: "Scenarios" }), h("dd", { text: e.model.scenarios.join(", ") + " (first is used for the nominal run)" })] : null,
      h("dt", { text: "Nominal result" }), h("dd", { class: "mono", text: e.metric + ": " + fmtScore(e.baseline_mean, 4) + " baseline, " + fmtScore(e.proposed_mean, 4) +
        " proposed; proposed better in " + fmtPercent(e.win_rate) + " of " + e.n + (e.n === 1 ? " deterministic run" : " seeded runs") })),
      e.model.network ? [networkGraph(e.model.network), networkSummary(e.model.network)] : null,
      h("h3", { text: "Parameters used (from this problem)" }), recordsTable(e.model.parameter_records)]);
    if (e.sensitivity) {
      card.append(h("h3", { text: "Baseline versus proposed over the parameter ranges" }));
      for (const sc of e.sensitivity.scenarios) {
        append(card, [sc.scenario ? h("p", { class: "muted m0", text: "Scenario: " + sc.scenario }) : null, armChart(sc, e.sensitivity.metric, e.sensitivity.direction, arms)]);
      }
      card.append(sensitivityBlock(e.sensitivity));
    }
    if ((e.other_metric_changes || []).length) {
      card.append(h("details", {}, h("summary", { text: "Other metrics that moved by more than 5 percent (nominal run)" }),
        h("ul", { class: "plain" }, e.other_metric_changes.map((o) => h("li", { class: "mono", text: o.metric + ": " + fmtScore(o.baseline_mean, 4) + " -> " + fmtScore(o.proposed_mean, 4) })))));
    }
  } else if (e.metric) {
    card.append(h("p", { class: "mono", text: e.metric + ": " + fmtScore(e.baseline_mean, 3) + " to " + fmtScore(e.proposed_mean, 3) + ", win rate " + fmtPercent(e.win_rate) + " over " + e.n + " seeds" }));
  }
  card.append(h("details", {}, h("summary", { text: "Caveats" }), h("p", { class: "muted", text: v.caveats || "" })));
  return card;
}
async function tabValidation(body, state, ctx) {
  const out = ctx.stageOut("validation");
  if (!out) return body.append(notice("Validation results appear once that stage finishes.", ""));
  const vs = out.validations || [];
  body.append(h("p", { class: "muted", text: out.note || "" }));
  if (!vs.length) return body.append(notice("There are no hypotheses to validate.", "warn"));
  body.append(outcomeLedger(vs, ctx));
  const note = ((state.run.input || {}).parameters || {}).note;
  if (note) body.append(notice(note, "warn"));
  const hyps = {};
  for (const x of out.hypotheses || []) hyps[x.id] = x;
  for (const v of vs) body.append(validationCard(v, hyps[v.hypothesis_id], ctx));
}

// ---------------------------------------------------------------- parameters of this run
async function tabParameters(body, state, ctx) {
  const models = await loadModels();
  const inp = state.run.input || {};
  const form = parametersToForm(inp.parameters);
  const intro = h("div");
  if (pendingNeeds && pendingNeeds.runId === ctx.id) {
    const added = addMissingRows(form, pendingNeeds.needs);
    if (pendingNeeds.network && !form.network) form.network = { unit: "", nodes: [], edges: [] };
    intro.append(notice("Added " + added.length + " empty rows for what the " + pendingNeeds.model + " model needs to test " + pendingNeeds.hypothesis +
      (pendingNeeds.network ? ", and an empty network table" : "") + ". Fill in each value, its low and high end, its unit and where it comes from, then save. " +
      "Nothing is filled in for you.", "info"));
    pendingNeeds = null;
  }
  const editor = paramEditor(form, models);
  const msg = h("div", { "aria-live": "polite" });
  const save = h("button", { class: "primary", id: "save-params", type: "button", text: "Save and rerun validation", onclick: async () => {
    clear(msg);
    if (editor.errors().length) return;
    if (TERMINAL.indexOf(state.run.status) < 0) return msg.append(notice("This investigation is still running. Wait for it to finish.", "warn"));
    save.disabled = true;
    try {
      await api("PUT", "/discoveries/" + encodeURIComponent(ctx.id) + "/parameters", { parameters: hasParams(editor.form) ? formToParameters(editor.form) : null, rerun: true });
      toast("Saved. Hypotheses and validation are being recomputed with these parameters.", "ok");
      location.hash = "#/run/" + encodeURIComponent(ctx.id) + "/progress";
    } catch (e) { save.disabled = false; msg.append(notice(e.message, "bad")); }
  } });
  const hist = inp.parameter_history || [];
  append(body, [
    h("p", { class: "muted", text: "These parameters are the only inputs the fitted models use. Saving replaces them and recomputes hypothesis generation and validation; earlier stages are kept." }),
    intro, inp.parameters && inp.parameters.network ? h("div", { class: "card mb12" }, h("h3", { class: "m0", text: "Network as saved" }), networkGraph(inp.parameters.network)) : null,
    editor.el, msg, h("p", {}, save),
    hist.length ? h("details", { class: "card mt12" }, h("summary", { text: "Parameter edits on this investigation (" + hist.length + ")" }),
      h("ul", { class: "plain" }, hist.map((x) => h("li", { text: fmtTime(x.at) + ": " + x.records + " records" + (x.network_edges ? ", network of " + x.network_nodes + " nodes and " + x.network_edges + " edges" : "") +
        " (kinds: " + ((x.kinds || []).join(", ") || "none") + ", saved by " + x.source + ")" })))) : null]);
  const first = body.querySelector("tr input[data-field='nominal']");
  if (first && intro.childNodes.length) first.focus();
}

// ---------------------------------------------------------------- report
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function tabReport(body, state, ctx) {
  if (state.run.status !== "done") return body.append(notice("The report is available when the run is done.", ""));
  const md = await api("GET", "/discoveries/" + ctx.id + "/report?format=md", undefined, true);
  body.append(h("div", { class: "row mb12" },
    h("button", { class: "primary", text: "Download Markdown", onclick: () => download("isomorph-report-" + ctx.id.slice(0, 8) + ".md", md, "text/markdown") }),
    h("button", { text: "Download JSON", onclick: async () => {
      try { download("isomorph-report-" + ctx.id.slice(0, 8) + ".json", await api("GET", "/discoveries/" + ctx.id + "/report?format=json", undefined, true), "application/json"); }
      catch (e) { toast(e.message, "bad"); }
    } })),
    h("pre", { class: "md", tabindex: "0", text: md }));
}

// ---------------------------------------------------------------- knowledge library
async function viewKnowledge(r) {
  document.title = "Knowledge library | ISOMORPH";
  const [doms] = await Promise.all([api("GET", "/domains?limit=100")]);
  const all = [];
  for (let off = 0; ; off += 100) {
    const page = await api("GET", "/knowledge-systems?limit=100&offset=" + off);
    all.push(...page.items);
    if (all.length >= page.total || !page.items.length) break;
  }
  const q = h("input", { type: "search", id: "q", placeholder: "Search systems", "aria-label": "Search systems" });
  const dom = h("select", { "aria-label": "Filter by domain" }, h("option", { value: "", text: "All domains" }),
    doms.items.map((d) => h("option", { value: d.id, text: (d.name || d.id) + " (" + d.system_count + ")" })));
  const list = h("div", { class: "grid" });
  const detail = h("div");
  const count = h("p", { class: "muted" });
  function draw() {
    clear(list);
    const rows = filterSystems(all, q.value, dom.value);
    count.textContent = rows.length + " of " + all.length + " systems";
    for (const s of rows) {
      list.append(h("a", { class: "card link", href: "#/knowledge/" + encodeURIComponent(s.id) },
        h("div", { class: "row spread" }, pill(s.domain), pill(s.confidence, s.confidence === "high" ? "ok" : "mute")),
        h("h3", { text: s.name }), h("p", { class: "muted", text: s.summary })));
    }
    if (!rows.length) list.append(h("div", { class: "empty" }, "No systems match that search."));
  }
  q.addEventListener("input", draw);
  dom.addEventListener("change", draw);
  mount(h("h1", { text: "Knowledge library" }), h("p", { class: "sub", text: "The curated systems ISOMORPH searches for analogies. Each is a qualitative abstraction with cited sources." }),
    detail, h("div", { class: "row" }, h("div", { class: "grow minw200" }, q), h("div", { class: "minw200" }, dom)), count, list);
  draw();
  if (r.id) {
    const s = await api("GET", "/knowledge-systems/" + encodeURIComponent(r.id));
    detail.append(h("div", { class: "card mb18" },
      h("div", { class: "row spread" }, h("h2", { class: "m0", text: s.name }), h("a", { class: "btn small", href: "#/knowledge", text: "Close" })),
      h("p", { class: "row" }, pill(s.domain), pill(s.kind), pill("confidence " + s.confidence)),
      h("p", { text: s.summary }),
      h("p", { class: "muted", text: s.limitations }),
      h("h3", { text: "Structure" }),
      h("p", { class: "muted", text: (s.graph.nodes || []).length + " elements, " + (s.graph.edges || []).length + " relationships" }),
      h("ul", { class: "plain" }, (s.graph.nodes || []).map((n) => h("li", {}, h("b", { text: n.label }), " ", h("span", { class: "muted", text: "(" + (n.role || "no role") + ")" })))),
      (s.dynamics || []).length ? h("p", {}, h("b", { text: "Dynamics: " }), s.dynamics.join(", ")) : null,
      h("h3", { text: "Sources" }),
      h("ul", { class: "plain" }, (s.sources || []).map((x) => h("li", {}, provLabel("source"), " ", x.citation || "", x.note ? " " : "", h("span", { class: "muted", text: x.note || "" }))))));
  }
}

// ---------------------------------------------------------------- learning
function gateTable(metrics) {
  const rows = gateRows(metrics).map((r) => h("tr", {}, h("td", { class: "mono", text: r.name }), h("td", { class: "mono", text: fmtScore(r.before, 4) }),
    h("td", { class: "mono", text: fmtScore(r.after, 4) }), h("td", { class: "mono", text: (r.delta > 0 ? "+" : "") + fmtScore(r.delta, 4) }),
    h("td", {}, pill(r.verdict, r.verdict === "dropped" ? "bad" : r.verdict === "improved" ? "ok" : "mute"))));
  return h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Metric", "Before", "After", "Change", "Result"].map((t) => h("th", { text: t })))), h("tbody", {}, rows)));
}

async function viewLearning() {
  document.title = "Learning | ISOMORPH";
  const out = h("div");
  const result = h("div");
  async function draw() {
    const [st, vs] = await Promise.all([api("GET", "/learning"), api("GET", "/learning/versions")]);
    clear(out);
    const a = st.active;
    const ev = st.evidence;
    const overlay = Object.entries(a.config.lexicon_overlay);
    out.append(
      h("div", { class: "card" },
        h("div", { class: "row spread" }, h("h2", { class: "m0", text: "Active version " + a.id }),
          h("button", { class: "danger", disabled: a.parent ? null : "", text: "Roll back", onclick: async () => {
            if (!confirm("Make the previous version active again? The current version stays in the history.")) return;
            try { const r = await api("POST", "/learning/rollback", {}); toast(r.message, "ok"); await draw(); } catch (e) { toast(e.message, "bad"); }
          } })),
        h("p", { class: "muted", text: a.lexicon_terms + " learned words, " + a.priors + " conditional priors (stored only: the app does not apply priors yet). " + (a.id === "v0" ? "This is the built-in behaviour with nothing learned." : a.reason) }),
        overlay.length ? h("ul", { class: "plain" }, overlay.map(([t, r]) => h("li", {}, h("b", { text: t }), " is treated as ", pill(r)))) : null,
        h("p", { class: "muted", text: "Evidence recorded: " + ev.total + " (" + ev.role_correction + " role corrections, " + ev.hypothesis_feedback + " hypothesis decisions, " + ev.experiment_outcome + " experiment outcomes)." })),
      h("div", { class: "card mt14" },
        h("h3", { text: "Improvement cycle" }),
        h("p", { class: "muted", text: st.pending.would_change ? "The recorded evidence supports a change. Running a cycle tests it against the gate." : "With the current evidence a cycle would change nothing." }),
        (st.pending.report.lexicon.skipped || []).length ? h("ul", { class: "plain" }, st.pending.report.lexicon.skipped.map((s) => h("li", { text: s.term + ": not learned (" + s.reason.replace(/_/g, " ") + ")" }))) : null,
        h("p", {}, h("button", { class: "primary", id: "cycle", text: "Run improvement cycle", onclick: async (e) => {
          e.target.disabled = true;
          try {
            const r = await api("POST", "/learning/cycle", {});
            clear(result);
            result.append(notice(r.message, r.accepted === false ? "warn" : r.changed ? "info" : ""));
            if (r.metrics) result.append(gateTable(r.metrics));
            if (r.metrics && !r.sensitive) result.append(notice("No metric changed, so the gate gives no evidence that this change helps.", "warn"));
            await draw();
          } catch (err) { toast(err.message, "bad"); e.target.disabled = false; }
        } })), result),
      h("h2", { text: "History" }));
    for (const v of vs.items.slice().reverse()) {
      out.append(h("details", { class: "card mb10", open: v.id === a.id ? "" : null },
        h("summary", {}, h("b", { text: v.id }), " ", pill(versionStatusText(v.status), v.status === "rejected" ? "bad" : v.status === "active" ? "ok" : "mute"), " ",
          h("span", { class: "muted", text: v.lexicon_terms + " words, " + v.priors + " priors, " + v.evidence_count + " evidence events" })),
        h("p", { class: "muted", text: v.gate ? v.gate.note : v.reason }),
        v.gate ? gateTable(v.gate.metrics) : null));
    }
    if (vs.items.length === 1) out.append(h("div", { class: "empty" }, "No improvement has been proposed yet. Correct roles in an investigation, then run a cycle."));
    out.append(h("h2", { text: "Honest limits" }), notice(LEARNING_LIMITS, ""));
  }
  mount(h("h1", { text: "Learning" }), h("p", { class: "sub", text: "ISOMORPH improves only from evidence you record. Every change is a version you can inspect and roll back." }), out, disclaimer());
  await draw();
}

// ---------------------------------------------------------------- settings
async function viewSettings() {
  document.title = "Settings | ISOMORPH";
  const [s, hl] = await Promise.all([api("GET", "/settings"), api("GET", "/health")]);
  const row = (k, v) => h("tr", {}, h("th", { text: k }), h("td", { class: "mono", text: String(v) }));
  mount(h("h1", { text: "Settings and status" }), h("p", { class: "sub", text: "Read-only. Change these with environment variables or CLI flags, then restart." }),
    h("div", { class: "card" }, h("table", {}, h("tbody", {},
      row("Version", s.version), row("Server status", hl.status), row("Database schema", hl.schema_version), row("Stored investigations", hl.runs),
      row("AI provider", s.provider), row("Data directory", s.home), row("Access token", s.auth_required ? "required" : "not required (local only)"),
      row("Max request size", s.max_body_bytes + " bytes"), row("Knowledge base", s.knowledge.systems + " systems in " + s.knowledge.domains + " domains")))),
    s.provider === "local" ? notice("The local provider is deterministic and offline. It reads keywords and sentence patterns, so unusual wording can be missed. Remote providers are optional and only used for the first stage.", "") : null,
    h("h2", { text: "Honest limits" }),
    h("ul", { class: "plain" },
      h("li", { text: "Perception is keyword and pattern based. It does not deeply understand prose." }),
      h("li", { text: "Text PDFs, .txt, .md and .csv uploads are read. Scanned PDFs, images and .json are stored but not interpreted." }),
      h("li", { text: "A hypothesis is simulated only with a model fitted to the parameters supplied for that problem. Four model families exist: flat strip cold rolling, capacitated network flow, a buffer store and feedback control of a lag plus dead time plant. Ideas no model covers (overload protection, dissipation, resource allocation) are reported as untested with what they would need." }),
      h("li", { text: "Parameters are entered on New discovery or on a run's Parameters tab. The models use only those values; nothing is filled in. The worked examples use illustrative inputs, not measurements." }),
      h("li", { text: "Runs execute in this server process. A restart marks interrupted runs as failed. Use Resume." }),
      h("li", { text: "This mode is single-user and local. Use ISOMORPH_TOKEN and a TLS proxy if you expose it." })),
    disclaimer());
}

route();
