// Headless check of a deployed (or local) web app, through the same-origin /api rewrite:
// landing -> Open dashboard -> a mismatch -> approve -> the audit log shows the approval.
//   WEB_URL=https://recon-agent-eosin.vercel.app node scripts/verify-live.mjs
// CHROMIUM_PATH points Playwright at an existing Chromium if its own download is missing.
// SHOT=path.png saves a screenshot of the audit log at the end.
// LIVE_RUN=1 also presses Run again and checks the live model wrote the run (the sidebar shows "live: <model>").
import { chromium } from "playwright";

const WEB = (process.env.WEB_URL ?? `http://localhost:${process.env.WEB_PORT ?? 3201}`).replace(/\/$/, "");
const NOTE = `live check ${new Date().toISOString().slice(0, 19)}`;
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, reducedMotion: "reduce" });
page.setDefaultTimeout(45000);
const step = (s) => console.log(`ok  ${s}`);

try {
  await page.goto(`${WEB}/`);
  await page.getByRole("heading", { level: 1 }).waitFor();
  step(`landing ${WEB}/ (${await page.title()})`);

  await page.getByRole("link", { name: "Open dashboard" }).first().click();
  await page.waitForURL(`${WEB}/app`);
  await page.getByText("Where the money is").waitFor();
  await page.getByText(/Public demo: data resets/).waitFor({ timeout: 8000 }).catch(() => {}); // only on the public demo
  const header = (await page.locator("main").innerText()).replace(/\s+/g, " ");
  const risk = /Money at risk ?(₹[\d,]+\.\d{2})/.exec(header)?.[1] ?? "?";
  const mode = (await page.locator("aside").first().innerText()).match(/Demo mode|live: \S+/)?.[0] ?? "?";
  const publicNote = header.includes("Public demo: data resets when the server restarts");
  step(`dashboard: money at risk ${risk}, writer badge "${mode}", public demo note ${publicNote ? "shown" : "absent"}`);

  if (process.env.LIVE_RUN === "1") {
    if (!mode.startsWith("live: ")) throw new Error(`expected a live writer badge, got "${mode}"`);
    await page.getByRole("button", { name: "Run again" }).click();
    await page.getByRole("button", { name: "Running" }).waitFor({ state: "detached", timeout: 90000 });
    const sub = (await page.locator("main").innerText()).replace(/\s+/g, " ");
    const by = /explanations by (.+?) · (run-\w+)/.exec(sub);
    if (!by || !by[1].startsWith("live: ")) throw new Error(`run was not written by a live model: ${by?.[1] ?? "?"}`);
    const riskAfter = /Money at risk ?(₹[\d,]+\.\d{2})/.exec(sub)?.[1] ?? "?";
    step(`Run again: ${by[2]} explanations by ${by[1]}, money at risk ${riskAfter} (engine, same as before: ${riskAfter === risk})`);
    if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT.replace(/\.png$/, "-live-run.png") });
  }

  // Open mismatches from the dashboard table until one still waits for a person (a shared public demo may
  // already have some approved by an earlier visitor).
  const hrefs = await page.locator('main a[href^="/app/mismatches/"]').evaluateAll((as) => [...new Set(as.map((a) => a.getAttribute("href")))]);
  const approve = page.getByRole("button", { name: "Approve" });
  let opened = false;
  for (const href of hrefs) {
    await page.goto(`${WEB}/app`);
    await page.getByText("Where the money is").waitFor();
    await page.locator(`main a[href="${href}"]`).first().click();
    await page.waitForURL(/\/app\/mismatches\//);
    await page.getByText("Evidence from each source").waitFor();
    await page.getByText("Drafted action").first().waitFor();
    await page.waitForTimeout(500);
    if (await approve.count()) {
      opened = true;
      break;
    }
  }
  if (!opened) throw new Error("no mismatch waiting for approval");
  const title = await page.getByRole("heading", { level: 1 }).innerText();
  const writtenBy = (await page.getByText("written by:").first().innerText()).replace(/\s+/g, " ").trim();
  step(`mismatch "${title}" ${decodeURIComponent(page.url().split("/").pop())}: ${writtenBy}`);

  await page.getByPlaceholder("Note (optional)").fill(NOTE);
  await approve.click();
  await page.getByText(/Approved by /).first().waitFor();
  step("approved the drafted action");

  await page.getByRole("link", { name: "Audit log" }).first().click();
  await page.waitForURL(`${WEB}/app/audit`);
  await page.getByText("Hash chain verified").waitFor();
  await page.getByRole("button", { name: /^approval\b/ }).click();
  await page.locator("tbody tr", { hasText: NOTE }).first().waitFor();
  step(`audit log has the approval ("${NOTE}") and the hash chain verifies`);
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
  console.log("live check passed");
} catch (err) {
  console.error(`FAILED at ${page.url()}: ${err.message.split("\n")[0]}`);
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT.replace(/\.png$/, "-fail.png") });
  process.exitCode = 1;
} finally {
  await browser.close();
}
