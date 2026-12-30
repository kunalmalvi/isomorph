// ISOMORPH web UI. Vanilla ES modules, no build step, no network requests except to this server's /api/v1.
// All dynamic text is inserted with textContent or text nodes. innerHTML is never used.
import {
  STAGES, TERMINAL, PROVENANCE, DISCLAIMER, EXAMPLES, checkUpload, textFromUpload, errorMessage, parseSse, stageLabel,
  progressFraction, statusTone, scoreBand, fmtScore, fmtPercent, fmtTime, relTime, breakdownRows, layoutMapping,
  filterSystems, mergeHypotheses, parseRoute, LEARNING_LIMITS, gateRows, versionStatusText, correctableEntities, learnableTerm,
  PARAM_KINDS, PARAM_CONFIDENCES, PARAM_LIMITS, KIND_TEXT, specIndex, validateRecordRow, validateNetwork, formToParameters,
  parametersToForm, missingParameters, addMissingRows, provenanceText,
  domainInfo, glyphFromFingerprint, glyphGeometry, glyphText, layoutIsomorphism, placeLabels, groupShared, findingSegments, domainNoteText, featuredHeading, decisionRows,
  STAGE_SHORT, DOMAINS, project3d, manifoldGrid3d, filterAtlasItems, buildTransplantPlan, layoutTransplant, layoutTrajectoryChart, extractSliderSpecs,
  playbookFor, analogyBridge, STARTER_TEMPLATES, starterTemplateFor,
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
const reducedMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- design system components
// Domain chip: colour swatch plus a text label, so the domain is never shown by colour alone.
function domainChip(id, full = true) {
  const d = domainInfo(id);
  return h("span", { class: "chip " + d.cls, title: d.name }, h("span", { class: "abbr", text: d.abbr }), full ? h("span", { class: "dname", text: d.name }) : null);
}
// Outcome word with a symbol (shape and text carry the meaning, colour only repeats it).
// Drawn as SVG so the shapes render even where the system fonts lack these characters.
const OUTCOME_SYM = { supported: "✓", refuted: "✕", inconclusive: "≈", untested: "○" };
const SYM_PATH = { supported: "M2.5 6.5 5 9l4.5-6", refuted: "M3 3l6 6M9 3 3 9", inconclusive: "M2 4.6c1.3-1.2 2.7-1.2 4 0s2.7 1.2 4 0M2 8.2c1.3-1.2 2.7-1.2 4 0s2.7 1.2 4 0", untested: null };
function symIcon(o) {
  const el = svg("svg", { class: "symi", viewBox: "0 0 12 12", width: "12", height: "12", "aria-hidden": "true" });
  if (SYM_PATH[o]) el.append(svg("path", { d: SYM_PATH[o] }));
  else el.append(svg("circle", { cx: "6", cy: "6", r: "3.6" }));
  return el;
}
const OUTCOME_TONE = { supported: "ok", refuted: "bad", inconclusive: "warn", untested: "mute" };
const outcomePill = (o, prefix = "") => h("span", { class: "pill " + (OUTCOME_TONE[o] || "mute") }, symIcon(o), prefix + o);
function scoreBar(score, domain) {
  const f = Math.max(0, Math.min(1, (Number(score) || 0) / 100));
  return h("div", { class: "bar dc mbar " + domainInfo(domain).cls, role: "img", "aria-label": "score " + fmtScore(score) + " of 100", "data-fill": String(f) }, fill(f));
}

let schemaCache = null;
async function loadSchema() {
  if (!schemaCache) schemaCache = await api("GET", "/fingerprint-schema");
  return schemaCache;
}

// Structural fingerprint glyph. Shape: the 12 topological features as spokes. Ring: dynamics tags (ticks) and
// constraint tags (dots) at fixed angles, filled when present. Fill colour: the domain. See docs/design-system.md.
function glyphSvg(glyph, schema, domain, size = 48) {
  if (!glyph || !schema) return h("span", { class: "glyph-empty", role: "img", "aria-label": "No structural fingerprint yet" });
  const g = glyphGeometry(glyph, schema, size);
  const label = glyphText(glyph) + " Domain: " + domainInfo(domain).name + ".";
  const el = svg("svg", { class: "glyph " + domainInfo(domain).cls, width: size, height: size, viewBox: `0 0 ${size} ${size}`, role: "img", "aria-label": label },
    svg("title", {}, label), svg("circle", { class: "g-ring", cx: g.c, cy: g.c, r: g.ring }));
  if (size >= 80) for (const [x1, y1, x2, y2] of g.spokes) el.append(svg("line", { class: "g-spoke", x1, y1, x2, y2 }));
  el.append(svg("polygon", { class: "g-shape", points: g.points.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ") }));
  const k = size / 64;
  for (const m of g.marks) {
    if (!m.present) { el.append(svg("circle", { class: "g-off", cx: m.x.toFixed(1), cy: m.y.toFixed(1), r: (0.9 * k).toFixed(2) })); continue; }
    if (m.kind === "dynamic") {
      const dx = Math.cos(m.angle) * 3.2 * k, dy = Math.sin(m.angle) * 3.2 * k;
      el.append(svg("line", { class: "g-dyn", x1: (m.x - dx).toFixed(1), y1: (m.y - dy).toFixed(1), x2: (m.x + dx).toFixed(1), y2: (m.y + dy).toFixed(1) }, svg("title", {}, "dynamics: " + m.tag)));
    } else el.append(svg("circle", { class: "g-con", cx: m.x.toFixed(1), cy: m.y.toFixed(1), r: (2.3 * k).toFixed(2) }, svg("title", {}, "constraint: " + m.tag)));
  }
  return el;
}
function glyphLegend(glyph, schema, domain) {
  return h("div", { class: "glyph-legend" }, glyphSvg(glyph, schema, domain, 120),
    h("div", {}, h("p", { class: "eyebrow", text: "Structural fingerprint" }),
      h("ul", {},
        h("li", { text: "Shape: 12 graph features from the fingerprint (size, density, degrees, cycles, loops, depth, betweenness, motifs), clockwise from the top." }),
        h("li", { text: "Ticks: dynamics tags present (" + (glyph.dynamics.join(", ").replace(/_/g, " ") || "none") + ")." }),
        h("li", { text: "Dots: constraint tags present (" + (glyph.constraints.join(", ").replace(/_/g, " ") || "none") + ")." }),
        h("li", { text: "Colour: the domain (" + domainInfo(domain).name + ")." }))));
}

const trunc = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
// The isomorphism view: the problem's structure (left) and the analog's structure (right), each relationship an arc on
// the outer side, and each recorded element mapping a link between the two. Everything drawn comes from the stored
// structural model, the knowledge-base graph and the mapping the engine recorded.
function isoView(problem, analog, mapping, info, opts = {}) {
  const narrow = (opts.width || window.innerWidth) < 640;
  const cfg = narrow ? { pill: 124, gap: 40, arc: 24, rowH: 30 } : { pill: 172, gap: 150, arc: 60, rowH: 30 };
  const g = layoutIsomorphism(problem, analog, mapping, Object.assign(cfg, opts.maxUnmapped !== undefined ? { maxUnmapped: opts.maxUnmapped } : {}));
  const chars = Math.floor((cfg.pill - 22) / (narrow ? 7.3 : 6.6));
  const pd = domainInfo(info.problemDomain), ad = domainInfo(info.analogDomain);
  const label = "Problem structure (" + (problem.nodes || []).length + " elements, " + (problem.edges || []).length + " relationships) next to " + info.analogName +
    " (" + ad.name + ", " + (analog.nodes || []).length + " elements). " + g.pairs + " element pairs mapped; " + g.preserved + " of " + g.problemEdges + " relationships preserved.";
  const statusEl = h("div", { class: "iso-status", "aria-live": "polite", text: "Hover or focus any element to inspect its cross-domain correspondence." });
  const pairL = {}, pairR = {};
  for (const l of g.links) { pairL[l.from] = l.to; pairR[l.to] = l.from; }

  function buildAlignSvg() {
    const el = svg("svg", { class: "isograph" + (narrow ? " narrow" : "") + (opts.animate && !reducedMotion() ? " iso-draw" : ""), viewBox: `0 0 ${g.width} ${g.height}`, role: "img", "aria-label": label, "data-labels": "1" });
    el.append(svg("title", {}, label));
    el.append(svg("defs", {}, ["L", "R"].map((side) => svg("marker", { id: "iso-ar-" + side + (opts.uid || ""), viewBox: "0 0 8 8", refX: "7", refY: "4", markerWidth: "5", markerHeight: "5", orient: "auto-start-reverse" },
      svg("path", { d: "M0,0 L8,4 L0,8 z", class: "net-arrow" })))));
    const gl = svg("g", { class: pd.cls }), gr = svg("g", { class: ad.cls });
    const nodeEls = [], arcEls = [], linkEls = [];
    for (const a of g.arcs) {
      const p = svg("path", { class: "iso-arc " + a.status, d: a.d, "marker-end": `url(#iso-ar-${a.side}${opts.uid || ""})`, "data-side": a.side, "data-src": a.source, "data-dst": a.target },
        svg("title", {}, a.source + " " + (a.relation || "").replace(/_/g, " ") + " " + a.target + " (" + a.status + ")"));
      arcEls.push(p);
      (a.side === "L" ? gl : gr).append(p);
    }
    const gm = svg("g", {});
    for (const l of g.links) {
      const ln = svg("line", { class: "iso-link", x1: l.x1 + 2, x2: l.x2 - 2, y1: l.y, y2: l.y, "stroke-width": (1.2 + 3.5 * l.score).toFixed(2), "stroke-opacity": (0.45 + 0.55 * l.score).toFixed(2), "data-from": l.from, "data-to": l.to },
        svg("title", {}, l.from + " maps to " + l.to + ", pair score " + fmtScore(l.score, 2)));
      linkEls.push(ln);
      gm.append(ln);
      if (!narrow) {
        const midX = (l.x1 + l.x2) / 2;
        gm.append(
          svg("rect", { class: "iso-score-bg", x: (midX - 17).toFixed(1), y: (l.y - 14.5).toFixed(1), width: 34, height: 14, rx: 4 }),
          svg("text", { class: "iso-score", x: midX.toFixed(1), y: (l.y - 4.5).toFixed(1), "text-anchor": "middle" }, fmtScore(l.score, 2)));
      }
    }
    const focusNode = (side, id, nodeLabel, role, mapped) => {
      el.classList.add("has-focus");
      const otherId = side === "L" ? pairL[id] : pairR[id];
      const otherSide = side === "L" ? "R" : "L";
      for (const n of nodeEls) {
        const s = n.getAttribute("data-side"), i = n.getAttribute("data-id");
        n.classList.toggle("is-hi", (s === side && i === id) || (Boolean(otherId) && s === otherSide && i === otherId));
      }
      for (const ln of linkEls) {
        const match = (side === "L" && ln.getAttribute("data-from") === id) || (side === "R" && ln.getAttribute("data-to") === id);
        ln.classList.toggle("is-hi", match);
      }
      for (const a of arcEls) {
        const s = a.getAttribute("data-side"), sr = a.getAttribute("data-src"), ds = a.getAttribute("data-dst");
        const direct = s === side && (sr === id || ds === id);
        const twin = otherId && s === otherSide && (sr === otherId || ds === otherId);
        a.classList.toggle("is-hi", Boolean(direct || twin));
      }
      statusEl.textContent = nodeLabel + (role ? " [" + role + "]" : "") + (mapped && otherId ? " <-> mapped to " + otherId : " (no analog counterpart)");
    };
    const clearFocus = () => {
      el.classList.remove("has-focus");
      for (const x of nodeEls.concat(linkEls, arcEls)) x.classList.remove("is-hi");
      statusEl.textContent = "Hover or focus any element to inspect its cross-domain correspondence.";
    };
    for (const n of g.nodes) {
      const grp = svg("g", { class: "iso-node" + (n.mapped ? "" : " un"), transform: `translate(${n.x},${n.y - 11})`, tabindex: "0", "data-side": n.side, "data-id": n.id },
        svg("title", {}, n.label + " (" + (n.role || "no role") + ")" + (n.mapped ? "" : ", not mapped")),
        svg("rect", { width: n.w, height: 22, rx: 6 }),
        svg("circle", { class: "iso-role-dot", cx: 10, cy: 11, r: 2.6 }),
        svg("text", { x: 17, y: 15 }, trunc(n.label, chars)));
      grp.addEventListener("mouseenter", () => focusNode(n.side, n.id, n.label, n.role, n.mapped));
      grp.addEventListener("focus", () => focusNode(n.side, n.id, n.label, n.role, n.mapped));
      grp.addEventListener("mouseleave", clearFocus);
      grp.addEventListener("blur", clearFocus);
      nodeEls.push(grp);
      (n.side === "L" ? gl : gr).append(grp);
    }
    el.append(gl, gr, gm);
    el.style.maxWidth = Math.round(g.width * (opts.scale || 1.15)) + "px";
    return el;
  }

  function buildGraftView() {
    const t = layoutTransplant(problem, analog, mapping, { width: 660, rowH: 34, pill: 185 });
    const tg = svg("svg", { class: "isograph", viewBox: `0 0 ${t.width} ${t.height}`, role: "img", "data-labels": "1",
      "aria-label": "Structural transplant: " + t.plan.graftedNodes.length + " analog elements and " + t.plan.graftedEdges.length + " couplings grafted onto your problem." },
      svg("defs", {}, svg("marker", { id: "iso-ar-G" + (opts.uid || ""), viewBox: "0 0 8 8", refX: "7", refY: "4", markerWidth: "5", markerHeight: "5", orient: "auto-start-reverse" },
        svg("path", { d: "M0,0 L8,4 L0,8 z", class: "net-arrow" }))));
    const gg = svg("g", { class: pd.cls });
    for (const a of t.arcs) {
      gg.append(svg("path", { class: a.grafted ? "graft-edge" : "iso-arc", d: a.d, "marker-end": `url(#iso-ar-G${opts.uid || ""})` },
        svg("title", {}, a.source + " " + (a.relation || "").replace(/_/g, " ") + " " + a.target + (a.grafted ? " (grafted from " + info.analogName + ")" : ""))));
    }
    for (const n of t.nodes) {
      const grp = svg("g", { class: "iso-node" + (n.grafted ? " graft-node" : (n.mapped ? "" : " un")), transform: `translate(${n.x},${n.y - 11})` },
        svg("title", {}, (n.grafted ? "[Grafted mechanism] " : "") + n.label + " (" + (n.role || "no role") + ")"),
        svg("rect", { width: n.w, height: 22, rx: 6 }),
        svg("circle", { class: "iso-role-dot", cx: 10, cy: 11, r: 2.6 }),
        svg("text", { x: 17, y: 15 }, trunc((n.grafted ? "+ " : "") + n.label, 21)));
      gg.append(grp);
    }
    tg.append(gg);
    tg.style.maxWidth = Math.round(t.width * 1.1) + "px";
    const note = h("p", { class: "graft-note", text: t.plan.totalAdded
      ? ("Structural transplant overlays " + t.plan.graftedNodes.length + " missing elements and " + t.plan.graftedEdges.length +
         " feedback/control arcs from " + info.analogName + " onto your problem's mapped anchors (verify empirically).")
      : "Every analog element neighbor is already mapped or present; no missing mechanism element to graft." });
    return h("div", {}, note, tg);
  }

  const stageHost = h("div", {}, buildAlignSvg());
  let modeBar = null;
  if (opts.allowTransplant) {
    let mode = "align";
    const bAlign = h("button", { type: "button", class: "iso-tab", "aria-pressed": "true", text: "Side-by-side mapping" });
    const bGraft = h("button", { type: "button", class: "iso-tab", "aria-pressed": "false", text: "Structural transplant (graft)" });
    const switchMode = (m) => {
      if (mode === m) return;
      mode = m;
      bAlign.setAttribute("aria-pressed", String(m === "align"));
      bGraft.setAttribute("aria-pressed", String(m === "graft"));
      clear(stageHost);
      if (m === "align") {
        stageHost.append(buildAlignSvg());
        statusEl.textContent = "Hover or focus any element to inspect its cross-domain correspondence.";
      } else {
        stageHost.append(buildGraftView());
        statusEl.textContent = "Dashed emerald elements show structural additions transferred from " + info.analogName + ".";
      }
    };
    bAlign.onclick = () => switchMode("align");
    bGraft.onclick = () => switchMode("graft");
    modeBar = h("div", { class: "iso-bar" },
      h("div", { class: "iso-tabs", role: "group", "aria-label": "Graph view mode" }, bAlign, bGraft));
  }

  const list = opts.compact ? null : h("details", { class: "more" }, h("summary", { text: "Mapping as text" }),
    g.pairs ? h("ul", { class: "plain" }, (mapping.node_pairs || []).map(([s, t, sc]) => h("li", {}, h("span", { class: "mono", text: s + " <-> " + t }), h("span", { class: "muted", text: " pair score " + fmtScore(sc, 2) }))))
      : h("p", { class: "muted", text: "No element pairs were recorded." }));
  const hiddenNote = g.hiddenL || g.hiddenR
    ? h("p", { class: "iso-empty", text: opts.compact
      ? ("+" + (g.hiddenL + g.hiddenR) + " additional unmapped elements available in Matches.")
      : ([g.hiddenL ? g.hiddenL + " more problem elements" : "", g.hiddenR ? g.hiddenR + " more analog elements" : ""].filter(Boolean).join(" and ") +
         " without a counterpart are not drawn here; the investigation's Matches tab shows the full structures.") })
    : null;
  const isoKey = opts.compact ? null : h("div", { class: "iso-key", "aria-hidden": "true" },
    h("span", {}, h("i", { class: "link" }), "mapped pair (width = pair score)"),
    h("span", {}, h("i"), "relationship kept by the mapping"),
    h("span", {}, h("i", { class: "dash" }), "relationship not carried over"),
    h("span", { text: "dashed box = element without a counterpart" }));
  return h("figure", { class: "iso m0" },
    h("figcaption", { class: "iso-head" },
      h("div", {}, h("span", { class: "eyebrow", text: info.problemTitle || "Your problem" }), domainChip(info.problemDomain),
        info.domainNote ? h("span", { class: "dnote", text: info.domainNote }) : null),
      h("div", { class: "mid num", text: g.pairs + " pairs · " + g.preserved + "/" + g.problemEdges + " relations kept" }),
      h("div", { class: "right" }, h("b", { text: info.analogName }), domainChip(info.analogDomain))),
    modeBar, stageHost, statusEl,
    hiddenNote,
    g.pairs ? null : h("p", { class: "iso-empty", text: "No problem element maps onto this analog: every role-compatible pair was rejected because its relationships disagree. The two structures are shown without links." }),
    isoKey,
    list);
}
function structureView(graph, domain, name) {
  const g = layoutIsomorphism(graph, { nodes: [], edges: [] }, null, { single: true, pill: 200, arc: 70, rowH: 30 });
  const d = domainInfo(domain);
  const el = svg("svg", { class: "isograph", viewBox: `0 0 ${g.width} ${g.height}`, role: "img", "data-labels": "1",
    "aria-label": name + ": " + (graph.nodes || []).length + " elements and " + (graph.edges || []).length + " relationships" },
    svg("defs", {}, svg("marker", { id: "iso-ar-S", viewBox: "0 0 8 8", refX: "7", refY: "4", markerWidth: "5", markerHeight: "5", orient: "auto-start-reverse" }, svg("path", { d: "M0,0 L8,4 L0,8 z", class: "net-arrow" }))));
  const gg = svg("g", { class: d.cls });
  for (const a of g.arcs) gg.append(svg("path", { class: "iso-arc", d: a.d, "marker-end": "url(#iso-ar-S)" }, svg("title", {}, a.source + " " + (a.relation || "").replace(/_/g, " ") + " " + a.target)));
  for (const n of g.nodes.filter((x) => x.side === "L")) {
    gg.append(svg("g", { class: "iso-node", transform: `translate(${n.x},${n.y - 11})` }, svg("title", {}, n.label + " (" + (n.role || "no role") + ")"),
      svg("rect", { width: n.w, height: 22, rx: 6 }), svg("text", { x: 8, y: 15 }, trunc(n.label + (n.role ? " · " + n.role : ""), 28))));
  }
  el.append(gg);
  el.style.maxWidth = Math.round(g.width * 1.1) + "px";
  return el;
}

/** Facts for the run summary sentence, read from the stored stage outputs. */
function runFacts(rn) {
  const out = (name) => { const s = rn.stages.find((x) => x.name === name); return s && s.status === "done" ? s.output : null; };
  const m = out("structural_matching"), v = out("validation");
  const top = m && m.matches && m.matches.length ? m.matches[0] : null;
  let outcomes = null;
  if (v) {
    outcomes = { supported: 0, refuted: 0, inconclusive: 0, untested: 0 };
    for (const x of v.validations || []) if (x.outcome in outcomes) outcomes[x.outcome] += 1;
  }
  return { status: rn.status, top_match: top ? { system_id: top.system_id, system_name: top.system_name, domain: top.domain, score: top.score } : null, outcomes,
    stages_done: rn.stages.filter((s) => s.status === "done").length, stages_total: rn.stages.length };
}
const segments = (segs) => segs.map(([t, b]) => (b ? h("b", { text: t }) : t));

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
  if (typeof window.__ISOMORPH_TRANSPORT === "function") {
    const out = await window.__ISOMORPH_TRANSPORT(method, path, body, Boolean(raw));
    if (!out) throw new ApiError(0, null);
    if (out.status === 204) return null;
    if (out.status >= 400) throw new ApiError(out.status, out.body);
    return out.body;
  }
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
  if (typeof window.__ISOMORPH_TRANSPORT === "function") {
    const buf = new Uint8Array(await f.arrayBuffer());
    const out = await window.__ISOMORPH_TRANSPORT("UPLOAD", "/uploads?filename=" + encodeURIComponent(f.name), { name: f.name, bytes: buf }, false);
    if (!out) throw new ApiError(0, null);
    if (out.status >= 400) throw new ApiError(out.status, out.body);
    return out.body;
  }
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
  window.scrollTo(0, 0);
  mount(loading());
  document.title = "ISOMORPH";
  try {
    if (r.name === "home") await viewHome();
    else if (r.name === "new") await viewNew();
    else if (r.name === "atlas") await viewAtlas(r);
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

async function startRun(text, title, parameters, config) {
  const body = { text, title };
  if (parameters) body.parameters = parameters;
  if (config) body.config = config;
  const res = await api("POST", "/discoveries", body);
  location.hash = "#/run/" + res.id + "/progress";
}

function exampleMeta(ex) {
  const p = ex.parameters || {};
  const nrec = (p.records || []).length + (p.network ? (p.network.nodes || []).filter((n) => n.type !== "junction").length + (p.network.edges || []).length : 0);
  return [pill(nrec + " parameters" + (p.network ? " + network" : "")), ex.illustrative ? pill("illustrative inputs", "warn") : pill("labelled records", "run")];
}
const firstSentence = (t) => { const m = String(t || "").match(/^.*?[.!?](\s|$)/); return (m ? m[0] : String(t || "")).trim(); };

const SANDBOX_PRESETS = [
  {
    label: "Cafe morning rush",
    title: "Keep a cafe line moving during morning rush",
    text: "Customers arrive in bursts into a line waiting for baristas. Long waits cause impatient retries and counter backlog that slow down orders even further. Adding an express pre-order lane and queue limit prevents morning rush collapse.",
    params: (exMap) => exMap.checkout_queue_demo && exMap.checkout_queue_demo.parameters,
  },
  {
    label: "API / checkout retry storm",
    title: "Prevent retry-storm collapse in a checkout connection pool",
    text: "Our checkout page slows down at peak because requests queue behind a single database connection pool. Retries lengthen the queue when requests time out. The goal is to keep response latency low and preserve goodput.",
    params: (exMap) => exMap.checkout_queue_demo && exMap.checkout_queue_demo.parameters,
  },
  {
    label: "Cooling / HVAC swings",
    title: "Stop office HVAC cooling from oscillating too hot and cold",
    text: "A heating plant supplies heat to room air while outside cold disturbs room temperature. A temperature sensor measures room heat and signals the controller to adjust the boiler. Closing the feedback loop with fast disturbance sensing holds room temperature near target.",
    params: (exMap) => exMap.office_heating_demo && exMap.office_heating_demo.parameters,
  },
  {
    label: "Marketing budget split",
    title: "Allocate limited budget across diminishing channels",
    text: "Our marketing budget divides limited dollars across six growth channels. Early spending on top campaigns yields high signups, while flooding one saturated channel hits diminishing returns and wastes money. Moving spend proportionally from saturated channels toward underserved channels raises total return.",
    params: () => ({
      records: [
        { name: "budget", nominal: 100000, low: 90000, high: 110000, unit: "USD", kind: "user_input", confidence: "high", source: "illustrative preset input" },
        { name: "num_uses", nominal: 6, low: 6, high: 6, unit: "uses", kind: "user_input", confidence: "high", source: "illustrative preset input" },
        { name: "top_marginal_gain", nominal: 40, low: 35, high: 45, unit: "points", kind: "user_input", confidence: "medium", source: "illustrative preset input" },
        { name: "decay_ratio", nominal: 0.72, low: 0.65, high: 0.8, unit: "-", kind: "user_input", confidence: "medium", source: "illustrative preset input" },
        { name: "saturation_scale", nominal: 25000, low: 20000, high: 30000, unit: "USD", kind: "user_input", confidence: "medium", source: "illustrative preset input" },
        { name: "min_utility", nominal: 120, low: 120, high: 120, unit: "points", kind: "user_input", confidence: "high", source: "illustrative preset input" },
      ],
    }),
  },
];

async function viewHome() {
  const [ov, schema, exr] = await Promise.all([api("GET", "/overview?recent=8"), loadSchema(), api("GET", "/examples").catch(() => ({ items: [] }))]);
  document.title = "Investigations | ISOMORPH";
  const order = ["checkout_queue_demo", "office_heating_demo", "water_network_demo", "milk_buffer_demo", "coffee_cooling_demo", "roller_strip_demo"];
  const examples = exr.items.slice().sort((a, b) => {
    const ia = order.indexOf(a.id), ib = order.indexOf(b.id);
    return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
  });
  const exMap = Object.fromEntries(exr.items.map((x) => [x.id, x]));
  const valueStrip = h("section", { class: "value-strip", "aria-label": "What ISOMORPH does" },
    h("p", {}, h("b", { text: "Structural analog solver: " }), "Describe any real queue, cost, feedback, or failure problem. ISOMORPH maps its causal graph against 111 cross-domain systems and tests transferred fixes by simulation."),
    h("div", { class: "value-steps" }, h("span", { text: "1. Extract graph" }), h("span", { text: "2. Match 111 systems" }), h("span", { text: "3. Live What-If sim" })));
  const hero = h("section", { class: "hero", "aria-labelledby": "hero-h" });
  const stats = h("div");
  const sandbox = h("section", { class: "sandbox-card", "aria-labelledby": "sb-h" });
  const runs = h("section", { class: "section", "aria-labelledby": "runs-h" });
  const exs = h("section", { class: "section", "aria-labelledby": "ex-h" });
  let featuredId = undefined;
  let activePreset = null;

  const sbTitle = h("input", { type: "text", id: "sb-title", placeholder: "Optional investigation title" });
  const sbText = h("textarea", { id: "sb-text", rows: "3", placeholder: "Describe any real bottleneck, queue spike, cost limit, or feedback failure in plain sentences..." });
  const sbMsg = h("div", { "aria-live": "polite" });
  const sbGo = h("button", { type: "submit", class: "primary", text: "Analyse & simulate" });
  const presetBtns = [];
  sbText.addEventListener("input", () => {
    if (activePreset && sbText.value !== activePreset.text) {
      activePreset = null;
      for (const b of presetBtns) b.setAttribute("aria-pressed", "false");
    }
  });
  sandbox.append(
    h("div", { class: "row spread" },
      h("h2", { id: "sb-h", class: "m0", text: "Instant problem lab" }),
      h("span", { class: "muted", text: "Pick a real-world scenario or paste your own prose" })),
    h("div", { class: "sandbox-presets" }, SANDBOX_PRESETS.map((p) => {
      const btn = h("button", { type: "button", class: "preset-chip", "aria-pressed": "false", text: p.label, onclick: () => {
        activePreset = p;
        sbTitle.value = p.title;
        sbText.value = p.text;
        for (const b of presetBtns) b.setAttribute("aria-pressed", String(b === btn));
        sbText.focus();
      } });
      presetBtns.push(btn);
      return btn;
    })),
    h("form", { onsubmit: async (e) => {
      e.preventDefault();
      clear(sbMsg);
      if (sbText.value.trim().length < 20) return sbMsg.append(notice("Write at least a couple of sentences so structure can be extracted.", "warn"));
      const wasmBooting = typeof window.__ISOMORPH_WASM_READY === "function" && !window.__ISOMORPH_WASM_READY();
      sbGo.disabled = true;
      sbGo.textContent = wasmBooting ? "Booting engine..." : "Analysing...";
      if (wasmBooting) sbMsg.append(notice("Initializing in-browser Python engine (~4s first load), running analysis automatically...", "run"));
      const presetParams = activePreset && activePreset.params ? activePreset.params(exMap) : undefined;
      try { await startRun(sbText.value, sbTitle.value.trim(), presetParams); }
      catch (err) { sbGo.disabled = false; sbGo.textContent = "Analyse & simulate"; clear(sbMsg); sbMsg.append(notice(err.message, "bad")); }
    } },
      h("div", { class: "sandbox-row" }, sbText, h("div", { class: "sandbox-side" }, sbTitle, sbGo)),
      h("p", { class: "sandbox-tip" }, h("b", { text: "Tip: " }), "Name what arrives, where items wait or accumulate, and what breaks or triggers retries (e.g. 'customers queue behind servers; slow waits trigger repeat requests')."),
      sbMsg));

  function drawHero(d) {
    const f = d.featured;
    if (f && f.run_id === featuredId) return;
    featuredId = f ? f.run_id : null;
    clear(hero);
    if (f) {
      const href = "#/run/" + encodeURIComponent(f.run_id) + "/matches";
      const fh = featuredHeading(f);
      const latest = f.selection && f.selection.latest;
      const bridge = analogyBridge(f.match.system_name, f.match.domain, f.match.mapping, f.problem_graph && f.problem_graph.nodes, f.analog_graph && f.analog_graph.nodes);
      append(hero, [
        h("div", {},
          h("p", { class: "eyebrow", text: fh.eyebrow }),
          h("h1", { id: "hero-h", text: f.title }),
          h("p", { class: "finding" }, segments(findingSegments(f.summary))),
          bridge ? h("p", { class: "playbook-note", text: bridge }) : null,
          fh.note ? h("p", { class: "notice warn feature-note", "data-feature-kind": f.selection.kind, text: fh.note }) : null,
          latest && latest.run_id !== f.run_id ? h("p", { class: "muted" }, h("a", { href: "#/run/" + encodeURIComponent(latest.run_id) + "/matches", text: "Open newest investigation instead" })) : null,
          h("div", { class: "hero-actions" },
            h("a", { class: "btn primary", href, text: "Inspect mapping & validation" }),
            h("a", { class: "btn", href: "#/atlas/" + encodeURIComponent(f.run_id), text: "3D DNA Atlas" }))),
        isoView(f.problem_graph, f.analog_graph, f.match.mapping,
          { problemDomain: f.query_domain, domainNote: domainNoteText(f.domain), analogDomain: f.match.domain, analogName: f.match.system_name, problemTitle: "Your problem" }, { animate: true, uid: "hero", maxUnmapped: 2, compact: true, width: hero.clientWidth * 0.58 || window.innerWidth })]);
    } else {
      append(hero, [
        h("div", {},
          h("p", { class: "eyebrow", text: "Cross-domain structural discovery" }),
          h("h1", { id: "hero-h", text: "Find systems in other fields that share your problem's structure." }),
          h("p", { class: "lead muted", text: "ISOMORPH turns a problem description into a graph of roles and relationships, searches " +
            d.knowledge.systems + " curated systems in " + d.knowledge.domains + " domains for the same shape, and turns the closest analogs into hypotheses you can test." }),
          h("div", { class: "hero-actions" },
            h("a", { class: "btn primary", href: "#/new", text: "Describe a problem" }),
            h("a", { class: "btn", href: "#/atlas", text: "Explore 3D DNA Atlas" }))),
        h("div", { class: "iso empty" },
          h("h3", { text: "No finished investigation yet" }),
          h("p", { class: "muted", text: "When one finishes, its structure and the closest analog's structure appear here side by side, joined by the element mappings the engine recorded. Run a worked example below to see one." }))]);
    }
  }
  function drawStats(d) {
    const c = d.counts, hy = c.hypotheses;
    const cell = (key, n, label, tone, sym) => h("div", { class: "stat " + (tone || ""), "data-count": key },
      h("b", { class: "num" }, sym ? symIcon(key) : null, String(n)), h("span", { text: label }));
    clear(stats);
    stats.append(h("div", { class: "stats", role: "group", "aria-label": "Totals across all investigations" },
      cell("investigations", c.investigations, c.investigations === 1 ? "investigation" : "investigations"),
      cell("supported", hy.supported, "hypotheses supported in simulation", "ok", OUTCOME_SYM.supported),
      cell("refuted", hy.refuted, "refuted", "bad", OUTCOME_SYM.refuted),
      cell("inconclusive", hy.inconclusive, "inconclusive", "warn", OUTCOME_SYM.inconclusive),
      cell("untested", hy.untested, "untested", "mute", OUTCOME_SYM.untested),
      cell("experiments", c.experiments, "experiments run with a fitted model")));
  }
  function drawRuns(d) {
    clear(runs);
    runs.append(h("div", { class: "section-head" }, h("h2", { id: "runs-h", text: "Recent investigations" }),
      d.counts.investigations > d.recent.length ? h("span", { class: "muted", text: "Showing the " + d.recent.length + " newest of " + d.counts.investigations }) : null));
    if (!d.recent.length) {
      runs.append(h("div", { class: "empty" }, h("h3", { text: "Nothing here yet" }),
        h("p", { class: "muted", text: "Investigations you start appear here with their status, closest analog and structural fingerprint." })));
      return;
    }
    runs.append(h("div", { class: "runs" }, d.recent.map((r) => {
      const t = r.top_match;
      const active = !TERMINAL.includes(r.status);
      return h("a", { class: "runrow", href: "#/run/" + encodeURIComponent(r.id) + "/" + (r.status === "done" ? "matches" : "progress"), "data-run": r.id },
        glyphSvg(r.glyph, schema, r.query_domain, 48),
        h("div", {}, h("div", { class: "rt", text: r.title }),
          h("div", { class: "rmeta" }, pill((active ? r.stages_done + "/" + r.stages_total + " " : "") + r.status, statusTone(r.status)),
            r.query_domain ? domainChip(r.query_domain, false) : null,
            domainNoteText(r.domain) ? h("span", { class: "dnote", title: domainNoteText(r.domain), text: "domain uncertain" }) : null,
            r.outcomes ? h("span", { class: "num" }, ["supported", "refuted", "inconclusive", "untested"].filter((o) => r.outcomes[o]).map((o) =>
              h("span", { class: "oc " + OUTCOME_TONE[o], title: r.outcomes[o] + " " + o }, symIcon(o), h("span", { class: "vh", text: " " + o + " " }), String(r.outcomes[o])))) : null,
            h("span", { title: fmtTime(r.created_at), text: relTime(r.created_at) }))),
        h("div", { class: "rtop" }, t ? [h("span", { class: "muted", text: "closest analog" }), h("span", { class: "nm", text: t.system_name }), domainChip(t.domain)]
          : h("span", { class: "muted", text: r.status === "done" ? "no analog passed the filters" : "matching not finished" })),
        h("div", { class: "rscore" }, t ? [fmtScore(t.score), h("small", { text: scoreBand(t.score) })] : h("small", { text: "no score" })));
    })));
  }
  function drawExamples() {
    clear(exs);
    exs.append(h("div", { class: "section-head" }, h("h2", { id: "ex-h", text: "Worked examples" }),
      h("span", { class: "muted", text: "One click runs the whole pipeline on a real problem text with its labelled parameters." })));
    if (!examples.length) { exs.append(notice("The server returned no worked examples (data/demo).", "warn")); return; }
    exs.append(h("div", { class: "examples" }, examples.map((ex) =>
      h("button", { type: "button", class: "excard", id: ex.id === DEMO_ID ? "demo" : null, "data-start-example": ex.id, onclick: async (e) => {
        const b = e.currentTarget;
        b.disabled = true;
        try { await startRun(ex.statement, ex.title, ex.parameters); } catch (err) { b.disabled = false; toast(err.message, "bad"); }
      } },
        h("b", { text: ex.title }), h("span", { class: "ex-text", text: firstSentence(ex.statement) }),
        h("span", { class: "ex-meta" }, exampleMeta(ex)), h("span", { class: "ex-go", text: "Run this example" })))));
  }
  mount(valueStrip, hero, sandbox, stats, runs, exs, disclaimer());
  const draw = (d) => { drawHero(d); drawStats(d); drawRuns(d); };
  draw(ov);
  drawExamples();
  let last = ov;
  const timer = setInterval(async () => {
    try {
      const d = await api("GET", "/overview?recent=8");
      if (d.recent.some((i) => !TERMINAL.includes(i.status)) || last.recent.some((i) => !TERMINAL.includes(i.status)) || d.counts.investigations !== last.counts.investigations) draw(d);
      last = d;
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
  const file = h("input", { type: "file", id: "file", accept: ".txt,.md,.json" });
  const fileName = h("span", { class: "fname", "aria-live": "polite", text: "No file chosen" });
  file.addEventListener("change", async () => {
    clear(msg);
    const f = file.files[0];
    fileName.textContent = f ? f.name : "No file chosen";
    if (!f) return;
    const bad = checkUpload(f.name, f.size);
    if (bad) return msg.append(notice(bad, "warn"));
    try {
      text.value = textFromUpload(f.name, await f.text());
      if (!title.value) title.value = f.name.replace(/\.[^.]+$/, "");
      text.dispatchEvent(new Event("input"));
    } catch (e) { msg.append(notice(e.message, "warn")); }
  });
  const serverFile = h("input", { type: "file", id: "serverfile", accept: ".pdf,.csv,.png,.jpg,.jpeg" });
  const serverName = h("span", { class: "fname", "aria-live": "polite", text: "No file chosen" });
  const serverMsg = h("div");
  serverFile.addEventListener("change", async () => {
    clear(serverMsg);
    const f = serverFile.files[0];
    serverName.textContent = f ? f.name : "No file chosen";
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
  const [models, settings] = await Promise.all([loadModels(), api("GET", "/settings").catch(() => ({ provider: "local", providers: [] }))]);
  const providers = settings.providers || [];
  const providerSel = h("select", { id: "provider-sel" },
    providers.length
      ? providers.map((p) => h("option", {
        value: p.name,
        selected: p.name === settings.provider ? "" : null,
        text: p.name + " (" + (p.configured ? "ready" : "API key not set") + ") - " + (p.note || ""),
      }))
      : [h("option", { value: "local", text: "local (deterministic, offline)" })]);
  const providerHint = h("span", { class: "hint", text: "Offline engine is deterministic; remote providers enrich stage 1 only and label extractions ai_hypothesis." });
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
  const exButtons = [];
  const pick = (t, ti, p, label, illustrative) => (e) => {
    text.value = t; title.value = ti; text.dispatchEvent(new Event("input")); setParams(p, label, illustrative);
    for (const b of exButtons) b.setAttribute("aria-pressed", String(b === e.currentTarget));
    text.focus();
  };
  const examples = h("div", { class: "exlist" },
    serverExamples.map((ex) => {
      const b = h("button", { type: "button", class: "excard", "aria-pressed": "false", "data-example": ex.id, onclick: pick(ex.statement, ex.title, ex.parameters, "data/demo (" + ex.id + ")", ex.illustrative) },
        h("b", { text: ex.title }), h("span", { class: "ex-text", text: firstSentence(ex.statement) }), h("span", { class: "ex-meta" }, exampleMeta(ex)));
      exButtons.push(b);
      return b;
    }),
    EXAMPLES.map((ex) => {
      const b = h("button", { type: "button", class: "excard", "aria-pressed": "false", onclick: pick(ex.text, ex.title, null) },
        h("b", { text: ex.title }), h("span", { class: "ex-text", text: firstSentence(ex.text) }), h("span", { class: "ex-meta" }, pill("text only, no parameters")));
      exButtons.push(b);
      return b;
    }));
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault();
    clear(msg);
    if (text.value.trim().length < 20) return msg.append(notice("Write at least a couple of sentences so there is structure to analyse.", "warn"));
    if (editor.errors().length) { paramDetails.open = true; return msg.append(notice("Some parameter records are not valid; see the list above the upload section.", "warn")); }
    go.disabled = true; go.textContent = "Starting...";
    try {
      const prov = providerSel.value || "local";
      await startRun(text.value, title.value.trim(), hasParams(editor.form) || editor.form.note ? formToParameters(editor.form) : null, { provider: prov });
    }
    catch (err) { go.disabled = false; go.textContent = "Run analysis"; msg.append(notice(err.message, "bad")); }
  } },
    h("label", { for: "title", text: "Name" }), title,
    h("label", { for: "text", text: "Problem description" }), text,
    h("div", { class: "row spread" }, h("span", { class: "hint", text: "The default engine reads keywords and sentence patterns. It does not understand free-form prose deeply." }), count),
    h("label", { for: "provider-sel", text: "Stage 1 perception engine" }), providerSel, providerHint,
    paramDetails,
    h("div", { class: "uploads" },
      h("div", { class: "card" }, h("h3", { text: "Read a text file here" }),
        h("p", { class: "hint", text: ".txt, .md or .json (a \"statement\" or \"text\" field), up to 200 KB. The text is put into the description above." }),
        fileControl(file, "Choose a text file", fileName), msg),
      h("div", { class: "card" }, h("h3", { text: "Let the server read a PDF, CSV or image" }),
        h("p", { class: "hint", text: "Text PDFs and CSV files are read. Scanned PDFs and images are not interpreted (no OCR). The result says what was read." }),
        fileControl(serverFile, "Choose a PDF, CSV or image", serverName), serverMsg)),
    h("div", { class: "row mt16" }, go, h("span", { class: "hint m0", text: "Runs all nine stages and opens the investigation." })));
  mount(h("p", { class: "eyebrow", text: "New discovery" }), h("h1", { text: "Describe a problem" }),
    h("p", { class: "sub", text: "Plain sentences about what the parts are and how they act on each other. ISOMORPH extracts that structure and searches other domains for systems with the same shape." }),
    h("div", { class: "newgrid" }, form, h("aside", { "aria-labelledby": "ex-h2" }, h("h2", { id: "ex-h2", text: "Start from an example" }),
      h("p", { class: "hint", text: "Loads the text, and for worked examples the labelled parameters, into the form. Nothing runs until you press Run analysis." }), examples)),
    disclaimer());
  text.focus();
}

function fileControl(input, text, nameEl) {
  return h("div", { class: "file" }, input,
    h("label", { for: input.id }, svg("svg", { class: "file-ico", viewBox: "0 0 16 16", "aria-hidden": "true" }, svg("path", { d: "M8 11V2M4.5 5.5 8 2l3.5 3.5M2 11v3h12v-3" })), text),
    nameEl);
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
  let fitNote = null;
  function draw() {
    clear(el);
    if (form.note) el.append(notice(form.note, "warn"));
    if (fitNote) el.append(notice(fitNote.text, fitNote.tone));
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
    const csvFitInput = h("input", { type: "file", accept: ".csv,text/csv", hidden: "", "aria-label": "Upload CSV measurements to fit parameters" });
    csvFitInput.addEventListener("change", async () => {
      const f = csvFitInput.files[0];
      if (!f) return;
      try {
        const res = await api("POST", "/fit-csv", { csv: await f.text(), source: f.name });
        if (res.status !== "fitted" || !res.records || !res.records.length) {
          fitNote = { tone: "warn", text: (res.notes && res.notes.join(" ")) || "No supported model matched the CSV headers." };
        } else {
          const fitted = parametersToForm({ records: res.records }).rows;
          for (const row of fitted) {
            const idx = form.rows.findIndex((x) => String(x.name).trim() === row.name);
            if (idx >= 0) form.rows[idx] = row;
            else form.rows.push(row);
          }
          fitNote = { tone: "ok", text: "Fitted " + fitted.length + " parameter(s) from " + f.name + " (" + res.model + "). " + (res.notes || []).join(" ") };
        }
      } catch (err) {
        fitNote = { tone: "bad", text: "CSV fit failed: " + err.message };
      }
      csvFitInput.value = "";
      draw();
    });
    el.append(h("div", { class: "row mt12" },
      h("button", { type: "button", class: "small", id: "add-param", disabled: form.rows.length >= PARAM_LIMITS.records ? "" : null, text: "Add parameter",
        onclick: () => { form.rows.push({ name: "", nominal: "", low: "", high: "", unit: "", kind: "user_input", confidence: "low", source: "" }); draw(); } }),
      csvFitInput,
      h("button", { type: "button", class: "small", id: "fit-csv-btn", text: "Fit from CSV", onclick: () => csvFitInput.click() }),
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
let pendingStage = null; // set by a stage rail click on another tab, consumed by the Progress tab
let pendingNeeds = null; // set by "Add the missing parameters" on the Validation tab, consumed by the Parameters tab

async function viewRun(r) {
  const id = r.id;
  let run = await api("GET", "/discoveries/" + encodeURIComponent(id) + "?outputs=1");
  const schema = await loadSchema().catch(() => null);
  const state = { run, selected: pendingStage, notes: null, seenDone: null };
  pendingStage = null;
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

  function rail(rn) {
    const just = [];
    for (const st of rn.stages) {
      if (st.status === "done" && state.seenDone && !state.seenDone.has(st.name)) just.push(st.name);
    }
    state.seenDone = new Set(rn.stages.filter((x) => x.status === "done").map((x) => x.name));
    return h("ol", { class: "rail", "aria-label": "Pipeline stages" }, STAGES.map(([name, label, blurb], i) => {
      const st = rn.stages.find((x) => x.name === name) || { status: "pending" };
      const tone = statusTone(st.status);
      const sym = { done: symIcon("supported"), failed: symIcon("refuted"), stale: "!", running: "", queued: "" }[st.status];
      return h("li", { class: (st.status === "done" ? "done" : "") + (just.includes(name) ? " just" : "") },
        h("button", { type: "button", "aria-pressed": String(state.selected === name && tab === "progress"), title: label + ": " + blurb,
          "aria-label": label + ", " + st.status + ". Inspect output", onclick: () => {
            state.selected = name;
            if (tab !== "progress") { pendingStage = name; location.hash = "#/run/" + encodeURIComponent(id) + "/progress"; } else drawAll();
          } },
          h("span", { class: "mk " + tone, "aria-hidden": "true" }, sym === undefined ? String(i + 1) : sym),
          h("span", { class: "lbl", text: STAGE_SHORT[name] || label }), h("span", { class: "st", text: st.status })));
    }));
  }

  function drawAll() {
    const rn = state.run;
    document.title = runTitle(rn) + " | ISOMORPH";
    const active = !TERMINAL.includes(rn.status);
    const facts = runFacts(rn);
    const dna = rn.stages.find((x) => x.name === "structural_dna");
    const ext = rn.stages.find((x) => x.name === "structural_extraction");
    const qd = ext && ext.status === "done" ? ext.output.query_domain : null;
    const qdNote = ext && ext.status === "done" ? domainNoteText(ext.output.domain_detection) : null;
    const glyph = dna && dna.status === "done" && schema ? glyphFromFingerprint(dna.output.fingerprint, ext && ext.output ? ext.output.model.metrics : null, schema) : null;
    const mOut = stageOut("structural_matching"), hOut = stageOut("hypothesis_generation");
    const counts = { matches: mOut ? (mOut.matches || []).length : null, hypotheses: hOut ? (hOut.hypotheses || []).length : null };
    clear(frame);
    append(frame, [
      h("header", { class: "runhead" },
        glyphSvg(glyph, schema, qd, 64),
        h("div", {},
          h("h1", { text: runTitle(rn) }),
          h("div", { class: "meta" }, pill(rn.status, statusTone(rn.status)), qd ? domainChip(qd) : null,
            qdNote ? h("span", { class: "dnote", id: "domain-note", text: qdNote }) : null,
            h("span", { title: fmtTime(rn.created_at), text: "started " + relTime(rn.created_at) }), h("span", { class: "mono", title: "investigation id", text: rn.id.slice(0, 8) })),
          h("p", { class: "finding", id: "finding" }, segments(findingSegments(facts)))),
        h("div", { class: "row" },
          active ? h("button", { text: "Cancel", onclick: () => act(() => api("POST", "/discoveries/" + id + "/cancel"), "Cancel requested") }) : null,
          !active && rn.status !== "done" ? h("button", { text: "Resume", onclick: () => act(() => api("POST", "/discoveries/" + id + "/resume"), "Resumed") }) : null,
          h("button", { class: "danger small", disabled: active, text: "Delete", onclick: async () => {
            if (!confirm("Delete this investigation and its notes? This cannot be undone.")) return;
            try { await api("DELETE", "/discoveries/" + id); location.hash = "#/"; } catch (e) { toast(e.message, "bad"); }
          } }))),
      rail(rn),
      rn.error ? notice("Run " + rn.status + ": " + rn.error, "bad") : null,
      h("nav", { class: "tabs", "aria-label": "Investigation sections" }, TABS.map(([k, label]) =>
        h("a", { href: "#/run/" + encodeURIComponent(id) + "/" + k, "aria-current": k === tab ? "page" : null }, label,
          counts[k] !== undefined && counts[k] !== null ? h("span", { class: "count", text: String(counts[k]) }) : null))),
      tabbody]);
    drawTab();
  }

  async function drawTab() {
    clear(tabbody);
    const fn = { progress: tabProgress, matches: tabMatches, transformations: tabTransformations, hypotheses: tabHypotheses, validation: tabValidation, parameters: tabParameters, report: tabReport }[tab];
    try { await fn(tabbody, state, { stageOut, act, reload, id, redraw: drawAll }); } catch (e) { clear(tabbody); tabbody.append(notice(e.message, "bad")); }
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
      if (typeof window.__ISOMORPH_TRANSPORT === "function") {
        await pollOnce();
        await sleep(300);
        continue;
      }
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

function stageDigest(name, out) {
  if (!out) return null;
  if (name === "perception") {
    const gr = out.problem && out.problem.graph;
    return gr ? ((gr.nodes || []).length + " elements · " + (gr.edges || []).length + " links") : null;
  }
  if (name === "structural_extraction") return domainInfo(out.query_domain).name + " · " + ((out.model && out.model.graph && out.model.graph.nodes || []).length) + " nodes";
  if (name === "structural_dna") return Object.keys(out.fingerprint || {}).length + "-block structural signature";
  if (name === "cross_domain_search") return ((out.candidates || []).length) + " shortlisted of " + (out.knowledge_base_size || 111);
  if (name === "structural_matching") {
    const top = (out.matches || [])[0];
    return top ? ("top " + fmtScore(top.score) + ": " + trunc(top.system_name, 26)) : "0 matches passed filters";
  }
  if (name === "mechanism_mapping") return ((out.mappings || []).length) + " relational alignments";
  if (name === "transformation") return ((out.concepts || []).length) + " transferred mechanisms";
  if (name === "hypothesis_generation") return ((out.hypotheses || []).length) + " testable hypotheses";
  if (name === "validation") {
    const vs = out.validations || [];
    const sup = vs.filter((v) => v.outcome === "supported").length;
    return sup ? (sup + " supported in simulation") : (vs.length + " hypotheses checked");
  }
  return null;
}

async function tabProgress(body, state, ctx) {
  const rn = state.run;
  const frac = progressFraction(rn.stages);
  const running = rn.stages.find((s) => s.status === "running");
  body.append(h("div", { class: "progress-line" }, h("strong", { text: Math.round(frac * 100) + "% complete" }),
    h("span", { class: "muted", text: rn.stages.filter((s) => s.status === "done").length + " of " + rn.stages.length + " stages" + (running ? ", now: " + stageLabel(running.name) : "") })),
    h("div", { class: "bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": Math.round(frac * 100), "aria-label": "Run progress", "data-fill": String(frac) }, fill(frac)));
  if (rn.status === "done" && !state.selected) {
    const mOut = ctx.stageOut("structural_matching");
    const vOut = ctx.stageOut("validation");
    const top = mOut && mOut.matches && mOut.matches[0];
    const sup = (vOut && vOut.validations || []).find((v) => v.outcome === "supported");
    const ext = ctx.stageOut("structural_extraction");
    const gN = ext && ext.model && ext.model.graph ? (ext.model.graph.nodes || []).length : 0;
    const gE = ext && ext.model && ext.model.graph ? (ext.model.graph.edges || []).length : 0;
    const supEv = sup && sup.evidence ? sup.evidence : null;
    const tOut = ctx.stageOut("transformation");
    const firstConcept = (sup && sup.hypothesis_id && sup.hypothesis_id.includes("-"))
      ? sup.hypothesis_id.split("-").slice(1).join("-")
      : (tOut && tOut.concepts && tOut.concepts[0] && tOut.concepts[0].concept_type);
    const pb = playbookFor(firstConcept);
    body.append(h("div", { class: "exec-summary" },
      h("div", { class: "row spread" },
        h("b", { text: "Discovery complete: ready to inspect & simulate" }),
        h("span", { class: "muted mono", text: gN + " elements · " + gE + " causal links" })),
      !gE ? notice("No causal links between elements were extracted from this short phrasing. For sharper matches, describe how inflows queue, build up, or trigger feedback between parts.", "warn") : null,
      h("div", { class: "exec-grid" },
        h("div", { class: "exec-cell" },
          h("span", { class: "eyebrow", text: "Top cross-domain analog" }),
          h("b", { text: top ? top.system_name : "None matched" }),
          h("span", { class: "muted", text: top ? (domainInfo(top.domain).name + " · score " + fmtScore(top.score) + "/100") : "Adjust problem wording or parameters" })),
        h("div", { class: "exec-cell" },
          h("span", { class: "eyebrow", text: "Simulation validation" }),
          h("b", { text: sup ? (sup.hypothesis_id + " supported") : ((vOut && vOut.validations || []).length + " hypotheses untested") }),
          h("span", { class: "muted", text: supEv && supEv.win_rate !== undefined ? (supEv.metric + ": " + fmtPercent(supEv.win_rate) + " better in " + supEv.n + " runs") : "Supply parameters to run live simulation curves" }))),
      pb ? h("div", { class: "playbook-box" },
        h("b", { text: "Recommended action: " + pb.title }),
        h("p", { text: pb.action }),
        h("p", { class: "playbook-ex", text: "Real-world examples: " + pb.everyday })) : null,
      h("div", { class: "row" },
        h("a", { class: "btn primary", href: "#/run/" + encodeURIComponent(ctx.id) + "/matches", text: "View mapping & analogies" }),
        h("a", { class: "btn", href: "#/run/" + encodeURIComponent(ctx.id) + "/validation", text: sup ? "Open live What-If simulator" : "Check validation & parameters" }),
        h("a", { class: "btn", href: "#/run/" + encodeURIComponent(ctx.id) + "/report", text: "Report" }))));
  }
  if (state.selected) body.append(inspector(state, ctx));
  else body.append(h("div", { class: "pipeline mt16" }, STAGES.map(([name, label, blurb]) => {
    const st = rn.stages.find((s) => s.name === name) || { status: "pending" };
    const tone = statusTone(st.status);
    const dig = st.status === "done" ? stageDigest(name, st.output) : null;
    return h("button", { class: "stage", "aria-current": "false", onclick: () => { state.selected = name; ctx.redraw(); } },
      h("span", { class: "dot " + tone, "aria-hidden": "true" }),
      h("span", {}, h("b", { text: label }), h("small", { text: blurb }), dig ? h("small", { class: "stage-metric", text: dig }) : null),
      h("span", { class: "row" }, st.status === "done" ? provLabel(st.source) : null, pill(st.status, tone)));
  })), h("p", { class: "hint", text: "Select any stage card above to inspect or edit its raw JSON output." }));
  await entityCorrections(body, state, ctx);
  entityDecisions(body, ctx);
}

// Every candidate element that perception dropped or merged, with the rule and the reason, so the step can be checked.
function entityDecisions(body, ctx) {
  const rows = decisionRows(ctx.stageOut("perception"));
  if (!rows.length) return;
  body.append(h("details", { class: "card mt16 decisions" },
    h("summary", {}, h("b", { text: "Candidates perception dropped or merged" }), h("span", { class: "muted", text: " (" + rows.length + ")" })),
    h("p", { class: "muted", text: "Phrases that looked like elements but were not kept as separate elements. Edit the structure in the Read stage if one of these is wrong." }),
    h("ul", { class: "plain" }, rows.map((r) => h("li", {}, h("b", { class: "mono", text: r.candidate }), " ", pill(r.text, r.action === "merged" ? "run" : "mute"), " ",
      h("span", { class: "muted", text: r.rule + ": " + r.reason }))))));
}

// Role correction on perceived entities whose role is a guess or unknown. Each correction is evidence for the learning loop.
async function entityCorrections(body, state, ctx) {
  const ents = correctableEntities(ctx.stageOut("perception"));
  if (!ents.length) return;
  const roles = (await api("GET", "/settings")).roles || [];
  const card = h("details", { class: "card mt16 corr", open: ents.length <= 3 ? "" : null },
    h("summary", {}, h("b", { text: "Roles the engine guessed or could not place" }), h("span", { class: "muted", text: " (" + ents.length + ")" })),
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
  const blurb = (STAGES.find((x) => x[0] === name) || [])[2] || "";
  box.append(h("div", { class: "row spread" }, h("div", {}, h("h3", { class: "m0", text: stageLabel(name) + " output" }), h("span", { class: "muted", text: blurb })),
    h("span", { class: "row" }, h("span", { class: "muted", text: "version " + (st.version || 0) + " · source " + (st.source || "none") }),
      h("button", { type: "button", class: "small", id: "close-inspector", text: "All stages", onclick: () => { state.selected = null; ctx.redraw(); } }))));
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
const systemCache = new Map();
async function loadSystem(sid) {
  if (!systemCache.has(sid)) systemCache.set(sid, api("GET", "/knowledge-systems/" + encodeURIComponent(sid)).catch((e) => { systemCache.delete(sid); throw e; }));
  return systemCache.get(sid);
}

// Match strength badge (strong, moderate, weak). Computed by the engine from score and mapping coverage, provenance computation.
const STRENGTH_TONE = { strong: "ok", moderate: "warn", weak: "bad" };
function strengthBadge(m) {
  if (!m.strength) return null;
  return h("span", { class: "pill strength " + (STRENGTH_TONE[m.strength] || "mute"), "data-strength": m.strength, title: (m.strength_reason || "") + " (computation, a reading aid, not a probability)", text: m.strength + " match" });
}

function matchCard(m, rank, ctx, open) {
  const rows = breakdownRows(m.components);
  const mp = m.mapping || {};
  const ext = ctx.stageOut("structural_extraction");
  const isoBox = h("div", { class: "mb12" }, h("div", { class: "skeleton" }));
  let loaded = false;
  async function loadIso() {
    if (loaded) return;
    loaded = true;
    try {
      const sys = await loadSystem(m.system_id);
      clear(isoBox);
      if (!ext) return isoBox.append(notice("The problem structure is not available (structural extraction has not finished).", "warn"));
      isoBox.append(isoView(ext.model.graph, sys.graph, mp, { problemDomain: ext.query_domain, domainNote: domainNoteText(ext.domain_detection), analogDomain: m.domain, analogName: m.system_name }, { animate: true, uid: "m" + rank, allowTransplant: true, width: 820 }));
      if (bridgeEl) bridgeEl.textContent = analogyBridge(m.system_name, m.domain, mp, ext.model.graph.nodes, sys.graph.nodes);
    } catch (e) { loaded = false; clear(isoBox); isoBox.append(notice("Could not load the analog's structure: " + e.message, "bad")); }
  }
  const lists = [
    (mp.rejected_pairs || []).length ? ["Pairs the mapper rejected", mp.rejected_pairs.map((p) => h("li", {}, h("b", { class: "mono", text: p.source + " → " + p.target }), " ", h("span", { class: "muted", text: p.reason })))] : null,
    (mp.lost_edges || []).length ? ["Relationships lost in the mapping", mp.lost_edges.map((e) => h("li", { text: e.relation + " (" + e.source_edge + "): " + e.reason }))] : null,
    (m.differences || []).length ? ["Differences", m.differences.slice(0, 12).map((d) => h("li", { text: d }))] : null,
    (m.limitations || []).length ? ["Limitations", m.limitations.map((d) => h("li", { text: d }))] : null,
  ].filter(Boolean);
  const bridge = analogyBridge(m.system_name, m.domain, mp, ext && ext.model && ext.model.graph ? ext.model.graph.nodes : []);
  const bridgeEl = bridge ? h("p", { text: bridge }) : null;
  const body = h("div", { class: "body" },
    isoBox,
    bridgeEl ? h("div", { class: "playbook-box" },
      h("b", { text: "Why this analogy applies" }),
      bridgeEl,
      (m.dynamics || []).length ? h("p", { class: "playbook-ex", text: "Shared dynamics: " + m.dynamics.join(", ").replace(/_/g, " ") }) : null) : null,
    h("div", { class: "match-metrics" },
      pill("node coverage " + fmtPercent(mp.node_coverage), "mute"),
      pill("edge F1 " + fmtScore(mp.edge_f1, 2), "mute"),
      pill("confidence " + fmtScore(mp.confidence, 2), "mute"),
      m.strength_reason ? h("span", { class: "muted", text: m.strength_reason }) : null),
    h("h3", { text: "Score breakdown" }),
    rows.map((r) => h("div", {}, h("div", { class: "dim" }, h("span", { text: r.name }), h("div", { class: "bar", role: "img", "aria-label": r.name + " " + fmtScore(r.contribution) + " of " + r.weight, "data-fill": String(r.fill) }, fill(r.fill)),
      h("span", { class: "mono", text: fmtScore(r.contribution) + " / " + r.weight })), h("div", { class: "dim" }, h("span"), h("span", { class: "dim-ex", text: r.explanation })))),
    lists.map(([t, items]) => h("details", { class: "more" }, h("summary", { text: t + " (" + items.length + ")" }), h("ul", { class: "plain" }, items))),
    (m.flags || []).length ? h("p", { class: "mt12" }, (m.flags).map((f) => pill(f, "warn")), " ") : null);
  const det = h("details", { class: "card match", "data-system": m.system_id, open: open ? "" : null },
    h("summary", {}, h("span", { class: "rank", text: rank }),
      h("span", {}, h("span", { class: "mname", text: m.system_name }), h("span", { class: "row" }, domainChip(m.domain), strengthBadge(m), h("span", { class: "muted", text: "domain distance " + fmtScore(m.domain_distance, 2) }))),
      scoreBar(m.score, m.domain),
      h("span", { class: "score" }, fmtScore(m.score), h("small", { text: "of 100, " + scoreBand(m.score) }))),
    body);
  det.addEventListener("toggle", () => { if (det.open) loadIso(); });
  if (open) loadIso();
  return det;
}

async function tabMatches(body, state, ctx) {
  const out = ctx.stageOut("structural_matching");
  if (!out) return body.append(notice("Matches appear once the matching stage finishes.", ""));
  const ms = out.matches || [];
  if (!ms.length) return body.append(notice("No analog passed the structural filters. Add more detail about roles and relationships and rerun.", "warn"));
  body.append(h("p", { class: "honest" }, h("b", { text: "Heuristic" }), h("span", { text: "Scores are structural similarity on a 0 to 100 scale. A high score is a lead worth checking, not evidence that the analogy holds." })));
  if (ms.every((m) => m.strength === "weak")) body.append(notice("Every match is weak: little of the problem maps onto any analog. Treat them as prompts for describing the problem in more detail, not as findings.", "warn"));
  ms.forEach((m, i) => body.append(matchCard(m, i + 1, ctx, i === 0)));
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

// In-page orientation for long tabs: one button per card that scrolls to it and moves focus there.
function toc(items) {
  if (items.length < 2) return null;
  return h("nav", { class: "toc", "aria-label": "Jump to" }, items.map(([label, target, outcome]) => h("a", { href: "#" + target, onclick: (e) => {
    e.preventDefault();
    const el = document.getElementById(target);
    if (el) { el.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" }); el.focus({ preventScroll: true }); }
  } }, outcome ? h("span", { class: "oc " + OUTCOME_TONE[outcome] }, symIcon(outcome)) : null, label)));
}

// ---------------------------------------------------------------- hypotheses arena
const DECISION_LABEL = { none: "Undecided", saved: "Save", rejected: "Reject", promoted: "Accept" };
async function tabHypotheses(body, state, ctx) {
  const gen = ctx.stageOut("hypothesis_generation");
  if (!gen) return body.append(notice("Hypotheses appear once that stage finishes.", ""));
  const annots = (await api("GET", "/discoveries/" + ctx.id + "/annotations")).items;
  const items = mergeHypotheses(ctx.stageOut("validation"), gen, annots);
  if (!items.length) return body.append(notice("No hypotheses were generated for this problem.", "warn"));
  body.append(h("p", { class: "muted", text: "Your decisions and notes are saved on this server and appear in the exported report." }),
    toc(items.map((it) => [it.hypothesis.id, "hyp-" + it.hypothesis.id, it.validation ? it.validation.outcome : null])));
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
    body.append(h("div", { class: "card mb14", id: "hyp-" + hyp.id, tabindex: "-1" },
      h("div", { class: "row spread" }, h("span", { class: "row" }, h("b", { text: hyp.id }), pill(hyp.category || "hypothesis"), provLabel(hyp.provenance)),
        v ? outcomePill(v.outcome, "validation: ") : pill(hyp.status || "untested")),
      h("p", { text: hyp.statement }),
      h("p", {}, h("b", { text: "Prediction: " }), hyp.prediction),
      h("p", {}, h("b", { text: "Falsifier: " }), hyp.falsifier),
      v ? h("p", { class: "muted", text: v.method === "none" ? "Not simulated: " + ((v.evidence || {}).requirements ? "no fitted model for this problem (see Validation)." : "no applicable experiment.") : "Validated with " + v.method + ". Details in the Validation tab." }) : null,
      v && v.caveats ? h("details", {}, h("summary", { text: "Caveats" }), h("p", { class: "muted", text: v.caveats })) : null,
      h("div", { class: "row spread" }, dec, status), note));
  }
}

// ---------------------------------------------------------------- validation
function fracRow(label, frac) {
  return h("div", { class: "frac" }, h("span", { text: label }),
    h("div", { class: "bar", role: "img", "aria-label": label + " " + fmtPercent(frac), "data-fill": String(frac) }, fill(frac)),
    h("span", { class: "mono", text: fmtPercent(frac) }));
}
// Parameter records used by a model. Values every record shares (provenance, confidence, verification, source) are
// stated once above the table; a source that differs per row is a per-row detail opened on demand.
function recordsTable(records) {
  records = records || [];
  const { shared } = groupShared(records, ["kind", "confidence", "verification", "source"]);
  const has = (k) => k in shared;
  const note = Object.keys(shared).length ? h("dl", { class: "shared-note", "aria-label": "Shared by all " + records.length + " records" },
    h("dt", { text: "All " + records.length + " records" }), h("dd", {}, has("kind") ? kindPill(shared.kind) : null, " ",
      has("confidence") ? h("span", { text: shared.confidence + " confidence" }) : null, has("verification") ? h("span", { class: "muted", text: " · " + shared.verification.replace(/_/g, " ") }) : null),
    has("source") && shared.source ? [h("dt", { text: "Source" }), h("dd", { text: shared.source })] : null) : null;
  const head = ["Parameter", "Nominal", "Range"].concat(has("kind") ? [] : ["Provenance"], has("confidence") ? [] : ["Confidence"], has("verification") ? [] : ["Verification"], has("source") ? [] : ["Source"]);
  const rows = records.map((r) => h("tr", {},
    h("td", { class: "mono", text: r.name + (r.unit && r.unit !== "-" ? " (" + r.unit + ")" : "") }),
    h("td", { class: "mono num", text: String(r.nominal) }),
    h("td", { class: "mono", text: r.high > r.low ? r.low + " to " + r.high : "fixed" }),
    has("kind") ? null : h("td", {}, kindPill(r.kind)), has("confidence") ? null : h("td", { text: r.confidence }),
    has("verification") ? null : h("td", { class: "muted", text: String(r.verification || "").replace(/_/g, " ") }),
    has("source") ? null : h("td", {}, r.source ? h("details", {}, h("summary", { text: "source" }), h("p", { text: r.source })) : h("span", { class: "muted", text: "none" }))));
  return h("div", {}, note, h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, head.map((t) => h("th", { class: t === "Nominal" ? "num" : null, text: t })))), h("tbody", {}, rows))));
}
function networkSummary(net) {
  const lab = Object.fromEntries((net.nodes || []).map((n) => [n.id, n.label || n.id]));
  return h("div", {}, h("h3", { text: "Network (" + net.unit + ")" }),
    h("ul", { class: "plain" }, (net.edges || []).map((e) => h("li", {}, h("span", { class: "mono", text: e.id }), ": " + lab[e.from] + (e.bidirectional ? " <-> " : " -> ") + lab[e.to] + " ",
      e.proposed ? pill("proposed", "run") : pill("existing")))));
}
function sampledRanges(ranges) {
  if (!(ranges || []).length) return h("p", { class: "muted", text: "Sampled: nothing (no ranged inputs)." });
  const { shared } = groupShared(ranges, ["range_basis", "confidence"]);
  const basis = (r) => [("range_basis" in shared) ? null : r.range_basis.replace(/_/g, " "), ("confidence" in shared) ? null : r.confidence + " confidence"].filter(Boolean).join(", ");
  return h("details", { class: "more" }, h("summary", { text: "Sampled " + ranges.length + " inputs" +
      (Object.keys(shared).length ? " (all " + [shared.range_basis && shared.range_basis.replace(/_/g, " "), shared.confidence && shared.confidence + " confidence"].filter(Boolean).join(", ") + ")" : "") }),
    h("div", { class: "tablewrap" }, h("table", {}, h("tbody", {}, ranges.map((r) => h("tr", {}, h("td", { class: "mono", text: r.record }),
      h("td", { class: "mono num", text: fmtScore(r.low, 3) + " to " + fmtScore(r.high, 3) }), basis(r) ? h("td", { class: "muted", text: basis(r) }) : null))))));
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
      sampledRanges(sc.ranges),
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
  const el = svg("svg", { class: "netgraph", "data-labels": "1", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Network: " + nodes.length + " nodes, " + edges.length + " edges, " + edges.filter((e) => e.proposed).length + " proposed" },
    svg("defs", {}, svg("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" },
      svg("path", { d: "M0,0 L10,5 L0,10 z", class: "net-arrow" }))));
  el.style.maxWidth = "780px";
  // Edges first, then labels. Labels are placed greedily with collision avoidance (placeLabels in lib.js): node labels
  // try below, above, right and left of the node; edge labels try several points along their curve, above or below.
  const CW = { sans: 6.4, mono: 6.5 }, LH = 16;
  const box = (cx, top, text, cw) => ({ x: cx - (text.length * cw) / 2 - 2, y: top, w: text.length * cw + 4, h: LH });
  const fixed = nodes.map((n) => ({ x: pos[n.id].x - 20, y: pos[n.id].y - 20, w: 40, h: 40 }));
  const nodeText = nodes.map((n) => (n.label || n.id).slice(0, 24));
  const nodeLabels = placeLabels(fixed, nodes.map((n, i) => {
    const p = pos[n.id], t = nodeText[i], w = t.length * CW.sans + 4;
    return { id: n.id, candidates: [box(p.x, p.y + 23, t, CW.sans), box(p.x, p.y - 23 - LH, t, CW.sans),
      { x: p.x + 24, y: p.y - LH / 2, w, h: LH }, { x: p.x - 24 - w, y: p.y - LH / 2, w, h: LH }] };
  }), 2, { w: W, h: H });
  let bend = 0;
  const curves = [];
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
    el.append(svg("path", attrs, svg("title", {}, e.id + ": " + e.from + (e.bidirectional ? " <-> " : " -> ") + e.to + (e.proposed ? " (proposed)" : ""))));
    const text = (e.proposed ? e.id + " (proposed)" : e.id) + (e.bidirectional ? " <->" : "");
    const at = (t) => [(1 - t) * (1 - t) * sx + 2 * (1 - t) * t * cx + t * t * ex, (1 - t) * (1 - t) * sy + 2 * (1 - t) * t * cy + t * t * ey];
    const cands = [];
    for (const t of [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78]) {
      const [px, py] = at(t), bw = text.length * CW.mono + 4;
      for (const dyo of [-LH - 3, 4]) cands.push(box(px, py + dyo, text, CW.mono));
      cands.push({ x: px + 8, y: py - LH / 2, w: bw, h: LH }, { x: px - 8 - bw, y: py - LH / 2, w: bw, h: LH }); // beside steep edges
    }
    curves.push({ e, text, cands });
  }
  const edgeLabels = placeLabels(fixed.concat(nodeLabels), curves.map((c) => ({ id: c.e.id, candidates: c.cands })), 2, { w: W, h: H });
  curves.forEach((c, i) => {
    const b = edgeLabels[i];
    el.append(svg("rect", { class: "net-lbg", x: b.x.toFixed(1), y: b.y.toFixed(1), width: b.w.toFixed(1), height: b.h, rx: 3 }),
      svg("text", { x: (b.x + b.w / 2).toFixed(1), y: (b.y + 12).toFixed(1), "text-anchor": "middle", class: "net-elabel" + (c.e.proposed ? " proposed" : "") }, c.text));
  });
  nodes.forEach((n, i) => {
    const p = pos[n.id], b = nodeLabels[i];
    el.append(svg("g", { class: "net-node " + n.type, transform: `translate(${p.x},${p.y})` },
      svg("title", {}, (n.label || n.id) + " (" + n.type + ")"),
      svg("circle", { r: 18 }), svg("text", { y: 4, "text-anchor": "middle", class: "net-type" }, n.type === "source" ? "S" : n.type === "sink" ? "D" : "J")),
    svg("text", { x: (b.x + b.w / 2).toFixed(1), y: (b.y + 12).toFixed(1), "text-anchor": "middle", class: "net-nlabel" }, nodeText[i]));
  });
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

function trajectoryChart(traj, subtitle, summary) {
  const g = layoutTrajectoryChart(traj, 560, 210);
  if (!g) return null;
  const el = svg("svg", { class: "traj-svg", viewBox: `0 0 ${g.width} ${g.height}`, role: "img",
    "aria-label": (traj.title || "Simulation trajectory") + ". " + (traj.baseline_label || "Baseline") + " vs " + (traj.proposed_label || "Proposed") + "." });
  el.append(svg("title", {}, traj.title || "Computed trajectory"));
  for (const yt of g.yTicks) {
    el.append(svg("line", { class: "traj-grid", x1: g.pad.l, x2: g.width - g.pad.r, y1: yt.y.toFixed(1), y2: yt.y.toFixed(1) }),
      svg("text", { class: "traj-tick", x: g.pad.l - 6, y: (yt.y + 3).toFixed(1), "text-anchor": "end" }, yt.label));
  }
  for (const xt of g.xTicks) {
    el.append(svg("line", { class: "traj-grid", x1: xt.x.toFixed(1), x2: xt.x.toFixed(1), y1: g.pad.t, y2: g.height - g.pad.b }),
      svg("text", { class: "traj-tick", x: xt.x.toFixed(1), y: g.height - g.pad.b + 14, "text-anchor": "middle" }, xt.label));
  }
  if (g.propAreaPath) el.append(svg("path", { class: "traj-area", d: g.propAreaPath }));
  if (g.deltaBandPath) el.append(svg("path", { class: "traj-band", d: g.deltaBandPath }));
  if (g.refY !== null) {
    el.append(svg("line", { class: "traj-ref", x1: g.pad.l, x2: g.width - g.pad.r, y1: g.refY.toFixed(1), y2: g.refY.toFixed(1) }),
      svg("text", { class: "traj-tick", x: g.pad.l + 4, y: Math.max(g.pad.t + 10, g.refY - 4).toFixed(1) }, g.refLabel || "Reference"));
  }
  el.append(svg("polyline", { class: "traj-base", points: g.basePts }),
    svg("polyline", { class: "traj-prop", points: g.propPts }),
    svg("circle", { cx: g.lastB.x.toFixed(1), cy: g.lastB.y.toFixed(1), r: "8", class: "traj-halo-base" }),
    svg("circle", { cx: g.lastP.x.toFixed(1), cy: g.lastP.y.toFixed(1), r: "9", class: "traj-halo-prop" }),
    svg("circle", { cx: g.lastB.x.toFixed(1), cy: g.lastB.y.toFixed(1), r: "3.5", class: "traj-base" }),
    svg("circle", { cx: g.lastP.x.toFixed(1), cy: g.lastP.y.toFixed(1), r: "4", class: "traj-prop" }));
  const hasSummary = summary && Number.isFinite(summary.baseline_mean) && Number.isFinite(summary.proposed_mean) && Math.abs(summary.baseline_mean) > 1e-9;
  const kpiVal = hasSummary ? (((summary.proposed_mean - summary.baseline_mean) / Math.abs(summary.baseline_mean)) * 100) : g.pctDelta;
  const deltaText = Number.isFinite(kpiVal) ? ((kpiVal > 0 ? "+" : "") + kpiVal.toFixed(1) + (hasSummary ? "% overall" : "% end delta")) : "";
  return h("div", { class: "traj-box" },
    h("div", { class: "row spread mb8" },
      h("b", { text: traj.title || "Computed trajectory" }),
      h("span", { class: "row" },
        deltaText ? h("span", { class: "traj-kpi", text: deltaText }) : null,
        h("span", { class: "muted mono", text: subtitle || ((traj.x_label || "x") + " vs " + (traj.y_label || "y") + " · computation") }))),
    el,
    h("div", { class: "traj-legend" },
      h("span", { class: "traj-key" }, h("i", { class: "traj-sw base", "aria-hidden": "true" }), (traj.baseline_label || "baseline") + " (end " + fmtScore(g.lastB.v, 3) + ")"),
      h("span", { class: "traj-key" }, h("i", { class: "traj-sw prop", "aria-hidden": "true" }), (traj.proposed_label || "proposed") + " (end " + fmtScore(g.lastP.v, 3) + ")"),
      traj.reference ? h("span", { class: "traj-key" }, h("i", { class: "traj-sw ref", "aria-hidden": "true" }), traj.reference.label + " (" + traj.reference.value + ")") : null));
}

function whatIfSandbox(v, hyp, e) {
  if (!e.model || !(e.model.parameter_records || []).length) return null;
  const conceptType = (v.hypothesis_id && v.hypothesis_id.includes("-")) ? v.hypothesis_id.split("-").slice(1).join("-") : (hyp && hyp.category);
  if (!conceptType) return null;
  const host = h("div");
  const det = h("details", { class: "whatif-box", open: "" },
    h("summary", { text: "Interactive What-If Sandbox (live parameter simulation)" }),
    h("p", { class: "muted", text: "Drag inputs inside physically allowed bounds to recompute simulation outcomes and curves live via /api/v1/simulate. Saved run parameters stay unchanged." }),
    host);
  let initialized = false;
  async function initSandbox() {
    if (initialized) return;
    initialized = true;
    clear(host);
    host.append(h("div", { class: "skeleton" }));
    try {
      const models = await loadModels();
      const modelDef = (models.items || []).find((m) => m.id === e.model.id);
      const sliders = extractSliderSpecs(modelDef, e.model.parameter_records);
      clear(host);
      if (!sliders.length) return host.append(h("p", { class: "muted", text: "This model has no scalar adjustable parameters." }));

      const state = Object.fromEntries(sliders.map((s) => [s.name, s.value]));
      const inputs = [];
      const readout = h("div", { class: "whatif-readout", "aria-live": "polite", text: "Move any slider to run a live What-If simulation." });
      const liveTraj = h("div");
      let timer = null;

      async function runSim() {
        const wasmBooting = typeof window.__ISOMORPH_WASM_READY === "function" && !window.__ISOMORPH_WASM_READY();
        readout.textContent = wasmBooting ? "Booting browser Python engine (~4s first time)..." : "Computing live trajectory...";
        const recs = (e.model.parameter_records || []).map((r) => {
          const copy = Object.assign({}, r);
          delete copy.has_range;
          if (copy.name in state) {
            const val = Number(state[copy.name]);
            copy.nominal = val;
            copy.low = Math.min(Number(copy.low), val);
            copy.high = Math.max(Number(copy.high), val);
          }
          return copy;
        });
        const paramsPayload = { records: recs };
        if (e.model.network) paramsPayload.network = e.model.network;
        if (e.model.categorical) paramsPayload.categorical = e.model.categorical;
        try {
          const res = await api("POST", "/simulate", { concept_type: conceptType, parameters: paramsPayload, seed: 0, seeds_count: 6, hypothesis_id: v.hypothesis_id });
          if (res.status !== "ok") {
            readout.textContent = "Needs valid parameters: " + JSON.stringify(res.requirements && res.requirements.covering_models ? res.requirements.covering_models[0].missing : []);
            clear(liveTraj);
            return;
          }
          readout.textContent = "[" + res.outcome.toUpperCase() + "] " + res.metric + ": " + fmtScore(res.baseline_mean, 4) +
            " baseline -> " + fmtScore(res.proposed_mean, 4) + " proposed (" + fmtPercent(res.win_rate) + " better across " + res.n + " runs)";
          clear(liveTraj);
          if (res.trajectory) liveTraj.append(trajectoryChart(res.trajectory, "live What-If computation", res));
        } catch (err) {
          readout.textContent = "Simulation check: " + (err.message || String(err));
        }
      }

      const sliderGrid = h("div", { class: "whatif-sliders" }, sliders.map((s) => {
        const valSpan = h("span", { class: "slider-val", text: String(s.value) + (s.unit ? " " + s.unit : "") });
        const inp = h("input", { type: "range", min: String(s.min), max: String(s.max), step: String(s.step), value: String(s.value), "aria-label": s.label });
        inp.addEventListener("input", () => {
          const num = s.integer ? Math.round(Number(inp.value)) : Number(inp.value);
          state[s.name] = num;
          valSpan.textContent = String(num) + (s.unit ? " " + s.unit : "");
          if (timer) clearTimeout(timer);
          timer = setTimeout(runSim, 180);
        });
        inputs.push({ inp, s, valSpan });
        return h("div", { class: "slider-row" },
          h("label", {}, h("span", { text: s.label }), valSpan),
          inp);
      }));

      const resetBtn = h("button", { type: "button", class: "small", text: "Reset sliders", onclick: () => {
        for (const { inp, s, valSpan } of inputs) {
          state[s.name] = s.value;
          inp.value = String(s.value);
          valSpan.textContent = String(s.value) + (s.unit ? " " + s.unit : "");
        }
        runSim();
      } });

      host.append(sliderGrid, h("div", { class: "row spread mb8" }, readout, resetBtn), liveTraj);
    } catch (err) {
      clear(host);
      host.append(notice("Could not initialize What-If sliders: " + err.message, "warn"));
    }
  }
  det.addEventListener("toggle", () => { if (det.open) initSandbox(); });
  initSandbox();
  return det;
}

function validationCard(v, hyp, ctx) {
  const e = v.evidence || {};
  const conceptKey = (v.hypothesis_id && v.hypothesis_id.includes("-")) ? v.hypothesis_id.split("-").slice(1).join("-") : (hyp && hyp.category);
  const pb = playbookFor(conceptKey);
  const card = h("div", { class: "card mb14 model-card", "data-hypothesis": v.hypothesis_id, id: "val-" + v.hypothesis_id, tabindex: "-1" },
    h("div", { class: "row spread" }, h("span", { class: "row" }, h("b", { class: "mono", text: v.hypothesis_id }), outcomePill(v.outcome)),
      h("span", { class: "muted", text: v.method === "none" ? "not simulated" : v.method })),
    hyp ? h("p", { text: hyp.statement }) : null,
    pb ? h("div", { class: "playbook-box" },
      h("b", { text: "In practice: " + pb.title }),
      h("p", { text: pb.action }),
      h("p", { class: "playbook-ex", text: "Used in: " + pb.everyday })) : null);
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
      e.trajectory ? trajectoryChart(e.trajectory, null, e) : null,
      whatIfSandbox(v, hyp, e),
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
  body.append(outcomeLedger(vs, ctx), toc(vs.map((v) => [v.hypothesis_id, "val-" + v.hypothesis_id, v.outcome])));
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
  const pendingModel = (pendingNeeds && pendingNeeds.runId === ctx.id) ? pendingNeeds.model : "";
  if (pendingNeeds && pendingNeeds.runId === ctx.id) {
    const added = addMissingRows(form, pendingNeeds.needs);
    if (pendingNeeds.network && !form.network) form.network = { unit: "", nodes: [], edges: [] };
    intro.append(notice("Added " + added.length + " empty rows for what the " + pendingNeeds.model + " model needs to test " + pendingNeeds.hypothesis +
      (pendingNeeds.network ? ", and an empty network table" : "") + ". Fill in each value, its low and high end, its unit and where it comes from, then save. " +
      "Nothing is filled in for you.", "info"));
    pendingNeeds = null;
  }
  const editorHost = h("div");
  let editor = paramEditor(form, models);
  editorHost.append(editor.el);

  const hypStage = Array.isArray(state.run.stages) ? state.run.stages.find((s) => s.name === "hypothesis_generation") : null;
  const hyps = (hypStage && hypStage.output && hypStage.output.hypotheses) || [];
  const valStage = Array.isArray(state.run.stages) ? state.run.stages.find((s) => s.name === "validation") : null;
  const vals = (valStage && valStage.output && valStage.output.validations) || [];
  const hypConcepts = new Set();
  const modelList = Array.isArray(models) ? models : ((models && (models.items || models.models)) || []);
  const coverageMap = (models && models.coverage) || {};
  const coveringIds = new Set();
  for (const x of hyps.concat(vals)) {
    const req = x && x.model_requirements;
    const ct = (x && x.concept_type) || (req && req.concept_type);
    if (ct) hypConcepts.add(ct);
    for (const cm of (req && req.covering_models) || []) {
      if (cm && cm.model) coveringIds.add(cm.model);
    }
    const evModel = x && x.evidence && x.evidence.model && x.evidence.model.id;
    if (evModel) coveringIds.add(evModel);
  }
  for (const ct of hypConcepts) {
    for (const mid of coverageMap[ct] || []) coveringIds.add(mid);
  }
  for (const m of modelList) {
    if ((m.plans || []).some((p) => hypConcepts.has(p.concept_type))) coveringIds.add(m.id);
    if (pendingModel && (m.id === pendingModel || m.name === pendingModel)) coveringIds.add(m.id);
  }
  const allTpls = Object.values(STARTER_TEMPLATES || {});
  const orderedTpls = allTpls.slice().sort((a, b) => {
    const aPend = pendingModel && (pendingModel === a.id || pendingModel.toLowerCase().includes(a.id));
    const bPend = pendingModel && (pendingModel === b.id || pendingModel.toLowerCase().includes(b.id));
    if (aPend !== bPend) return aPend ? -1 : 1;
    const aCov = coveringIds.has(a.id);
    const bCov = coveringIds.has(b.id);
    if (aCov !== bCov) return aCov ? -1 : 1;
    return 0;
  });

  function applyStarterTemplate(modelId) {
    const tpl = starterTemplateFor(modelId);
    if (!tpl || !tpl.parameters) return;
    const curForm = editor.form;
    const tplForm = parametersToForm(tpl.parameters);
    const byName = new Map();
    const keptRows = [];
    for (const row of curForm.rows || []) {
      const k = String(row.name || "").trim();
      const hasVal = String(row.nominal ?? "").trim() !== "";
      if (k && hasVal) {
        keptRows.push(row);
        byName.set(k, row);
      }
    }
    let filled = 0;
    for (const r of tplForm.rows || []) {
      const k = String(r.name || "").trim();
      if (k && !byName.has(k)) {
        keptRows.push(Object.assign({}, r));
        filled += 1;
      }
    }
    curForm.rows = keptRows;
    if (tplForm.categorical && Object.keys(tplForm.categorical).length) {
      curForm.categorical = Object.assign({}, curForm.categorical || {}, tplForm.categorical);
    }
    if (tplForm.network && (!curForm.network || !(curForm.network.edges || []).length)) {
      curForm.network = JSON.parse(JSON.stringify(tplForm.network));
      filled += 1;
    }
    if (!String(curForm.note || "").trim()) curForm.note = tplForm.note || "";
    editor.redraw();
    clear(intro);
    intro.append(notice("Loaded editable starter values for " + tpl.label + " (" + filled + " slot" + (filled === 1 ? "" : "s") +
      " filled; any already extracted or entered numbers were kept). Review and adjust to match your system, then click Save and rerun validation.", "info"));
  }

  const starterBar = h("div", { class: "card mb12" },
    h("div", { class: "row spread mb10" },
      h("div", {},
        h("strong", { text: "Need realistic baseline numbers to test?" }),
        h("div", { class: "hint", text: coveringIds.size
          ? "Optional: load editable starter benchmarks matched to this investigation's models (keeps any values already extracted from your text)."
          : "Optional: load editable starter benchmarks for any fitted simulation model." }))),
    h("div", { class: "row" }, orderedTpls.map((tpl) => {
      const matchesRun = coveringIds.has(tpl.id) || (pendingModel && pendingModel.toLowerCase().includes(tpl.id));
      return h("button", {
        type: "button",
        class: "small starter-btn" + (matchesRun ? "" : " ghost"),
        "data-starter": tpl.id,
        title: tpl.description,
        text: (matchesRun ? "Fill starter (matches run): " : "Starter: ") + tpl.label,
        onclick: () => applyStarterTemplate(tpl.id),
      });
    })));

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
    intro, starterBar, inp.parameters && inp.parameters.network ? h("div", { class: "card mb12" }, h("h3", { class: "m0", text: "Network as saved" }), networkGraph(inp.parameters.network)) : null,
    editorHost, msg, h("p", {}, save),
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
  const [doms, schema] = await Promise.all([api("GET", "/domains?limit=100"), loadSchema()]);
  const all = [];
  for (let off = 0; ; off += 100) {
    const page = await api("GET", "/knowledge-systems?limit=100&offset=" + off);
    all.push(...page.items);
    if (all.length >= page.total || !page.items.length) break;
  }
  let domain = "";
  const q = h("input", { type: "search", id: "q", placeholder: "Search names and summaries", "aria-label": "Search systems" });
  const chipBtns = [];
  const chip = (id, label, count, cls) => {
    const b = h("button", { type: "button", class: "chipbtn " + cls, "aria-pressed": String(domain === id), "data-domain": id, onclick: () => {
      domain = id; for (const x of chipBtns) x.setAttribute("aria-pressed", String(x.dataset.domain === domain)); draw();
    } }, id ? domainChip(id) : h("span", { text: label }), h("span", { class: "count", text: String(count) }));
    chipBtns.push(b);
    return b;
  };
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Filter by domain" }, chip("", "All domains", all.length, ""),
    doms.items.map((d) => chip(d.id, d.name, d.system_count, domainInfo(d.id).cls)));
  const list = h("div", { class: "kgrid" });
  const detail = h("div");
  const count = h("p", { class: "muted", "aria-live": "polite" });
  function draw() {
    clear(list);
    const rows = filterSystems(all, q.value, domain);
    count.textContent = rows.length + " of " + all.length + " systems";
    for (const s of rows) {
      list.append(h("a", { class: "card link kcard", href: "#/knowledge/" + encodeURIComponent(s.id), "data-system": s.id },
        glyphSvg(s.glyph, schema, s.domain, 56),
        h("div", {}, h("div", { class: "row spread" }, domainChip(s.domain), h("span", { class: "kcard-stats", text: s.node_count + "n · " + s.edge_count + "e", title: s.node_count + " elements, " + s.edge_count + " relationships" })),
          h("h3", { text: s.name }), h("p", { text: s.summary }))));
    }
    if (!rows.length) list.append(h("div", { class: "empty" }, "No systems match that search."));
  }
  q.addEventListener("input", draw);
  mount(h("p", { class: "eyebrow", text: "Knowledge library" }), h("h1", { text: all.length + " systems the search compares against" }),
    h("p", { class: "sub", text: "Each is a qualitative abstraction with cited sources, drawn as its fingerprint glyph. Systems with similar glyphs have similar graph shape, dynamics and constraints." }),
    detail, h("div", { class: "filters" }, q, chips), count, list, disclaimer());
  draw();
  if (r.id) {
    const s = await api("GET", "/knowledge-systems/" + encodeURIComponent(r.id));
    detail.append(h("div", { class: "card mb18 " + domainInfo(s.domain).cls },
      h("div", { class: "row spread" }, h("h2", { class: "m0", text: s.name }), h("a", { class: "btn small", href: "#/knowledge", text: "Close" })),
      h("p", { class: "row mt12" }, domainChip(s.domain), pill(s.kind), pill("confidence " + s.confidence)),
      h("div", { class: "kdetail" },
        h("div", {},
          h("p", { class: "prose", text: s.summary }),
          h("p", { class: "honest" }, h("b", { text: "Limits" }), h("span", { text: s.limitations })),
          h("h3", { text: "Structure" }),
          h("p", { class: "muted", text: (s.graph.nodes || []).length + " elements, " + (s.graph.edges || []).length + " relationships" + ((s.dynamics || []).length ? ". Dynamics: " + s.dynamics.join(", ").replace(/_/g, " ") : "") }),
          structureView(s.graph, s.domain, s.name)),
        h("div", {}, s.glyph ? glyphLegend(s.glyph, schema, s.domain) : null)),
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
  const stats = typeof window.__ISOMORPH_WASM_STATS === "function" ? window.__ISOMORPH_WASM_STATS() : null;
  const resetBox = h("div", { "aria-live": "polite" });
  const browserCard = stats ? h("div", { class: "card mt14" },
    h("h2", { class: "m0 mb10", text: "Browser workspace persistence" }),
    h("p", { class: "muted", text: "In static web mode, investigations you create, parameter edits, annotations, and learning corrections are saved in this browser's localStorage alongside in-browser Pyodide SQLite." }),
    h("table", { class: "mb12" }, h("tbody", {},
      row("Browser storage", stats.storageSupported ? ((stats.storageBytes / 1024).toFixed(1) + " KB used (localStorage)") : "unavailable in private context"),
      row("Saved or modified runs", stats.savedRuns),
      row("Deleted benchmark runs", stats.deletedSeedRuns),
      row("Persisted annotation sets", stats.persistedAnnotations),
      row("Learning evidence files", stats.learningFiles))),
    resetBox,
    h("div", { class: "row" },
      h("button", {
        type: "button",
        class: "danger",
        id: "reset-browser-workspace",
        text: "Reset saved browser data",
        onclick: async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          clear(resetBox);
          try {
            if (typeof window.__ISOMORPH_RESET_WORKSPACE === "function") {
              await window.__ISOMORPH_RESET_WORKSPACE();
            }
            toast("Browser workspace reset to the 5 benchmark investigations.", "ok");
            await viewSettings();
          } catch (e) {
            btn.disabled = false;
            resetBox.append(notice(e.message || "Reset failed", "bad"));
          }
        },
      }))) : null;
  mount(h("h1", { text: "Settings and status" }), h("p", { class: "sub", text: "Read-only. Change these with environment variables or CLI flags, then restart." }),
    h("div", { class: "card" }, h("table", {}, h("tbody", {},
      row("Version", s.version), row("Server status", hl.status), row("Database schema", hl.schema_version), row("Stored investigations", hl.runs),
      row("AI provider", s.provider), row("Data directory", s.home), row("Access token", s.auth_required ? "required" : "not required (local only)"),
      row("Max request size", s.max_body_bytes + " bytes"), row("Knowledge base", s.knowledge.systems + " systems in " + s.knowledge.domains + " domains")))),
    browserCard,
    s.provider === "local" ? notice("The local provider is deterministic and offline. It reads keywords and sentence patterns, so unusual wording can be missed. Remote providers are optional and only used for the first stage.", "") : null,
    h("h2", { text: "Honest limits" }),
    h("ul", { class: "plain" },
      h("li", { text: "Perception is keyword and pattern based. It does not deeply understand prose." }),
      h("li", { text: "Text PDFs, .txt, .md and .csv uploads are read. Scanned PDFs, images and .json are stored but not interpreted." }),
      h("li", { text: "A hypothesis is simulated only with a model fitted to the parameters supplied for that problem. Seven model families exist: flat strip cold rolling, capacitated network flow, a buffer store, feedback control of a lag plus dead time plant, Newton cooling of one object, discrete-event queue service with retries, and diminishing-returns resource allocation." }),
      h("li", { text: "Parameters are entered on New discovery or on a run's Parameters tab. The models use only those values; nothing is filled in. The worked examples use illustrative inputs, not measurements." }),
      h("li", { text: "Runs execute in this server process. A restart marks interrupted runs as failed. Use Resume." }),
      h("li", { text: "This mode is single-user and local. Use ISOMORPH_TOKEN and a TLS proxy if you expose it." })),
    disclaimer());
}

// ---------------------------------------------------------------- 3d structural dna atlas
async function viewAtlas(r) {
  document.title = "Atlas 3D | ISOMORPH";
  const qs = r.runId ? ("?run_id=" + encodeURIComponent(r.runId)) : "";
  const [atlas, schema, ov] = await Promise.all([
    api("GET", "/atlas" + qs),
    loadSchema(),
    api("GET", "/overview?recent=12").catch(() => ({ recent: [] })),
  ]);
  const doneRuns = (ov.recent || []).filter((x) => x.status === "done");
  const domains = [...new Set((atlas.items || []).map((x) => x.domain))].sort();
  let yaw = 0.62, pitch = 0.34, zoom = 1.0, activeDomain = "", query = "";
  let selectedId = (atlas.active_run && atlas.active_run.matched_ids && atlas.active_run.matched_ids[0]) || (atlas.items[0] && atlas.items[0].id) || null;
  let spinning = false;

  const qInput = h("input", { type: "search", placeholder: "Filter systems, dynamics...", "aria-label": "Filter 3D Atlas systems" });
  const runPick = h("select", { "aria-label": "Project active investigation" },
    h("option", { value: "", text: "No active run overlay" }),
    doneRuns.map((rn) => h("option", { value: rn.id, selected: r.runId === rn.id ? "" : null, text: rn.title })));
  runPick.addEventListener("change", () => {
    location.hash = runPick.value ? ("#/atlas/" + encodeURIComponent(runPick.value)) : "#/atlas";
  });
  const spinBtn = h("button", { type: "button", class: "small", "aria-pressed": "false", text: "Orbit" });
  const hudEl = h("div", { class: "atlas-hud", "aria-hidden": "true" });
  const stage = svg("svg", { class: "atlas-stage", viewBox: "0 0 840 520", role: "img", tabindex: "0",
    "aria-label": "Interactive 3D PCA projection of " + atlas.count + " structural DNA fingerprints. Drag to orbit or use arrow keys." });
  const inspectorBox = h("aside", { class: "card atlas-inspector", "aria-live": "polite" });

  async function inspect(id) {
    selectedId = id;
    renderScene();
    clear(inspectorBox);
    if (!id) return inspectorBox.append(h("p", { class: "muted", text: "Select any point in the 3D space to inspect its structural graph and DNA glyph." }));
    inspectorBox.append(h("div", { class: "skeleton" }));
    try {
      const sys = await loadSystem(id);
      if (selectedId !== id) return;
      const item = atlas.items.find((x) => x.id === id);
      clear(inspectorBox);
      append(inspectorBox, [
        h("div", { class: "row spread mb8" }, domainChip(sys.domain), pill(sys.kind || "system", "mute")),
        h("h2", { class: "m0", text: sys.name }),
        h("p", { class: "muted", text: sys.summary }),
        sys.glyph ? h("div", { class: "row" }, glyphSvg(sys.glyph, schema, sys.domain, 88),
          h("dl", { class: "kv m0" },
            h("dt", { text: "Graph" }), h("dd", { class: "mono", text: (sys.graph.nodes || []).length + " nodes, " + (sys.graph.edges || []).length + " edges" }),
            item ? [h("dt", { text: "PCA xyz" }), h("dd", { class: "mono", text: item.coords.map((v) => v.toFixed(2)).join(", ") })] : null,
            h("dt", { text: "Dynamics" }), h("dd", { text: (sys.dynamics || []).join(", ").replace(/_/g, " ") || "none" }))) : null,
        h("div", { class: "mt12" }, h("a", { class: "btn small primary", href: "#/knowledge/" + encodeURIComponent(sys.id), text: "Inspect full system" }))]);
    } catch (err) {
      clear(inspectorBox);
      inspectorBox.append(notice("Could not load system: " + err.message, "warn"));
    }
  }

  const W = 840, H = 520;
  function renderScene() {
    while (stage.firstChild) stage.removeChild(stage.firstChild);
    stage.append(svg("defs", {}, svg("radialGradient", { id: "atlas-glow", cx: "50%", cy: "50%", r: "50%" },
      svg("stop", { offset: "0%", "stop-color": "#f2c46d", "stop-opacity": "0.42" }),
      svg("stop", { offset: "100%", "stop-color": "#f2c46d", "stop-opacity": "0" }))));
    const grid = manifoldGrid3d(yaw, pitch, zoom, W, H);
    for (const s of grid.spokes) {
      stage.append(svg("line", { class: "atlas-grid-spoke", x1: s.x1.toFixed(1), y1: s.y1.toFixed(1), x2: s.x2.toFixed(1), y2: s.y2.toFixed(1) }));
    }
    for (const ringPts of grid.rings) {
      stage.append(svg("polygon", { class: "atlas-grid-ring", points: ringPts }));
    }
    const evr = (atlas.axes && atlas.axes.explained_variance_ratio) || [0, 0, 0];
    const orig = project3d([0, 0, 0], yaw, pitch, zoom, W, H);
    const axes = [
      [[2.4, 0, 0], "PC1 (" + fmtPercent(evr[0]) + ")"],
      [[0, 2.4, 0], "PC2 (" + fmtPercent(evr[1]) + ")"],
      [[0, 0, 2.4], "PC3 (" + fmtPercent(evr[2]) + ")"],
    ];
    const axisSpecs = [];
    for (const [vec, lbl] of axes) {
      const tip = project3d(vec, yaw, pitch, zoom, W, H);
      stage.append(svg("line", { class: "atlas-axis", x1: orig.sx.toFixed(1), y1: orig.sy.toFixed(1), x2: tip.sx.toFixed(1), y2: tip.sy.toFixed(1) }));
      const aw = lbl.length * 6.5 + 8;
      axisSpecs.push({ id: "ax:" + lbl, lbl, kind: "axis",
        candidates: [
          { x: tip.sx + 6, y: tip.sy - 10, w: aw, h: 16 },
          { x: tip.sx - aw - 6, y: tip.sy - 10, w: aw, h: 16 },
          { x: tip.sx - aw / 2, y: tip.sy - 20, w: aw, h: 16 },
          { x: tip.sx - aw / 2, y: tip.sy + 6, w: aw, h: 16 },
        ] });
    }

    const visibleIds = new Set(filterAtlasItems(atlas.items, activeDomain, query).map((x) => x.id));
    const byId = {};
    for (const it of atlas.items) byId[it.id] = project3d(it.coords, yaw, pitch, zoom, W, H);

    const ar = atlas.active_run;
    let arP = null;
    if (ar && ar.coords) {
      arP = project3d(ar.coords, yaw, pitch, zoom, W, H);
      for (const mid of ar.matched_ids || []) {
        const mp = byId[mid];
        if (mp && visibleIds.has(mid)) {
          stage.append(svg("line", { class: "atlas-link", x1: arP.sx.toFixed(1), y1: arP.sy.toFixed(1), x2: mp.sx.toFixed(1), y2: mp.sy.toFixed(1) }));
        }
      }
    }

    const sorted = atlas.items.map((it) => ({ it, p: byId[it.id] })).sort((a, b) => a.p.z - b.p.z);
    const fixed = [];
    const labelSpecs = [];
    for (const { it, p } of sorted) {
      const show = visibleIds.has(it.id);
      const isSel = it.id === selectedId;
      const isMatch = Boolean(ar && (ar.matched_ids || []).includes(it.id));
      const rPx = Math.max(3.4, (isSel || isMatch ? 7.2 : 4.6) * Math.min(1.45, Math.max(0.65, p.scale / Math.max(0.4, zoom))));
      if (show) fixed.push({ x: p.sx - rPx - 2, y: p.sy - rPx - 2, w: rPx * 2 + 4, h: rPx * 2 + 4 });
      const grp = svg("g", {
        class: "atlas-dot " + domainInfo(it.domain).cls + (isSel ? " selected" : "") + (show ? "" : " dimmed"),
        tabindex: show ? "0" : "-1",
        "aria-label": it.name + " (" + it.domain + ")",
      },
      svg("title", {}, it.name + " (" + domainInfo(it.domain).name + ")"),
      svg("circle", { cx: p.sx.toFixed(1), cy: p.sy.toFixed(1), r: rPx.toFixed(1) }));
      if ((isSel || isMatch) && show) {
        const txt = trunc(it.name, 22);
        const lw = txt.length * 6.3 + 12, lh = 18, off = rPx + 6;
        labelSpecs.push({ id: "pt:" + it.id, lbl: txt, kind: isSel ? "sel" : "match",
          candidates: [
            { x: p.sx + off, y: p.sy - lh / 2, w: lw, h: lh },
            { x: p.sx - off - lw, y: p.sy - lh / 2, w: lw, h: lh },
            { x: p.sx - lw / 2, y: p.sy - off - lh, w: lw, h: lh },
            { x: p.sx - lw / 2, y: p.sy + off, w: lw, h: lh },
          ] });
      }
      grp.addEventListener("click", (ev) => { ev.stopPropagation(); inspect(it.id); });
      grp.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); inspect(it.id); } });
      stage.append(grp);
    }

    if (arP) {
      const px = arP.sx.toFixed(1), py = arP.sy.toFixed(1);
      const pts = `${arP.sx.toFixed(1)},${(arP.sy - 9).toFixed(1)} ${(arP.sx + 9).toFixed(1)},${py} ${px},${(arP.sy + 9).toFixed(1)} ${(arP.sx - 9).toFixed(1)},${py}`;
      fixed.push({ x: arP.sx - 12, y: arP.sy - 12, w: 24, h: 24 });
      stage.append(
        svg("circle", { cx: px, cy: py, r: "22", fill: "url(#atlas-glow)" }),
        svg("g", { class: "atlas-active" },
          svg("title", {}, "Active investigation: " + ar.title),
          svg("polygon", { points: pts })));
      const art = trunc(ar.title, 26);
      const aw = art.length * 6.4 + 14, ah = 19;
      labelSpecs.unshift({ id: "ar", lbl: art, kind: "active",
        candidates: [
          { x: arP.sx + 14, y: arP.sy - ah / 2, w: aw, h: ah },
          { x: arP.sx - aw / 2, y: arP.sy + 14, w: aw, h: ah },
          { x: arP.sx - aw - 14, y: arP.sy - ah / 2, w: aw, h: ah },
          { x: arP.sx - aw / 2, y: arP.sy - 14 - ah, w: aw, h: ah },
        ] });
    }

    const allSpecs = labelSpecs.concat(axisSpecs);
    const placed = placeLabels(fixed, allSpecs, 8, { w: W, h: H });
    const lblLayer = svg("g", { class: "atlas-labels" });
    placed.forEach((box, idx) => {
      const sp = allSpecs[idx];
      if (sp.kind === "axis") {
        lblLayer.append(svg("text", { class: "atlas-axis-lbl", x: (box.x + 3).toFixed(1), y: (box.y + 12).toFixed(1) }, sp.lbl));
      } else {
        lblLayer.append(
          svg("rect", { class: "atlas-lbl-bg", x: box.x.toFixed(1), y: box.y.toFixed(1), width: box.w.toFixed(1), height: box.h.toFixed(1), rx: "4" }),
          svg("text", { class: "atlas-lbl" + (sp.kind === "active" ? " active" : ""), x: (box.x + 6).toFixed(1), y: (box.y + 13).toFixed(1) }, sp.lbl));
      }
    });
    stage.append(lblLayer);
    const totalVar = (evr[0] || 0) + (evr[1] || 0) + (evr[2] || 0);
    clear(hudEl);
    hudEl.append(
      h("span", { text: visibleIds.size + " / " + atlas.count + " systems" }),
      h("span", { text: fmtPercent(totalVar) + " variance (PC1-3)" }));
    if (activeDomain) hudEl.append(h("span", { text: "Filter: " + domainInfo(activeDomain).name }));
  }

  let drag = null;
  stage.addEventListener("pointerdown", (e) => { if (e.target.closest && e.target.closest(".atlas-dot")) return; drag = { x: e.clientX, y: e.clientY, yaw, pitch }; spinning = false; spinBtn.setAttribute("aria-pressed", "false"); });
  window.addEventListener("pointermove", (e) => { if (!drag) return; yaw = drag.yaw + (e.clientX - drag.x) * 0.008; pitch = Math.max(-1.45, Math.min(1.45, drag.pitch + (e.clientY - drag.y) * 0.008)); renderScene(); });
  window.addEventListener("pointerup", () => { drag = null; });
  stage.addEventListener("wheel", (e) => { e.preventDefault(); zoom = Math.max(0.55, Math.min(2.6, zoom * (e.deltaY > 0 ? 0.92 : 1.09))); renderScene(); }, { passive: false });
  stage.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); yaw -= 0.14; renderScene(); }
    else if (e.key === "ArrowRight") { e.preventDefault(); yaw += 0.14; renderScene(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); pitch = Math.min(1.45, pitch + 0.12); renderScene(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); pitch = Math.max(-1.45, pitch - 0.12); renderScene(); }
  });
  qInput.addEventListener("input", () => { query = qInput.value; renderScene(); });
  const zoomIn = h("button", { type: "button", class: "small", text: "+", "aria-label": "Zoom in", onclick: () => { zoom = Math.min(2.6, zoom * 1.2); renderScene(); } });
  const zoomOut = h("button", { type: "button", class: "small", text: "-", "aria-label": "Zoom out", onclick: () => { zoom = Math.max(0.55, zoom * 0.85); renderScene(); } });
  const resetCam = h("button", { type: "button", class: "small", text: "Reset", onclick: () => { yaw = 0.62; pitch = 0.34; zoom = 1.0; spinning = false; spinBtn.setAttribute("aria-pressed", "false"); renderScene(); } });
  const legendBtns = [];
  const legend = h("div", { class: "atlas-legend" }, domains.map((d) => {
    const info = domainInfo(d);
    const b = h("button", { type: "button", class: "atlas-dchip " + info.cls, "aria-pressed": "false" },
      h("span", { class: "dot" }), info.name);
    b.onclick = () => {
      activeDomain = activeDomain === d ? "" : d;
      for (const btn of legendBtns) btn.setAttribute("aria-pressed", String(btn === b && activeDomain === d));
      renderScene();
    };
    legendBtns.push(b);
    return b;
  }));

  const spinTimer = setInterval(() => { if (!spinning || reducedMotion()) return; yaw += 0.025; renderScene(); }, 60);
  spinBtn.onclick = () => { spinning = !spinning; spinBtn.setAttribute("aria-pressed", String(spinning)); };
  cleanup.push(() => clearInterval(spinTimer));

  mount(
    h("p", { class: "eyebrow", text: "Structural Geometry" }),
    h("h1", { text: "3D Structural DNA Atlas" }),
    h("p", { class: "sub", text: atlas.method + ". Drag to rotate, scroll to zoom, or select a point to inspect." }),
    h("div", { class: "atlas-toolbar" },
      h("div", { class: "atlas-inputs" }, qInput, runPick),
      h("div", { class: "atlas-controls" }, zoomOut, zoomIn, resetCam, spinBtn)),
    h("div", { class: "atlas-layout" },
      h("div", { class: "atlas-stage-wrap" }, hudEl, stage),
      inspectorBox),
    legend,
    disclaimer());
  renderScene();
  inspect(selectedId);
}

// ---------------------------------------------------------------- command palette (Ctrl+K)
let kbListCache = null;
async function openCommandPalette() {
  if (document.querySelector(".cmdk-backdrop")) return;
  const opener = document.activeElement;
  const items = [
    { kind: "route", title: "Investigations overview", hint: "#/", go: () => { location.hash = "#/"; } },
    { kind: "route", title: "Describe a new problem", hint: "#/new", go: () => { location.hash = "#/new"; } },
    { kind: "route", title: "Explore 3D Structural DNA Atlas", hint: "#/atlas", go: () => { location.hash = "#/atlas"; } },
    { kind: "route", title: "Curated systems library", hint: "#/knowledge", go: () => { location.hash = "#/knowledge"; } },
    { kind: "route", title: "Learning and gate", hint: "#/learning", go: () => { location.hash = "#/learning"; } },
    { kind: "route", title: "Settings and honest limits", hint: "#/settings", go: () => { location.hash = "#/settings"; } },
  ];
  const inp = h("input", { type: "search", placeholder: "Jump to a view, worked example, or knowledge system...", "aria-label": "Command palette search" });
  const list = h("ul", { class: "cmdk-list" });
  const close = () => { backdrop.remove(); if (opener && opener.focus) opener.focus(); };
  const closeBtn = h("button", { type: "button", class: "small", text: "Esc", onclick: close });
  const modal = h("div", { class: "cmdk-modal", role: "dialog", "aria-modal": "true", "aria-label": "Command palette" },
    h("div", { class: "cmdk-head" }, inp, closeBtn), list);
  const backdrop = h("div", { class: "cmdk-backdrop" }, modal);
  backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(); });
  backdrop.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } });

  function drawList() {
    const q = inp.value.trim().toLowerCase();
    clear(list);
    const hits = items.filter((it) => !q || it.title.toLowerCase().includes(q) || it.kind.includes(q) || (it.hint || "").toLowerCase().includes(q)).slice(0, 14);
    if (!hits.length) return list.append(h("li", { class: "muted", text: "No matching command or system." }));
    for (const it of hits) {
      list.append(h("li", {}, h("button", { type: "button", class: "cmdk-item", onclick: () => { close(); it.go(); } },
        h("span", { text: it.title }), h("span", { class: "cmdk-kind", text: it.kind + " · " + (it.hint || "") }))));
    }
  }
  inp.addEventListener("input", drawList);
  document.body.append(backdrop);
  drawList();
  inp.focus();

  Promise.all([
    api("GET", "/examples").catch(() => ({ items: [] })),
    kbListCache ? Promise.resolve(kbListCache) : Promise.all([
      api("GET", "/knowledge-systems?limit=100&offset=0"),
      api("GET", "/knowledge-systems?limit=100&offset=100"),
    ]).then(([a, b]) => (kbListCache = { items: (a.items || []).concat(b.items || []) })).catch(() => ({ items: [] })),
  ]).then(([exr, kbr]) => {
    for (const ex of exr.items || []) {
      items.push({ kind: "example", title: "Run example: " + ex.title, hint: ex.id, go: () => startRun(ex.statement, ex.title, ex.parameters) });
    }
    for (const s of kbr.items || []) {
      items.push({ kind: "system", title: s.name, hint: s.domain, go: () => { location.hash = "#/knowledge/" + encodeURIComponent(s.id); } });
    }
    if (backdrop.isConnected) drawList();
  });
}

const cmdkBtn = document.getElementById("cmdk-btn");
if (cmdkBtn) cmdkBtn.addEventListener("click", openCommandPalette);
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    openCommandPalette();
  }
});

route();
