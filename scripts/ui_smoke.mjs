#!/usr/bin/env node
// Browser smoke test for the bundled ISOMORPH UI. It starts nothing: run a server first, for example
//   ISOMORPH_HOME=$(mktemp -d) python3 ./isomorph serve --no-browser --port 8765
// then, in the same shell session:
//   BASE=http://127.0.0.1:8765/ OUT=.scratch/ui-smoke node scripts/ui_smoke.mjs
//
// What it does: visits every nav page, runs the roller demo from the home page button, opens every run tab,
// then exercises the parameter form (example parameters load into it, a non-numeric value is rejected client side,
// a run without parameters shows "No fitted model", "Add these parameters" prefills empty rows on the Parameters tab,
// the smoke test types values in, saves and reruns, and the hypothesis is then simulated with value bars), and runs
// every phase 12 worked example from New discovery to its Validation and Parameters tabs.
// Phase 13: screenshots at desktop (1440), tablet (820) and mobile (390) widths for home (empty and with runs), New
// discovery, every run tab and the knowledge library; checks that no two text labels inside the network and
// isomorphism SVGs overlap (bounding-box intersection) and that the home page counts equal GET /api/v1/overview.
// Match results must show a strength badge (weak, moderate or strong, data-strength) on every match row.
// It saves full-page screenshots to $OUT, and fails (exit 1) on any console error, page error or CSP violation,
// on score or fraction bars whose rendered width is not proportional to their value, on a literal "null" line,
// on repeated caveat sentences, on oversized note boxes and on a visible focus outline around <main>.
//
// Environment:
//   BASE             server URL (default http://127.0.0.1:8765/)
//   OUT              screenshot directory (default .scratch/ui-smoke)
//   PLAYWRIGHT_CORE  directory to resolve "playwright-core" from (default: a normal import)
//   CHROME           browser executable (default: Playwright's own); a headless shell build works
//   RUN_TIMEOUT_MS   how long to wait for the demo run (default 180000)
//   DOCS_DIR         if set, also save small desktop viewport JPEGs for the README there (docs/images)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const BASE = (process.env.BASE || "http://127.0.0.1:8765/").replace(/\/?$/, "/");
const OUT = process.env.OUT || ".scratch/ui-smoke";
const RUN_TIMEOUT = Number(process.env.RUN_TIMEOUT_MS || 180000);
const DEMO_TITLE = "Reduce silver or copper strip thickness"; // data/demo/roller_problem.json title
const DISCLAIMER_SENTENCE = "Simulation results come from simplified models with stated assumptions.";
const FORM_EXAMPLE = "office_heating_demo"; // its text without parameters gives a 'No fitted model' close_feedback_loop
const FORM_CONCEPT = "close_feedback_loop";
const NEW_EXAMPLES = ["water_network_demo", "milk_buffer_demo", "office_heating_demo", "coffee_cooling_demo", "checkout_queue_demo"];
const WIDTHS = [["desktop", 1440, 900], ["tablet", 820, 1180], ["mobile", 390, 844]];
const RUN_TABS = ["progress", "matches", "transformations", "hypotheses", "validation", "parameters", "report"];

async function loadChromium() {
  if (process.env.PLAYWRIGHT_CORE) {
    const require = createRequire(path.join(path.resolve(process.env.PLAYWRIGHT_CORE), "/"));
    return require("playwright-core").chromium;
  }
  return (await import("playwright-core")).chromium;
}

const failures = [];
const fail = (msg) => { failures.push(msg); console.error("FAIL " + msg); };
const ok = (msg) => console.log("ok   " + msg);

async function shot(page, name) {
  const file = path.join(OUT, name + ".png");
  await page.screenshot({ path: file, fullPage: true });
  ok("screenshot " + file);
}

/** With DOCS_DIR set, also save a small viewport-only JPEG for the README (desktop only). */
async function docShot(page, name) {
  if (!process.env.DOCS_DIR) return;
  fs.mkdirSync(process.env.DOCS_DIR, { recursive: true });
  await page.screenshot({ path: path.join(process.env.DOCS_DIR, name + ".jpg"), type: "jpeg", quality: 80 });
  ok("docs screenshot " + name);
}

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForFunction(() => !document.querySelector("#app .skeleton"), null, { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(1000); // bar width transition is 0.4 s, mapping lines draw in over 0.9 s
}

async function go(page, hash) {
  await page.goto(BASE + hash, { waitUntil: "domcontentloaded" });
  await settle(page);
}

/** Rendered bar fill must match its data-fill value (fraction 0..1) within 1.5 percentage points. */
async function checkBars(page, where, minBars) {
  const bars = await page.$$eval(".bar[data-fill]", (els) => els.filter((e) => e.offsetParent !== null).map((e) => {
    const i = e.querySelector("i");
    const inner = e.clientWidth;
    return { want: Number(e.dataset.fill), got: inner ? i.getBoundingClientRect().width / inner : -1, label: e.getAttribute("aria-label") };
  }));
  if (bars.length < minBars) return fail(`${where}: expected at least ${minBars} visible value bars, found ${bars.length}`);
  let bad = 0;
  for (const b of bars) {
    if (!(Math.abs(b.got - b.want) <= 0.015)) { bad++; fail(`${where}: bar "${b.label}" renders ${(b.got * 100).toFixed(1)}% for value ${(b.want * 100).toFixed(1)}%`); }
  }
  const distinct = new Set(bars.map((b) => b.got.toFixed(3))).size;
  if (bars.length > 1 && distinct < 2) fail(`${where}: all ${bars.length} bars render at the same width`);
  if (!bad) ok(`${where}: ${bars.length} bars proportional to their values (${distinct} distinct widths)`);
}

async function checkText(page, where) {
  const text = await page.evaluate(() => document.getElementById("app").innerText);
  if (text.split("\n").some((l) => l.trim() === "null" || l.trim() === "undefined")) fail(`${where}: a literal null/undefined line is rendered`);
  const caveats = await page.$$eval("details p.muted, .notice", (els) => els.map((e) => e.textContent));
  for (const c of caveats) {
    const n = c.split(DISCLAIMER_SENTENCE).length - 1;
    if (n > 1) fail(`${where}: caveat repeats "${DISCLAIMER_SENTENCE}" ${n} times`);
    const sentences = c.split(/(?<=[.!?])\s+/).map((s) => s.trim().toLowerCase()).filter((s) => s.length > 30);
    const dup = sentences.find((s, i) => sentences.indexOf(s) !== i);
    if (dup) fail(`${where}: caveat repeats a sentence: "${dup.slice(0, 80)}"`);
  }
}

/** No two text labels inside a labelled SVG (network drawing, isomorphism view) may intersect on screen. */
async function checkLabels(page, where, minSvgs = 0) {
  const res = await page.$$eval("svg[data-labels]", (svgs) => svgs.filter((s) => s.getBoundingClientRect().width > 0).map((s) => {
    const boxes = [...s.querySelectorAll("text")].filter((t) => t.textContent.trim()).map((t) => {
      const r = t.getBoundingClientRect();
      return { t: t.textContent, x: r.left, y: r.top, w: r.width, h: r.height };
    });
    const hits = [];
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j], e = 0.5; // half a pixel of tolerance for anti-aliasing
      if (a.x + e < b.x + b.w && b.x + e < a.x + a.w && a.y + e < b.y + b.h && b.y + e < a.y + a.h) hits.push(a.t + " / " + b.t);
    }
    return { cls: s.getAttribute("class"), n: boxes.length, hits };
  }));
  if (res.length < minSvgs) return fail(`${where}: expected at least ${minSvgs} labelled drawings, found ${res.length}`);
  let bad = 0;
  for (const r of res) for (const h of r.hits) { bad++; fail(`${where}: labels overlap in ${r.cls}: ${h}`); }
  if (!bad && res.length) ok(`${where}: ${res.length} drawings, ${res.reduce((s, r) => s + r.n, 0)} labels, none overlap`);
}

/** The home page counts must be the numbers GET /api/v1/overview returns. */
async function checkHomeCounts(page, where) {
  const api = await page.evaluate(async () => (await (await fetch("/api/v1/overview")).json()).counts);
  const want = { investigations: api.investigations, experiments: api.experiments, supported: api.hypotheses.supported, refuted: api.hypotheses.refuted,
    inconclusive: api.hypotheses.inconclusive, untested: api.hypotheses.untested };
  const got = await page.$$eval("[data-count]", (els) => Object.fromEntries(els.map((e) => [e.dataset.count, Number(e.querySelector("b").textContent.replace(/[^0-9]/g, ""))])));
  const diff = Object.keys(want).filter((k) => got[k] !== want[k]);
  if (diff.length) fail(`${where}: home counts differ from the API: ` + diff.map((k) => `${k} shows ${got[k]}, API ${want[k]}`).join("; "));
  else ok(`${where}: home counts equal the API (${JSON.stringify(want)})`);
  return want;
}

/** Every match row carries a strength badge (weak, moderate or strong) and its text agrees with data-strength. */
async function checkStrengthBadges(page, where) {
  const badges = await page.$$eval("details.match .pill.strength", (els) => els.map((e) => ({ s: e.dataset.strength, t: e.textContent.trim() })));
  const rows = await page.$$eval("details.match", (els) => els.length);
  if (!rows) { fail(`${where}: no match rows rendered`); return; }
  const bad = badges.filter((b) => !["weak", "moderate", "strong"].includes(b.s) || b.t !== b.s + " match");
  if (badges.length !== rows) fail(`${where}: ${badges.length} strength badges for ${rows} match rows`);
  else if (bad.length) fail(`${where}: bad strength badges: ` + JSON.stringify(bad));
  else ok(`${where}: ${badges.length} strength badges (${[...new Set(badges.map((b) => b.s))].join(", ")})`);
}

async function openFirstMatch(page) {
  await page.$eval("details.match", (d) => { d.open = true; });
  await page.waitForFunction(() => document.querySelector("details.match svg.isograph"), null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(1000); // mapping lines draw in over 0.9 s
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const chromium = await loadChromium();
  const launch = { headless: true, args: ["--no-sandbox", "--disable-gpu", "--no-zygote", "--single-process"] };
  if (process.env.CHROME) launch.executablePath = process.env.CHROME;
  const browser = await chromium.launch(launch);
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addInitScript(() => {
    window.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => window.__csp.push(e.violatedDirective + " " + (e.blockedURI || "inline") + " " + (e.sample || "")));
  });
  const page = await context.newPage();
  page.on("console", (m) => { if (m.type() === "error") fail("console error: " + m.text()); });
  page.on("pageerror", (e) => fail("page error: " + e.message));
  page.on("requestfailed", (r) => { if (!r.url().includes("/events")) fail("request failed: " + r.url() + " " + (r.failure() || {}).errorText); });
  const cspCheck = async (where) => {
    const v = await page.evaluate(() => window.__csp.splice(0));
    for (const x of v) fail(`${where}: CSP violation ${x}`);
  };

  try {
    // ---------------------------------------------------------------- home without runs, three widths
    for (const [label, w, hgt] of WIDTHS) {
      await page.setViewportSize({ width: w, height: hgt });
      await go(page, "#/");
      await checkHomeCounts(page, "home empty " + label);
      if (await page.$$eval("[data-start-example]", (els) => els.length) < 6) fail("home empty: expected 6 worked example cards");
      if (!/No finished investigation yet/.test(await page.textContent("#app"))) fail("home empty: no honest empty state for the featured isomorphism");
      await cspCheck("home empty " + label);
      await shot(page, "00-home-empty-" + label);
    }
    await page.setViewportSize({ width: 1440, height: 900 });

    // ---------------------------------------------------------------- nav pages
    for (const [hash, name] of [["#/", "01-home"], ["#/new", "02-new"], ["#/atlas", "02b-atlas"], ["#/knowledge", "03-knowledge"], ["#/learning", "04-learning"], ["#/settings", "05-settings"]]) {
      await go(page, hash);
      const h1 = await page.textContent("#app h1").catch(() => null);
      if (!h1 || /went wrong|not found/i.test(h1)) fail(`${hash}: page did not render (h1: ${h1})`);
      const outline = await page.evaluate(() => { const m = document.getElementById("main"); m.focus(); return getComputedStyle(m).outlineStyle; });
      if (outline !== "none") fail(`${hash}: <main> shows a focus outline (${outline})`);
      await checkText(page, hash);
      await cspCheck(hash);
      await shot(page, name);
    }
    await go(page, "#/knowledge");
    await page.click("#app a.card.link");
    await settle(page);
    if (!(await page.$("#app .card h2"))) fail("knowledge detail did not open");
    await checkLabels(page, "knowledge detail", 1);
    const kglyphs = await page.$$eval("#app a.kcard svg.glyph", (els) => els.length);
    if (kglyphs < 100) fail(`knowledge: only ${kglyphs} fingerprint glyphs in the list`);
    else ok(`knowledge: ${kglyphs} fingerprint glyphs`);
    await cspCheck("knowledge detail");
    await shot(page, "03b-knowledge-detail");

    // ---------------------------------------------------------------- demo run through the UI
    await go(page, "#/");
    if (await page.$("#demo")) {
      await page.click("#demo");
      ok("started the demo from the home page button");
    } else {
      await go(page, "#/new");
      await page.click(`button:has-text("${DEMO_TITLE}")`);
      await page.click('button[type="submit"]');
      ok("started the demo from the New discovery example (home already had runs)");
    }
    await page.waitForURL(/#\/run\/[^/]+\/progress/, { timeout: 30000 });
    const runUrl = page.url().replace(/\/progress$/, "");
    await page.waitForFunction(() => /100% complete/.test(document.getElementById("app").innerText), null, { timeout: RUN_TIMEOUT });
    await settle(page);
    ok("demo run finished: " + runUrl);
    await checkBars(page, "progress", 1);
    await checkText(page, "progress");
    await cspCheck("progress");
    await shot(page, "06-run-progress");

    for (const tab of ["matches", "transformations", "hypotheses", "validation", "report"]) {
      await page.goto(runUrl + "/" + tab, { waitUntil: "domcontentloaded" });
      await settle(page);
      if (tab === "matches") {
        await openFirstMatch(page);
        await checkBars(page, "matches", 6);
        await checkLabels(page, "matches", 1);
        await checkStrengthBadges(page, "matches");
        const graftBtn = await page.$("button.iso-tab:nth-of-type(2)");
        if (!graftBtn) fail("matches: missing Structural transplant toggle button");
        else {
          await graftBtn.click();
          await page.waitForTimeout(150);
          ok("matches: switched to Structural transplant mode");
          await (await page.$("button.iso-tab:nth-of-type(1)")).click();
        }
      }
      if (tab === "validation") {
        const fitted = await page.$$eval(".model-card", (els) => els.filter((e) => /Parameters used/.test(e.innerText)).length);
        if (!fitted) fail("validation: no hypothesis used the fitted model (roller demo parameters were not applied)");
        else ok(`validation: ${fitted} hypotheses validated with the fitted model`);
        if (await page.$(".model-card .bar[data-fill]")) await checkBars(page, "validation", 2);
        const trajs = await page.$$eval("svg.traj-svg", (els) => els.length);
        if (!trajs) fail("validation: expected computed trajectory SVG chart");
        else ok(`validation: ${trajs} computed trajectory SVG chart(s) rendered`);
      }
      if (tab === "hypotheses") {
        const hs = await page.$$eval("textarea.note", (els) => els.map((e) => e.getBoundingClientRect().height));
        if (!hs.length) fail("hypotheses: no note boxes");
        if (hs.some((x) => x > 100)) fail("hypotheses: a note box is taller than 100 px: " + hs.join(", "));
        else ok(`hypotheses: ${hs.length} note boxes, max ${Math.max(...hs).toFixed(0)} px`);
      }
      await checkText(page, tab);
      await cspCheck(tab);
      await shot(page, "07-run-" + tab);
    }

    // ---------------------------------------------------------------- parameter form: no fit -> add parameters -> simulated
    const examples = await page.evaluate(async () => (await (await fetch("/api/v1/examples")).json()).items);
    const heat = examples.find((e) => e.id === FORM_EXAMPLE);
    if (!heat) throw new Error("worked example " + FORM_EXAMPLE + " is not served by /api/v1/examples");
    await go(page, "#/new");
    await page.click(`button[data-example="${FORM_EXAMPLE}"]`);
    await page.waitForTimeout(300);
    const loaded = await page.$$eval("#param-details tr[data-param]", (els) => els.length);
    if (loaded !== heat.parameters.records.length) fail(`new discovery: ${loaded} parameter rows shown for ${heat.parameters.records.length} example records`);
    else ok(`new discovery: example loads its ${loaded} parameter records into the form`);
    if (!/illustrative user inputs/i.test(await page.textContent("#param-details"))) fail("new discovery: example parameters are not labelled illustrative");
    await checkText(page, "new discovery with parameters");
    await cspCheck("new discovery with parameters");
    await shot(page, "09-new-with-example-parameters");
    // client-side validation stops a bad value before any request
    await page.fill('#param-details tr[data-param="time_constant"] input[data-field="nominal"]', "abc");
    await page.click('button[type="submit"]');
    await page.waitForTimeout(300);
    if (!/value must be a number/.test(await page.textContent("#param-details"))) fail("new discovery: a non-numeric value was not rejected in the form");
    else ok("new discovery: non-numeric value rejected client side");
    if (!/#\/new$/.test(page.url())) fail("new discovery: the form submitted despite an invalid parameter");
    await shot(page, "10-new-invalid-parameter");
    // run the same text with no parameters at all
    await page.click("#clear-params");
    await page.waitForTimeout(200);
    if (await page.$$eval("#param-details tr[data-param]", (els) => els.length)) fail("new discovery: parameters were not removed");
    await page.click('button[type="submit"]');
    await page.waitForURL(/#\/run\/[^/]+\/progress/, { timeout: 30000 });
    const formRun = page.url().replace(/\/progress$/, "");
    await page.waitForFunction(() => /100% complete/.test(document.getElementById("app").innerText), null, { timeout: RUN_TIMEOUT });
    await page.goto(formRun + "/validation", { waitUntil: "domcontentloaded" });
    await settle(page);
    const card = `.model-card[data-hypothesis$="-${FORM_CONCEPT}"]`;
    if (!(await page.$(card))) throw new Error("no " + FORM_CONCEPT + " hypothesis in the run of " + FORM_EXAMPLE);
    if (!/No fitted model for this problem/.test(await page.textContent(card))) fail("form run: " + FORM_CONCEPT + " was simulated without parameters");
    if (await page.$(card + " .bar")) fail("form run: an untested hypothesis shows value bars");
    ok("form run: " + FORM_CONCEPT + " is 'No fitted model' without parameters");
    await shot(page, "11-validation-no-fitted-model");
    await page.click(card + ' button.add-missing[data-model="feedback_control"]');
    await page.waitForURL(/\/parameters$/, { timeout: 10000 });
    await settle(page);
    const prefilled = await page.$$eval("tr[data-param]", (els) => els.map((e) => e.dataset.param));
    const needed = ["plant_gain", "time_constant", "dead_time", "sample_time", "horizon", "disturbance_sd", "disturbance_time_constant", "measurement_noise_sd"];
    if (needed.some((n) => !prefilled.includes(n))) fail("parameters tab: missing rows were not added: " + needed.filter((n) => !prefilled.includes(n)).join(", "));
    const empty = await page.$$eval('tr[data-param] input[data-field="nominal"]', (els) => els.every((e) => e.value === ""));
    if (!empty) fail("parameters tab: a prefilled row already has a value (values must come from the user)");
    else ok(`parameters tab: ${prefilled.length} empty rows added for the missing parameters`);
    await cspCheck("parameters prefilled");
    await shot(page, "12-parameters-prefilled");
    const recs = Object.fromEntries(heat.parameters.records.map((r) => [r.name, r]));
    for (const name of prefilled) {
      const r = recs[name];
      if (!r) { fail("parameters tab: no example value for " + name); continue; }
      const sel = `tr[data-param="${name}"] `;
      await page.fill(sel + 'input[data-field="nominal"]', String(r.nominal));
      await page.fill(sel + 'input[data-field="low"]', String(r.low));
      await page.fill(sel + 'input[data-field="high"]', String(r.high));
      await page.fill(sel + 'input[data-field="unit"]', r.unit);
      await page.fill(sel + 'input[data-field="source"]', "typed in by the UI smoke test from the worked example's illustrative values");
    }
    await page.click("#save-params");
    await page.waitForURL(/\/progress$/, { timeout: 10000 });
    await page.waitForFunction(() => /100% complete/.test(document.getElementById("app").innerText), null, { timeout: RUN_TIMEOUT });
    await page.goto(formRun + "/validation", { waitUntil: "domcontentloaded" });
    await settle(page);
    const after = await page.textContent(card);
    if (!/Parameters used/.test(after) || /No fitted model/.test(after)) fail("after saving parameters: " + FORM_CONCEPT + " is still not simulated");
    else ok("after saving parameters: " + FORM_CONCEPT + " is simulated with the fitted model");
    if (!/user input/.test(after)) fail("after saving parameters: provenance 'user input' is not shown");
    const cardBars = await page.$$eval(card + " .bar[data-fill]", (els) => els.length);
    if (cardBars < 1) fail(`after saving parameters: expected a value bar on the ${FORM_CONCEPT} card, found ${cardBars}`);
    else ok(`after saving parameters: ${cardBars} value bar(s) on the ${FORM_CONCEPT} card`);
    await checkBars(page, "validation after parameters", 1);
    await checkText(page, "validation after parameters");
    await cspCheck("validation after parameters");
    await shot(page, "13-validation-after-parameters");
    const sensing = `.model-card[data-hypothesis$="-add_sensing"]`;
    if (await page.$(sensing)) {
      const t = await page.textContent(sensing);
      if (/No fitted model/.test(t) && !/needs: disturbance_measurement_sd\./.test(t)) fail("add_sensing should now list exactly disturbance_measurement_sd as missing: " + t.slice(0, 300));
      else ok("add_sensing lists exactly the one parameter still missing");
    }

    // ---------------------------------------------------------------- every new worked example end to end
    let waterRun = null;
    for (const ex of examples.filter((e) => NEW_EXAMPLES.includes(e.id))) {
      await go(page, "#/new");
      await page.click(`button[data-example="${ex.id}"]`);
      await page.waitForTimeout(200);
      await page.click('button[type="submit"]');
      await page.waitForURL(/#\/run\/[^/]+\/progress/, { timeout: 30000 });
      const u = page.url().replace(/\/progress$/, "");
      await page.waitForFunction(() => /100% complete/.test(document.getElementById("app").innerText), null, { timeout: RUN_TIMEOUT });
      await page.goto(u + "/validation", { waitUntil: "domcontentloaded" });
      await settle(page);
      const fitted = await page.$$eval(".model-card", (els) => els.filter((e) => /Parameters used/.test(e.innerText)).map((e) => e.dataset.hypothesis));
      if (!fitted.length) fail(`${ex.id}: no hypothesis was simulated with a fitted model`);
      else ok(`${ex.id}: simulated ${fitted.join(", ")}`);
      if (!/ILLUSTRATIVE INPUTS/.test(await page.textContent("#app"))) fail(`${ex.id}: validation does not say the inputs are illustrative`);
      if (ex.parameters.network && !/proposed/.test(await page.textContent(`.model-card[data-hypothesis="${fitted[0]}"] ul`))) fail(`${ex.id}: network summary does not mark the proposed edge`);
      await checkBars(page, ex.id + " validation", 2);
      await checkLabels(page, ex.id + " validation", ex.parameters.network ? 1 : 0);
      await checkText(page, ex.id + " validation");
      await cspCheck(ex.id + " validation");
      if (ex.id === "checkout_queue_demo") {
        const qTrajs = await page.$$eval("svg.traj-svg", (els) => els.length);
        if (!qTrajs) fail("checkout_queue_demo: expected computed trajectory SVG chart");
        else ok(`checkout_queue_demo: ${qTrajs} computed trajectory SVG chart(s) rendered`);
        const wi = await page.$("details.whatif-box summary");
        if (!wi) fail("checkout_queue_demo: missing What-If sandbox");
        else {
          const isOpen = await page.$eval("details.whatif-box", (d) => d.open);
          if (!isOpen) await wi.click();
          await page.waitForFunction(() => document.querySelectorAll("details.whatif-box input[type='range']").length > 0, null, { timeout: 5000 });
          await page.waitForTimeout(300);
          ok("checkout_queue_demo: What-If sandbox sliders initialized");
          await page.$eval("details.whatif-box", (d) => d.scrollIntoView({ block: "end" }));
          await docShot(page, "ui-whatif-trajectory");
        }
      }
      await shot(page, "14-example-" + ex.id + "-validation");
      await page.goto(u + "/parameters", { waitUntil: "domcontentloaded" });
      await settle(page);
      await checkText(page, ex.id + " parameters");
      await cspCheck(ex.id + " parameters");
      await shot(page, "15-example-" + ex.id + "-parameters");
      if (ex.id === "water_network_demo") waterRun = u;
    }

    // ---------------------------------------------------------------- command palette & 3D Atlas with active investigation
    await page.click("#cmdk-btn");
    await page.waitForSelector(".cmdk-modal", { timeout: 4000 });
    await page.keyboard.press("Escape");
    ok("command palette opens and closes on Escape");
    const featId = runUrl.split("/").pop();
    await go(page, "#/atlas/" + encodeURIComponent(featId));
    await page.waitForSelector("svg.atlas-stage circle", { timeout: 6000 });
    const dotCount = await page.$$eval("svg.atlas-stage .atlas-dot", (els) => els.length);
    if (dotCount < 100) fail(`atlas: expected >= 100 projected systems, got ${dotCount}`);
    else ok(`atlas: rendered ${dotCount} systems + active investigation diamond`);
    await cspCheck("atlas active");
    await shot(page, "19-atlas-active");
    await docShot(page, "ui-atlas");

    // ---------------------------------------------------------------- home with runs, featured isomorphism, three widths
    for (const [label, w, hgt] of WIDTHS) {
      await page.setViewportSize({ width: w, height: hgt });
      await go(page, "#/");
      await checkHomeCounts(page, "home " + label);
      const rows = await page.$$eval(".runrow", (els) => els.map((e) => ({ glyph: !!e.querySelector("svg.glyph"), score: e.querySelector(".rscore").textContent })));
      if (!rows.length || rows.some((r) => !r.glyph)) fail(`home ${label}: every finished investigation should show a fingerprint glyph`);
      if (!(await page.$(".hero svg.isograph"))) fail(`home ${label}: no isomorphism view for the latest finished investigation`);
      await checkLabels(page, "home " + label, 1);
      await cspCheck("home " + label);
      await shot(page, "20-home-" + label);
      if (label === "desktop") await docShot(page, "ui-home");
    }
    // the featured view draws exactly the recorded pairs of the newest finished run's top match
    const feat = await page.evaluate(async () => (await (await fetch("/api/v1/overview")).json()).featured);
    const links = await page.$$eval(".hero line.iso-link", (els) => els.length);
    if (links !== feat.match.mapping.node_pairs.length) fail(`home: ${links} mapping links drawn for ${feat.match.mapping.node_pairs.length} recorded pairs`);
    else ok(`home: featured isomorphism draws the ${links} recorded element pairs`);

    // ---------------------------------------------------------------- every page and run tab at tablet and mobile width
    for (const [label, w, hgt] of WIDTHS) {
      await page.setViewportSize({ width: w, height: hgt });
      await go(page, "#/new");
      await cspCheck("new " + label);
      await shot(page, "21-new-" + label);
      for (const tab of RUN_TABS) {
        await page.goto(waterRun + "/" + tab, { waitUntil: "domcontentloaded" });
        await settle(page);
        if (tab === "matches") await openFirstMatch(page);
        if (!/Closest analog/.test(await page.textContent("#finding"))) fail(`run ${label} ${tab}: the summary sentence does not state the closest analog`);
        if (await page.$$eval(".rail li", (els) => els.length) !== 9) fail(`run ${label} ${tab}: stage rail does not show 9 stages`);
        await checkLabels(page, `run ${label} ${tab}`, tab === "matches" || tab === "validation" || tab === "parameters" ? 1 : 0);
        await checkText(page, `run ${label} ${tab}`);
        await cspCheck(`run ${label} ${tab}`);
        await shot(page, `22-run-${tab}-${label}`);
        if (label === "desktop" && tab === "matches") { await page.$eval("details.match", (d) => d.scrollIntoView()); await page.evaluate(() => window.scrollBy(0, -170)); await docShot(page, "ui-run-matches"); }
        if (label === "desktop" && tab === "validation") { await page.$eval("svg.netgraph", (d) => d.scrollIntoView({ block: "center" })); await docShot(page, "ui-run-validation"); }
      }
      await go(page, "#/knowledge");
      await cspCheck("knowledge " + label);
      await shot(page, "23-knowledge-" + label);
      if (label === "desktop") await docShot(page, "ui-knowledge");
    }
    await page.setViewportSize({ width: 1440, height: 900 });

    // ---------------------------------------------------------------- narrow screen
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(runUrl + "/matches", { waitUntil: "domcontentloaded" });
    await settle(page);
    await openFirstMatch(page);
    await checkBars(page, "mobile matches", 6);
    await checkLabels(page, "mobile matches", 1);
    await checkStrengthBadges(page, "mobile matches");
    await cspCheck("mobile matches");
    await shot(page, "08-mobile-matches");
  } catch (e) {
    fail("smoke script error: " + (e && e.stack ? e.stack : e));
  } finally {
    await browser.close();
  }
  if (failures.length) {
    console.error(`\n${failures.length} problem(s) found`);
    process.exit(1);
  }
  console.log("\nui smoke passed");
}

main();
