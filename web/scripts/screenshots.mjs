// Headless screenshots of the running demo (make demo must be up).
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const WEB = process.env.WEB_URL ?? "http://localhost:3201";
const OUT = new URL("../../docs/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });

await page.goto(`${WEB}/`);
await page.getByText("Where the money is").waitFor();
await page.screenshot({ path: `${OUT}overview.png`, fullPage: true });

await page.getByRole("link", { name: "Marketplace commission at wrong rate" }).first().click();
await page.getByText("Evidence from each source").waitFor();
await page.screenshot({ path: `${OUT}mismatch-detail.png`, fullPage: true });

await page.goto(`${WEB}/approvals`);
await page.getByText("Approval queue").waitFor();
const first = page.getByRole("button", { name: "Approve" }).first();
await page.getByPlaceholder("Note (optional)").first().fill("Checked against contract annexure");
await first.click();
await page.waitForTimeout(400);
await page.screenshot({ path: `${OUT}approvals.png`, fullPage: true });

await page.goto(`${WEB}/audit`);
await page.getByText("Hash chain verified").waitFor();
await page.screenshot({ path: `${OUT}audit-log.png`, clip: { x: 0, y: 0, width: 1280, height: 1100 } });

await browser.close();
console.log(`saved screenshots to ${OUT}`);
