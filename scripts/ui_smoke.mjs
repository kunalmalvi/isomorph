#!/usr/bin/env node
// Browser smoke test for the bundled ISOMORPH UI. It starts nothing: run a server first, for example
//   ISOMORPH_HOME=$(mktemp -d) python3 ./isomorph serve --no-browser --port 8765
// then, in the same shell session:
//   BASE=http://127.0.0.1:8765/ OUT=.scratch/ui-smoke node scripts/ui_smoke.mjs
//
// What it does: visits every nav page, runs the roller demo from the home page button, opens every run tab,
// saves full-page screenshots to $OUT, and fails (exit 1) on any console error, page error or CSP violation,
// on score or fraction bars whose rendered width is not proportional to their value, on a literal "null" line,
// on repeated caveat sentences, on oversized note boxes and on a visible focus outline around <main>.
//
// Environment:
//   BASE             server URL (default http://127.0.0.1:8765/)
//   OUT              screenshot directory (default .scratch/ui-smoke)
//   PLAYWRIGHT_CORE  directory to resolve "playwright-core" from (default: a normal import)
//   CHROME           browser executable (default: Playwright's own); a headless shell build works
//   RUN_TIMEOUT_MS   how long to wait for the demo run (default 180000)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const BASE = (process.env.BASE || "http://127.0.0.1:8765/").replace(/\/?$/, "/");
const OUT = process.env.OUT || ".scratch/ui-smoke";
const RUN_TIMEOUT = Number(process.env.RUN_TIMEOUT_MS || 180000);
const DEMO_TITLE = "Reduce silver or copper strip thickness"; // data/demo/roller_problem.json title
const DISCLAIMER_SENTENCE = "Simulation results come from simplified models with stated assumptions.";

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

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForFunction(() => !document.querySelector("#app .skeleton"), null, { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(600); // bar width transition is 0.4 s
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
    // ---------------------------------------------------------------- nav pages
    for (const [hash, name] of [["#/", "01-home"], ["#/new", "02-new"], ["#/knowledge", "03-knowledge"], ["#/learning", "04-learning"], ["#/settings", "05-settings"]]) {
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
        await page.click("details.match > summary");
        await page.waitForTimeout(600);
        await checkBars(page, "matches", 6);
      }
      if (tab === "validation") {
        const fitted = await page.$$eval(".model-card", (els) => els.filter((e) => /Parameters used/.test(e.innerText)).length);
        if (!fitted) fail("validation: no hypothesis used the fitted model (roller demo parameters were not applied)");
        else ok(`validation: ${fitted} hypotheses validated with the fitted model`);
        if (await page.$(".model-card .bar[data-fill]")) await checkBars(page, "validation", 2);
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

    // ---------------------------------------------------------------- narrow screen
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(runUrl + "/matches", { waitUntil: "domcontentloaded" });
    await settle(page);
    await page.click("details.match > summary");
    await page.waitForTimeout(600);
    await checkBars(page, "mobile matches", 6);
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
