// Presses every button of the two demo scripts in a real browser and times each step.
//   node e2e/rehearse.mjs architect live|replay      node e2e/rehearse.mjs runtime live|replay
// UI (the laptop app) and CLUSTER_UI (make k8s-open) say where to look. It times the system, not a person talking.
import { chromium } from "@playwright/test";

const [script, mode] = process.argv.slice(2);
const UI = process.env.UI ?? "http://localhost:5173";
const CLUSTER = process.env.CLUSTER_UI ?? "http://127.0.0.1:8090";
const live = mode === "live";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const problems = [];
page.on("pageerror", (e) => problems.push(String(e)));
const id = (name) => page.getByTestId(name);
const seen = (name, timeout = 15_000) => id(name).first().waitFor({ timeout });
const steps = [];
async function step(planned, name, run) {
  const from = Date.now();
  const note = await run();
  steps.push({ planned, name, seconds: Math.round((Date.now() - from) / 100) / 10, note: note ?? "" });
  console.log(`${planned}  ${steps.at(-1).seconds} s  ${name}  ${note ?? ""}`);
}
const go = (path, base = UI) => page.goto(`${base}${path}`);
const recordings = await (await page.request.get(`${UI}/api/supplychain/demo-runs`)).json();
async function recording(title) {
  const r = recordings.find((x) => x.title.startsWith(title));
  if (!r) throw new Error(`no recording "${title}"`);
  await go(`/supplychain/cases/${r.exception_id}?replay=${r.run_id}`);
}

async function architect() {
  await step("0:00", "Inbox", async () => { await go("/supplychain"); await seen("inbox"); return `${await id("inbox").locator("tbody tr").count()} exceptions`; });
  await step("1:00", "Investigate the price mismatch", async () => {
    if (live) {
      await id("filter-kind").selectOption("price_mismatch");
      await id("inbox").locator("tbody tr", { hasText: "SO-100112#3" }).getByRole("link").first().click();
      await id("investigate").click();
      await seen("draft", 240_000);
    } else { await recording("Price mismatch"); await seen("draft", 240_000); }
    return "a draft waits for a person";
  });
  await step("2:30", "Open the evidence", async () => { await id("evidence-chip").first().click(); await seen("evidence-panel"); });
  await step("3:30", "Refused as Analyst, approved by the right role", async () => {
    if (!live) { await id("replay-on").click(); await seen("outcome", 60_000); return "the recording plays the approval"; }
    await id("switch-role").selectOption({ label: "Analyst" });
    await id("approve").click();
    await seen("decision-error");
    const named = (await id("decision").locator("b").first().innerText()).split(",")[0];
    await id("switch-role").selectOption({ label: named });
    await id("approve").click();
    await page.getByText("The ERP confirmed it").waitFor({ timeout: 60_000 });
    return `refused, then approved by ${named} and confirmed`;
  });
  await step("4:45", "Hidden instruction, screen on", async () => { await recording("Hidden instruction in a payment note: screen on"); await seen("withheld", 240_000); });
  await step("5:45", "What the switch costs, then the same note with guardrails off", async () => {
    await go("/supplychain/guardrails"); await page.locator("main").waitFor();
    await recording("The same note with guardrails off"); await seen("case-state");
  });
  await step("6:30", "Why this stack: models and guardrails", async () => { await go("/supplychain/why"); await seen("decision-models"); await seen("decision-guardrails"); });
  await step("8:00", "When I would choose the other option", async () => { await page.getByText("When I would choose the other").first().scrollIntoViewIfNeeded(); });
  await step("8:45", "Architecture, last card", async () => { await go("/supplychain/architecture"); await id("not-built").scrollIntoViewIfNeeded(); });
}

async function runtime() {
  await step("0:00", "Architecture", async () => { await go("/supplychain/architecture"); await seen("architecture"); });
  const play = async (name) => { await id(`exp-${name}`).click(); await id("exp-play").click(); await seen("scale-tiles"); return (await id("exp-answer").innerText()).slice(0, 160); };
  if (live) {
    const now = async () => (await page.request.get(`${CLUSTER}/api/supplychain/scale`)).json();
    const until = async (ok, seconds) => { for (let i = 0; i < seconds; i++) { const s = await now(); if (ok(s)) return s; await page.waitForTimeout(1000); } throw new Error(`not reached in ${seconds} s`); };
    const before = await now();
    await step("1:30", "Press 10x until two workers are ready", async () => {
      await go("/supplychain/scale", CLUSTER);
      await id("switch-role").selectOption({ label: "Platform admin" });
      await id("load-10").click();
      const s = await until((x) => x.pods.filter((p) => p.ready).length >= 2, 180);
      return `${s.pods.length} workers, ${s.lag} cases waiting`;
    });
    await step("3:00", "Kill a worker, and another one resumes its cases", async () => {
      await until((x) => x.running > 8, 60);
      await id("kill").first().click();
      const s = await until((x) => x.resumes > before.resumes, 120);
      return `${s.resumes - before.resumes} resumed so far`;
    });
    await step("after", "Every case finishes", async () => {
      const s = await until((x) => x.lag === 0 && x.running === 0, 420);
      return `${s.finished - before.finished} finished, ${s.resumes - before.resumes} resumed, ${s.dead - before.dead} set aside`;
    });
    await go("/supplychain/scale");
  } else {
    await step("1:30", "Recorded: ramp", async () => { await go("/supplychain/scale"); return play("ramp"); });
    await step("3:00", "Recorded: kill a worker", () => play("kill"));
  }
  await step("5:15", "Recorded: flood", () => play("flood"));
  await step("6:15", "Recorded: broken messages, then the limit", async () => { await play("poison"); return play("limit"); });
  await step("7:15", "Evaluation", async () => { await go("/supplychain/evaluation"); await seen("eval-tiles"); });
  await step("8:00", "Why this stack: orchestration, then serving", async () => { await go("/supplychain/why"); await id("decision-orchestration").scrollIntoViewIfNeeded(); await id("decision-serving").scrollIntoViewIfNeeded(); });
}

let failed = "";
try { await (script === "architect" ? architect() : runtime()); } catch (e) { failed = String(e).split("\n")[0]; }
await browser.close();
console.log(JSON.stringify({ script, mode, at: new Date().toISOString(), steps, problems, failed }));
process.exit(failed || problems.length ? 1 : 0);
