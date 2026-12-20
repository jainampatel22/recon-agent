// Headless screenshots of the running demo (make demo must be up).
// Walks the main flow: landing -> Open dashboard -> a mismatch -> approve -> audit log shows the approval.
// CHROMIUM_PATH points Playwright at an existing Chromium if its own download is missing.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const WEB = process.env.WEB_URL ?? "http://localhost:3201";
const OUT = new URL("../../docs/", import.meta.url).pathname;
const PUBLIC = new URL("../public/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
mkdirSync(PUBLIC, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, reducedMotion: "reduce" });
const page = await ctx.newPage();
const step = (s) => console.log(`- ${s}`);

// Dashboard overview, plus the product preview image the landing page shows.
await page.setViewportSize({ width: 1440, height: 1000 });
await page.goto(`${WEB}/app`);
await page.getByText("Where the money is").waitFor();
await page.screenshot({ path: `${PUBLIC}preview-overview.png` });
await page.screenshot({ path: `${OUT}dashboard-overview.png`, fullPage: true });
step("overview");

// Landing hero and evals section.
await page.setViewportSize({ width: 1440, height: 900 });
await page.goto(`${WEB}/`);
await page.getByRole("heading", { level: 1 }).waitFor();
await page.waitForFunction(() => {
  const img = document.querySelector('img[src="/preview-overview.png"]');
  return img && img.complete;
});
await page.screenshot({ path: `${OUT}landing-hero.png` });
const evals = page.locator("#evals");
await evals.scrollIntoViewIfNeeded();
await evals.screenshot({ path: `${OUT}landing-evals.png` });
step("landing");

// The flow: landing -> Open dashboard -> open a mismatch -> approve -> audit log.
await page.setViewportSize({ width: 1440, height: 1000 });
await page.goto(`${WEB}/`);
await page.getByRole("link", { name: "Open dashboard" }).first().click();
await page.waitForURL(`${WEB}/app`);
await page.getByText("Where the money is").waitFor();
await page.getByRole("link", { name: "Marketplace commission at wrong rate" }).first().click();
await page.waitForURL(/\/app\/mismatches\//);
await page.getByText("Evidence from each source").waitFor();
const approve = page.getByRole("button", { name: "Approve" });
if (await approve.count()) {
  await page.getByPlaceholder("Note (optional)").fill("Checked against contract annexure");
  await approve.click();
  await page.getByText(/Approved by /).waitFor();
  await page.waitForTimeout(300);
  step("approved the drafted action");
}
await page.screenshot({ path: `${OUT}mismatch-detail.png`, fullPage: true });

await page.getByRole("link", { name: "Approvals" }).first().click();
await page.waitForURL(`${WEB}/app/approvals`);
await page.getByRole("heading", { name: "Approval queue" }).waitFor();
await page.screenshot({ path: `${OUT}approvals.png`, fullPage: true });
step("approvals");

await page.getByRole("link", { name: "Audit log" }).first().click();
await page.waitForURL(`${WEB}/app/audit`);
await page.getByText("Hash chain verified").waitFor();
await page.getByRole("button", { name: /^approval\b/ }).click();
const row = page.locator("tbody tr", { hasText: "Checked against contract annexure" });
await row.first().waitFor();
await page.waitForTimeout(300);
await page.screenshot({ path: `${OUT}audit-log.png` });
step("audit log shows the approval");

await page.goto(`${WEB}/app/evals`);
await page.getByText("Seeded bug checks").waitFor();
await page.screenshot({ path: `${OUT}dashboard-evals.png`, fullPage: true });
step("evals");

// Mobile landing.
const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, reducedMotion: "reduce", isMobile: true, hasTouch: true });
const m = await mobile.newPage();
await m.goto(`${WEB}/`);
await m.getByRole("heading", { level: 1 }).waitFor();
await m.waitForTimeout(300);
await m.screenshot({ path: `${OUT}landing-mobile.png` });
await m.goto(`${WEB}/app`);
await m.getByText("Where the money is").waitFor();
await m.screenshot({ path: `${OUT}dashboard-mobile.png` });
step("mobile");

await browser.close();
console.log(`saved screenshots to ${OUT}`);
