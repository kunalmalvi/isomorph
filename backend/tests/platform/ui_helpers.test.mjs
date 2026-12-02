// Run with: node tests/platform/ui_helpers.test.mjs  (from backend/). Exits non-zero on failure.
import assert from "node:assert/strict";
import {
  checkUpload, textFromUpload, errorMessage, parseSse, progressFraction, scoreBand, fmtScore, fmtPercent, relTime,
  breakdownRows, layoutMapping, filterSystems, mergeHypotheses, parseRoute, STAGES, EXAMPLES,
  gateRows, versionStatusText, correctableEntities, learnableTerm, LEARNING_LIMITS,
  parseNum, specIndex, validateRecordRow, validateNetwork, formToParameters, parametersToForm, missingParameters, addMissingRows,
  provenanceText, PARAM_LIMITS,
} from "../../isomorph_app/static/lib.js";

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
console.log(`ui helper tests passed: ${n}`);
