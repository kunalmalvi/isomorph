// Run with: node tests/platform/ui_helpers.test.mjs  (from backend/). Exits non-zero on failure.
import assert from "node:assert/strict";
import {
  checkUpload, textFromUpload, errorMessage, parseSse, progressFraction, scoreBand, fmtScore, fmtPercent, relTime,
  breakdownRows, layoutMapping, filterSystems, mergeHypotheses, parseRoute, STAGES, EXAMPLES,
  gateRows, versionStatusText, correctableEntities, learnableTerm, LEARNING_LIMITS,
  parseNum, specIndex, validateRecordRow, validateNetwork, formToParameters, parametersToForm, missingParameters, addMissingRows,
  provenanceText, PARAM_LIMITS,
  DOMAINS, domainInfo, glyphFromFingerprint, glyphGeometry, glyphText, layoutIsomorphism, boxesOverlap, placeLabels, groupShared,
  findingSegments, contrastRatio, domainNoteText, featuredHeading, decisionRows,
  project3d, manifoldGrid3d, filterAtlasItems, buildTransplantPlan, layoutTransplant, layoutTrajectoryChart, extractSliderSpecs,
  playbookFor, analogyBridge, STARTER_TEMPLATES, starterTemplateFor,
} from "../../isomorph_app/static/lib.js";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

let n = 0;
const t = (name, fn) => { fn(); n += 1; };

t("upload checks", () => {
  assert.equal(checkUpload("a.txt", 10), null);
  assert.match(checkUpload("a.pdf", 10), /PDF and images/);
  assert.match(checkUpload("a.md", 10 ** 7), /200 KB/);
});
t("upload text", () => {
  assert.equal(textFromUpload("a.txt", "  hi  "), "hi");
  assert.equal(textFromUpload("a.json", '{"statement":" s "}'), "s");
  assert.throws(() => textFromUpload("a.json", "{"), /not valid JSON/);
  assert.throws(() => textFromUpload("a.json", "{}"), /statement/);
});
t("error messages", () => {
  assert.match(errorMessage(0, null), /Cannot reach/);
  assert.equal(errorMessage(404, { error: { message: "gone" } }), "gone");
  assert.match(errorMessage(500, null), /internal error/);
  assert.match(errorMessage(401, null), /token/);
});
t("sse parser handles partial chunks", () => {
  const a = parseSse('retry: 2000\n\nid: 1\nevent: progress\ndata: {"status":"running"}\n\nid: 2\nevent: pro');
  assert.equal(a.events.length, 1);
  assert.equal(a.events[0].event, "progress");
  assert.equal(a.events[0].data.status, "running");
  const b = parseSse(a.rest + 'gress\ndata: {"status":"done"}\n\n');
  assert.equal(b.events[0].data.status, "done");
  assert.equal(parseSse("event: x\ndata: {bad\n\n").events.length, 0);
});
t("progress and formatting", () => {
  assert.equal(progressFraction([{ status: "done" }, { status: "running" }]), 0.5);
  assert.equal(progressFraction([]), 0);
  assert.equal(scoreBand(80), "strong");
  assert.equal(scoreBand(36.5), "weak");
  assert.equal(fmtScore(36.519), "36.5");
  assert.equal(fmtScore(undefined), "n/a");
  assert.equal(fmtPercent(0.304), "30%");
  assert.equal(relTime(0, 120), "2 min ago");
});
t("breakdown rows sorted with fill", () => {
  const rows = breakdownRows({ a: { score: 1, weight: 10, contribution: 2 }, b: { score: 1, weight: 10, contribution: 9, explanation: "e" } });
  assert.equal(rows[0].name, "b");
  assert.equal(rows[0].fill, 0.9);
});
t("mapping layout", () => {
  const g = layoutMapping({ node_pairs: [["a", "x", 0.5], ["b", "y", 0.2]], unmapped_source: ["c", "a"], unmapped_target: ["z"] });
  assert.equal(g.links.length, 2);
  assert.equal(g.nodes.filter((x) => x.side === "L").length, 3);
  assert.equal(g.nodes.filter((x) => x.side === "R" && !x.mapped).length, 1);
  assert.ok(g.height > 0);
  assert.equal(layoutMapping(null).nodes.length, 0);
});
t("filter systems", () => {
  const s = [{ name: "Tank", summary: "stores heat", domain: "energy" }, { name: "Valve", summary: "controls", domain: "fluids" }];
  assert.equal(filterSystems(s, "HEAT", "").length, 1);
  assert.equal(filterSystems(s, "", "fluids")[0].name, "Valve");
  assert.equal(filterSystems(s, "", "").length, 2);
});
t("merge hypotheses", () => {
  const gen = { hypotheses: [{ id: "H1" }] };
  const m = mergeHypotheses(null, gen, { H1: { decision: "saved", note: "n" } });
  assert.equal(m[0].decision, "saved");
  const v = mergeHypotheses({ hypotheses: [{ id: "H1" }], validations: [{ hypothesis_id: "H1", outcome: "inconclusive" }] }, gen, {});
  assert.equal(v[0].validation.outcome, "inconclusive");
  assert.equal(v[0].decision, "none");
});
t("routes", () => {
  assert.deepEqual(parseRoute(""), { name: "home" });
  assert.deepEqual(parseRoute("#/run/abc/matches"), { name: "run", id: "abc", tab: "matches" });
  assert.equal(parseRoute("#/run/abc").tab, "progress");
  assert.equal(parseRoute("#/knowledge/x").id, "x");
  assert.equal(parseRoute("#/nope").name, "notfound");
});
t("stages match the engine order and examples exist", () => {
  assert.equal(STAGES.length, 9);
  assert.equal(STAGES[0][0], "perception");
  assert.ok(EXAMPLES.length >= 2 && EXAMPLES.every((e) => e.text && e.title));
  // the roller demo is served from data/demo by GET /api/v1/examples, not duplicated here
  assert.ok(!EXAMPLES.some((e) => e.text.includes("copper or silver")));
});
t("learning helpers", () => {
  const rows = gateRows({ a: { before: 0.4, after: 0.4, delta: 0 }, b: { before: 0.4, after: 0.3, delta: -0.1 }, c: { before: 0.1, after: 0.2, delta: 0.1 } });
  assert.deepEqual(rows.map((r) => r.verdict), ["unchanged", "dropped", "improved"]);
  assert.deepEqual(gateRows(null), []);
  assert.match(versionStatusText("rejected"), /gate/);
  const out = { problem: { graph: { nodes: [
    { id: "a", label: "pump", role: "actuator", attrs: {} },
    { id: "b", label: "zorblat", role: null, attrs: {} },
    { id: "c", label: "gizmo", role: "buffer", attrs: { role_source: "head_noun" } }] } } };
  assert.deepEqual(correctableEntities(out).map((e) => e.id), ["b", "c"]);
  assert.deepEqual(correctableEntities(null), []);
  assert.equal(learnableTerm("  Zorblat   Unit "), "zorblat unit");
  assert.equal(learnableTerm("pump-2"), null);
  assert.equal(learnableTerm("a b c d e"), null);
  assert.deepEqual(parseRoute("#/learning"), { name: "learning" });
  assert.match(LEARNING_LIMITS, /cannot detect harm/);
});

const MODELS = [{ name: "Feedback control", parameters: [
  { name: "time_constant", unit_required: true, unit_hint: "time unit", minimum: 0, min_inclusive: false, maximum: null, max_inclusive: true, fixed: false, integer: false, nonzero: false },
  { name: "sample_time", unit_required: true, unit_hint: "time unit", minimum: 0, min_inclusive: false, maximum: null, max_inclusive: true, fixed: true, integer: false, nonzero: false },
  { name: "plant_gain", unit_required: true, unit_hint: "y/u", minimum: null, min_inclusive: true, maximum: null, max_inclusive: true, fixed: false, integer: false, nonzero: true },
  { name: "periods", unit_required: true, unit_hint: "day", minimum: 10, min_inclusive: true, maximum: 20000, max_inclusive: true, fixed: true, integer: true, nonzero: false }] }];
const row = (o) => Object.assign({ name: "time_constant", nominal: "180", low: "120", high: "240", unit: "min", kind: "user_input", confidence: "low", source: "" }, o);
t("numbers are parsed strictly", () => {
  assert.equal(parseNum("1.5e3"), 1500);
  assert.ok(Number.isNaN(parseNum("12abc")) && Number.isNaN(parseNum("")) && Number.isNaN(parseNum(" ")));
  assert.equal(parseNum("-.5"), -0.5);
});
t("record rows are validated like the server", () => {
  const idx = specIndex(MODELS);
  assert.deepEqual(validateRecordRow(row({}), idx), []);
  assert.match(validateRecordRow(row({ low: "200" }), idx).join(), /low <= value <= high/);
  assert.match(validateRecordRow(row({ unit: "" }), idx).join(), /needs a unit/);
  assert.match(validateRecordRow(row({ low: "0" }), idx).join(), /above 0/);
  assert.match(validateRecordRow(row({ name: "sample_time", nominal: "2", low: "1", high: "3" }), idx).join(), /one value/);
  assert.match(validateRecordRow(row({ name: "plant_gain", nominal: "0.2", low: "-0.1", high: "0.3", unit: "a/b" }), idx).join(), /zero/);
  assert.match(validateRecordRow(row({ name: "periods", nominal: "36.5", low: "36.5", high: "36.5", unit: "day" }), idx).join(), /whole number/);
  assert.match(validateRecordRow(row({ kind: "measured" }), idx).join(), /needs a source/);
  assert.match(validateRecordRow(row({ nominal: "x" }), idx).join(), /value must be a number/);
  assert.match(validateRecordRow(row({ name: "a:b" }), idx).join(), /reserved/);
  assert.match(validateRecordRow(row({ name: "n".repeat(81) }), idx).join(), /longer than 80/);
  assert.deepEqual(validateRecordRow(row({ name: "anything", unit: "" }), idx), []); // no model rule for unknown names
});
t("network table is validated", () => {
  const net = { unit: "ML/day", nodes: [{ id: "s", type: "source", nominal: "5", low: "4", high: "6", kind: "user_input", confidence: "low" },
    { id: "t", type: "sink", nominal: "3", low: "3", high: "3", kind: "user_input", confidence: "low" }],
  edges: [{ id: "e1", from: "s", to: "t", nominal: "4", low: "4", high: "4", kind: "user_input", confidence: "low" }] };
  assert.deepEqual(validateNetwork(net), []);
  assert.match(validateNetwork(Object.assign({}, net, { unit: "" })).join(), /flow unit/);
  assert.match(validateNetwork(Object.assign({}, net, { edges: [Object.assign({}, net.edges[0], { to: "zz" })] })).join(), /node ids/);
  assert.match(validateNetwork(Object.assign({}, net, { edges: [Object.assign({}, net.edges[0], { low: "0", nominal: "0", high: "0" })] })).join(), /above 0/);
  assert.match(validateNetwork(Object.assign({}, net, { nodes: net.nodes.concat([net.nodes[0]]) })).join(), /duplicate/);
  assert.deepEqual(validateNetwork(null), []);
});
t("form and parameters round trip without inventing values", () => {
  const params = { records: [{ name: "x", unit: "m", nominal: 1, low: 0.5, high: 2, kind: "measured", confidence: "high", source: "lab log", notes: "", verification: "user_supplied_unverified", range_basis: "analyst_judgment" }],
    network: { unit: "L/s", nodes: [{ id: "j", label: "", type: "junction" }], edges: [] }, note: "n" };
  const back = formToParameters(parametersToForm(params));
  assert.deepEqual(back.records, params.records);
  assert.deepEqual(back.network, params.network);
  assert.equal(back.note, "n");
  assert.equal(formToParameters({ rows: [row({ low: "180", high: "180" })] }).records[0].range_basis, "none");
  assert.equal(formToParameters({ rows: [row({})] }).records[0].kind, "user_input");
});
t("missing parameters from no-fit validations become empty rows", () => {
  const out = { validations: [{ hypothesis_id: "H1-add_buffer", evidence: { requirements: { covering_models: [
    { model: "buffer_store", model_name: "Buffer", missing: ["inflow_mean"], unit_problems: [], missing_records: [{ name: "inflow_mean", label: "Mean inflow", unit_hint: "L/day", example_unit: "L/day" }], structured_inputs: [] }] } } },
  { hypothesis_id: "H2-x", evidence: { model: {} } }] };
  const m = missingParameters(out);
  assert.equal(m.length, 1);
  assert.equal(m[0].missing[0].name, "inflow_mean");
  const form = { rows: [] };
  assert.deepEqual(addMissingRows(form, m[0].missing), ["inflow_mean"]);
  assert.equal(form.rows[0].nominal, "");
  assert.equal(form.rows[0].unit, "");  // the example unit is a placeholder only
  assert.equal(form.rows[0].kind, "user_input");
  assert.deepEqual(addMissingRows(form, m[0].missing), []);
  assert.match(provenanceText({ kind: "user_input", confidence: "low", source: "me" }), /Entered by you, low confidence\. Source: me/);
  assert.equal(PARAM_LIMITS.records, 100);
});
// ---------------------------------------------------------------- phase 13 design system
const SCHEMA = { roles: ["source", "sink"], dynamics: ["negative_feedback", "delay", "damping"], constraints: ["capacity_limit", "hard_limit"] };
t("glyph features are the fingerprint slices, nothing inferred", () => {
  const fp = { schema_version: 1, topological: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 0, 0.5], dynamic: [1, 0, 1], constraint: [0, 1], functional: [0.75, 0.25, 1, 0], hash: "abcdef0123456789" };
  const g = glyphFromFingerprint(fp, { node_count: 4, edge_count: 3, cycle_count: 1 }, SCHEMA);
  assert.deepEqual(g.dynamics, ["negative_feedback", "damping"]);
  assert.deepEqual(g.constraints, ["hard_limit"]);
  assert.deepEqual(g.roles, { source: 0.75, sink: 0.25 });
  assert.equal(g.nodes, 4);
  assert.equal(glyphFromFingerprint(fp, null, SCHEMA).nodes, null);
  assert.equal(glyphFromFingerprint({ topological: [1] }, null, SCHEMA), null);
  const geo = glyphGeometry(g, SCHEMA, 64);
  assert.equal(geo.points.length, 12);
  const r = geo.points.map(([x, y]) => Math.hypot(x - 32, y - 32));
  assert.ok(r[9] > r[8] && r[8] > r[0] && Math.abs(r[11] - r[4]) < 1e-9); // radius grows with the feature value
  assert.ok(r.every((x) => x <= geo.rMax + 1e-9));
  assert.deepEqual(geo.marks.filter((m) => m.present).map((m) => m.tag), ["negative_feedback", "damping", "hard_limit"]);
  assert.equal(geo.marks.length, 5); // fixed positions for every tag in the schema
  assert.match(glyphText(g), /4 elements, 3 relationships, 1 cycles; dynamics: negative feedback, damping; constraints: hard limit/);
});
t("isomorphism layout puts each recorded pair on one row and classifies edges from the mapping", () => {
  const P = { nodes: [{ id: "a" }, { id: "b" }, { id: "c" }], edges: [{ id: "e1", source: "a", target: "b" }, { id: "e2", source: "b", target: "c" }] };
  const A = { nodes: [{ id: "x", label: "X" }, { id: "y" }], edges: [{ id: "f1", source: "x", target: "y" }] };
  const mp = { node_pairs: [["b", "y", 0.4], ["a", "x", 0.9], ["zz", "x", 1]], edge_pairs: [{ source_edge: "e1", target_edge: "f1", status: "preserved" }] };
  const g = layoutIsomorphism(P, A, mp);
  assert.equal(g.links.length, 2); // a pair naming an unknown node is not drawn
  assert.deepEqual(g.links.map((l) => [l.from, l.to]), [["a", "x"], ["b", "y"]]); // problem walk order
  for (const l of g.links) {
    const L = g.nodes.find((n) => n.side === "L" && n.id === l.from), R = g.nodes.find((n) => n.side === "R" && n.id === l.to);
    assert.equal(L.y, l.y); assert.equal(R.y, l.y);
  }
  assert.equal(g.nodes.find((n) => n.id === "c").mapped, false);
  assert.deepEqual(g.arcs.map((a) => a.id + ":" + a.status), ["e1:preserved", "e2:lost", "f1:preserved"]);
  assert.equal(g.preserved, 1);
  const ys = g.nodes.filter((n) => n.side === "L").map((n) => n.y);
  assert.equal(new Set(ys).size, ys.length); // one row per element, so labels cannot collide
  const cut = layoutIsomorphism(P, A, mp, { maxUnmapped: 0 });
  assert.equal(cut.hiddenL, 1);
  assert.ok(!cut.arcs.some((a) => a.id === "e2"));
  assert.equal(layoutIsomorphism(P, { nodes: [], edges: [] }, null, { single: true }).arcs[0].status, "plain");
});
t("label placement avoids collisions and stays in bounds", () => {
  assert.ok(boxesOverlap({ x: 0, y: 0, w: 10, h: 10 }, { x: 5, y: 5, w: 10, h: 10 }));
  assert.ok(!boxesOverlap({ x: 0, y: 0, w: 10, h: 10 }, { x: 11, y: 0, w: 10, h: 10 }));
  const fixed = [{ x: 0, y: 0, w: 40, h: 20 }];
  const out = placeLabels(fixed, [
    { id: "a", candidates: [{ x: 10, y: 5, w: 20, h: 10 }, { x: 50, y: 5, w: 20, h: 10 }] },
    { id: "b", candidates: [{ x: 55, y: 5, w: 20, h: 10 }, { x: 50, y: 30, w: 20, h: 10 }] },
    { id: "c", candidates: [{ x: 190, y: 0, w: 20, h: 10 }, { x: 120, y: 0, w: 20, h: 10 }] }], 2, { w: 200, h: 100 });
  assert.deepEqual(out.map((o) => [o.x, o.y, o.clean]), [[50, 5, true], [50, 30, true], [120, 0, true]]);
  const forced = placeLabels(fixed, [{ id: "d", candidates: [{ x: 0, y: 0, w: 40, h: 20 }, { x: 30, y: 10, w: 20, h: 10 }] }]);
  assert.equal(forced[0].clean, false); assert.equal(forced[0].x, 30); // least overlap when nothing is free
});
t("shared record fields are grouped once", () => {
  const recs = [{ kind: "user_input", source: "same", confidence: "low" }, { kind: "user_input", source: "same", confidence: "high" }];
  assert.deepEqual(groupShared(recs, ["kind", "source", "confidence"]), { shared: { kind: "user_input", source: "same" }, varying: ["confidence"] });
  assert.deepEqual(groupShared(recs.slice(0, 1), ["kind"]).shared, {}); // one record: nothing to group
});
t("finding sentence uses only stored facts", () => {
  const txt = (s) => findingSegments(s).map((x) => x[0]).join("");
  assert.equal(txt({ status: "done", top_match: { system_name: "Valve", domain: "physics", score: 34.56 }, outcomes: { supported: 1, refuted: 0, inconclusive: 1, untested: 2 } }),
    "Closest analog: Valve (Physics), 34.6 of 100, a weak structural match. Of 4 hypotheses, 1 supported in simulation, 1 inconclusive and 2 untested.");
  assert.equal(txt({ status: "running", top_match: null, outcomes: null, stages_done: 3, stages_total: 9 }), "Matching has not finished (3 of 9 stages done). ");
  assert.match(txt({ status: "done", top_match: { system_name: "V", domain: "x_y", score: 80 }, outcomes: null }), /\(x y\).*strong.*Validation has not finished/);
  assert.equal(domainInfo("nope").cls, "d-none");
});
t("palette text pairs meet WCAG AA (4.5:1) in the shipped stylesheet", () => {
  const css = fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "../../isomorph_app/static/styles.css"), "utf8");
  const v = Object.fromEntries([...css.matchAll(/--([a-z0-9_-]+):\s*(#[0-9a-f]{6})\b/gi)].map((m) => [m[1], m[2]]));
  const bgs = ["bg", "surface", "surface-2", "sunken"];
  const fgs = ["text", "muted", "ok", "bad", "warn", "info", "paper"].concat(Object.keys(DOMAINS).map((d) => "d-" + d), ["d-none"]);
  assert.equal(Object.keys(DOMAINS).length, 12);
  const rows = [];
  for (const f of fgs) for (const b of bgs) {
    assert.ok(v[f] && v[b], "missing colour " + f + " or " + b);
    const r = contrastRatio(v[f], v[b]);
    rows.push([f, b, r]);
    assert.ok(r >= 4.5, `${f} ${v[f]} on ${b} ${v[b]} is ${r.toFixed(2)}:1`);
  }
  const ink = contrastRatio(v.ink, v.paper); // primary buttons
  assert.ok(ink >= 4.5, "ink on paper " + ink);
  const min = rows.reduce((a, b) => (b[2] < a[2] ? b : a));
  if (process.env.CONTRAST_REPORT) for (const [f, b, r] of rows) console.log(`contrast ${f} on ${b}: ${r.toFixed(2)}`);
  console.log(`contrast: ${rows.length} text/background pairs >= 4.5:1, lowest ${min[0]} on ${min[1]} ${min[2].toFixed(2)}:1; ink on paper ${ink.toFixed(2)}:1`);
});
t("domain note says when detection is uncertain and names the alternatives", () => {
  assert.equal(domainNoteText(null), null);
  assert.equal(domainNoteText({ domain: "logistics", low_confidence: false, runner_up: "economics" }), null);
  assert.equal(domainNoteText({ domain: "mathematics", low_confidence: true, runner_up: "mechanical_engineering", also_plausible: ["mechanical_engineering", "computer_science"] }),
    "low confidence, also plausible: Mechanical engineering, Computer science");
  assert.equal(domainNoteText({ domain: "ecology", low_confidence: true, runner_up: "logistics", also_plausible: [] }), "low confidence, also plausible: Logistics");
  assert.equal(domainNoteText({ domain: "unknown", low_confidence: true }), "domain not determined");
  assert.equal(domainNoteText({ domain: "physics", low_confidence: false, forced: "physics" }), "set by the run configuration");
});
t("featured heading never presents a weak match as a plain highlight", () => {
  assert.deepEqual(featuredHeading({ selection: { kind: "latest" } }), { eyebrow: "Latest finding", note: null, tone: "" });
  const older = featuredHeading({ selection: { kind: "latest_weak_older_shown", reason: "The newest investigation is weak." } });
  assert.equal(older.eyebrow, "Latest meaningful finding");
  assert.equal(older.note, "The newest investigation is weak.");
  const weak = featuredHeading({ selection: { kind: "latest_weak", reason: "only 1 element pair mapped" } });
  assert.match(weak.eyebrow, /weak match/);
  assert.equal(weak.tone, "warn");
});
t("perception decisions become one readable row each", () => {
  const rows = decisionRows({ entity_decisions: [
    { candidate: "rated", action: "dropped", rule: "participle", into: null, reason: "'rated' is a participle" },
    { candidate: "works", action: "merged", rule: "head_noun", into: "treatment works", reason: "shortened mention" }] });
  assert.equal(rows.length, 2);
  assert.equal(rows[0].text, "dropped");
  assert.equal(rows[1].text, "merged into 'treatment works'");
  assert.equal(rows[1].rule, "head noun");
  assert.deepEqual(decisionRows(null), []);
});
t("phase 16 helpers: atlas 3d projection, filtering, transplant, trajectories, what-if sliders", () => {
  assert.deepEqual(parseRoute("#/atlas"), { name: "atlas", runId: null });
  assert.deepEqual(parseRoute("#/atlas/run_42"), { name: "atlas", runId: "run_42" });

  const p0 = project3d([0, 0, 0], 0.5, 0.3, 1.0, 840, 520);
  assert.equal(Math.round(p0.sx), 420);
  assert.equal(Math.round(p0.sy), 260);
  const p1 = project3d([1.5, 0.5, -0.5], 0.8, 0.4, 1.2, 840, 520);
  assert.ok(Number.isFinite(p1.sx) && Number.isFinite(p1.sy) && p1.scale > 0);

  const items = [
    { id: "a", name: "Buffer Pool", domain: "computer_science", summary: "Retry storm queue", dynamics: ["queueing"] },
    { id: "b", name: "Governor Valve", domain: "mechanical_engineering", summary: "Regulates pressure", dynamics: ["negative_feedback"] },
  ];
  assert.equal(filterAtlasItems(items, "computer_science", "").length, 1);
  assert.equal(filterAtlasItems(items, "", "valve").length, 1);

  const prob = { nodes: [{ id: "q", label: "Queue", role: "buffer" }, { id: "db", label: "Pool", role: "sink" }], edges: [{ id: "pe1", source: "q", target: "db", relation: "flows_to" }] };
  const analog = {
    nodes: [{ id: "buf", label: "Buffer", role: "buffer" }, { id: "proc", label: "Server", role: "sink" }, { id: "shed", label: "Admission Shedder", role: "regulator" }],
    edges: [{ id: "ae1", source: "buf", target: "proc", relation: "flows_to" }, { id: "ae2", source: "shed", target: "buf", relation: "inhibits" }],
  };
  const mp = { node_pairs: [["q", "buf", 0.9], ["db", "proc", 0.85]], edge_pairs: [{ source_edge: "pe1", target_edge: "ae1", status: "preserved" }] };
  const plan = buildTransplantPlan(prob, analog, mp);
  assert.equal(plan.graftedNodes.length, 1);
  assert.equal(plan.graftedNodes[0].analogId, "shed");
  assert.equal(plan.graftedEdges.length, 1);
  assert.equal(plan.graftedEdges[0].target, "q");
  const tLay = layoutTransplant(prob, analog, mp);
  assert.equal(tLay.nodes.filter((x) => x.grafted).length, 1);

  const chart = layoutTrajectoryChart({ title: "T", x: [1, 2, 3], baseline: [10, 12, 15], proposed: [10, 8, 6], reference: { value: 9, label: "SLA" } });
  assert.ok(chart.basePts.includes(",") && chart.propPts.includes(",") && chart.refY !== null);
  assert.ok(chart.deltaBandPath.startsWith("M") && chart.deltaBandPath.endsWith("Z"));
  assert.ok(chart.propAreaPath.startsWith("M") && chart.propAreaPath.endsWith("Z"));
  assert.equal(Math.round(chart.pctDelta), -60);
  const zeroChart = layoutTrajectoryChart({ title: "Z", x: [0, 1, 2], baseline: [0, 1, 2], proposed: [0, 0.4, 0.8] });
  assert.ok(Number(zeroChart.yTicks[0].label) >= 0, "non-negative series must not show negative y ticks");
  assert.equal(layoutTrajectoryChart(null), null);

  const grid3d = manifoldGrid3d(0.62, 0.34, 1.0, 840, 520);
  assert.equal(grid3d.rings.length, 2);
  assert.equal(grid3d.spokes.length, 6);
  assert.ok(grid3d.rings.every((r) => r.split(" ").length >= 48));

  const modelDef = { parameters: [
    { name: "servers", label: "Servers", integer: true, min_val: 1, min_inc: true, fixed: false, example_unit: "servers" },
    { name: "jobs", label: "Jobs", integer: true, fixed: true },
  ] };
  const sliders = extractSliderSpecs(modelDef, [
    { name: "servers", nominal: 4, low: 4, high: 4, unit: "servers" },
    { name: "jobs", nominal: 500, low: 500, high: 500, unit: "jobs" },
  ]);
  assert.equal(sliders.length, 1);
  assert.equal(sliders[0].name, "servers");
  assert.ok(sliders[0].min >= 1 && sliders[0].max > sliders[0].min && sliders[0].step === 1);

  assert.ok(playbookFor("close_feedback_loop").title.length > 5);
  assert.equal(playbookFor("unknown_concept"), null);
  assert.match(analogyBridge("PID loop", "mathematics", { node_pairs: [["boiler", "plant"]] }, [{ id: "boiler", label: "Boiler" }]), /'Boiler' maps to 'plant'/);
  assert.match(analogyBridge("Valve", "physics", { node_pairs: [] }, []), /Structural outline/);

  const modelIds = ["queue_service", "resource_allocation", "feedback_control", "buffer_store", "newton_cooling", "flow_network", "strip_rolling"];
  for (const mid of modelIds) {
    const tpl = starterTemplateFor(mid);
    assert.ok(tpl && tpl.parameters && Array.isArray(tpl.parameters.records), `starterTemplateFor(${mid})`);
    assert.ok(tpl.parameters.records.length >= 1, `${mid} must have parameter records`);
    for (const rec of tpl.parameters.records) {
      assert.equal(rec.kind, "user_input");
      assert.match(rec.source, /starter template/);
    }
  }
  const clonedA = starterTemplateFor("queue_service");
  const clonedB = starterTemplateFor("Queue & retries");
  clonedA.parameters.records[0].nominal = 999;
  assert.notEqual(clonedB.parameters.records[0].nominal, 999, "starterTemplateFor must return a fresh clone");
  assert.ok(starterTemplateFor("flow_network").parameters.network.edges.length >= 5);
  assert.ok(Array.isArray(starterTemplateFor("strip_rolling").parameters.categorical.material));
  assert.equal(starterTemplateFor("nonexistent_model"), null);
  assert.equal(Object.keys(STARTER_TEMPLATES).length, 7);
});
console.log(`ui helper tests passed: ${n}`);
