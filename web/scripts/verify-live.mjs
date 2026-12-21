// Headless check of a deployed (or local) web app, through the same-origin /api rewrite:
// landing -> Open dashboard -> a mismatch -> approve -> the audit log shows the approval.
//   WEB_URL=https://recon-agent.vercel.app node scripts/verify-live.mjs
// CHROMIUM_PATH points Playwright at an existing Chromium if its own download is missing.
// SHOT=path.png saves a screenshot of the audit log at the end.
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
  const header = (await page.locator("main").innerText()).replace(/\s+/g, " ");
  const risk = /Money at risk ?(₹[\d,]+\.\d{2})/.exec(header)?.[1] ?? "?";
  const mode = (await page.locator("aside").first().innerText()).match(/Demo mode|live: \S+/)?.[0] ?? "?";
  const publicNote = header.includes("Public demo: data resets when the server restarts");
  step(`dashboard: money at risk ${risk}, writer badge "${mode}", public demo note ${publicNote ? "shown" : "absent"}`);

  await page.getByRole("link", { name: "Marketplace commission at wrong rate" }).first().click();
  await page.waitForURL(/\/app\/mismatches\//);
  await page.getByText("Evidence from each source").waitFor();
  const writtenBy = (await page.getByText("written by:").first().innerText()).replace(/\s+/g, " ").trim();
  step(`mismatch ${decodeURIComponent(page.url().split("/").pop())}: ${writtenBy}`);

  const approve = page.getByRole("button", { name: "Approve" });
  await approve.waitFor();
  await page.getByPlaceholder("Note (optional)").fill(NOTE);
  await approve.click();
  await page.getByText(/Approved by /).first().waitFor();
  step("approved the drafted dispute");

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
