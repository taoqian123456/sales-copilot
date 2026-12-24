// SalesCopilot 浏览器端到端（Playwright 无头）
//
// 5 条主链路（默认全跑）：
//   1. 录入 → 确认卡片 → 确认入库 → 回执「已记录…」
//   2. 驳回（带原因）→ 重新出卡片 → 确认入库
//   3. 自然语言查询 → 有结果或明确空态
//   4. 右侧面板渲染 → 两个区块在、无错误态
//   5. 跨租户（需 SECOND_TOKEN，否则 SKIP）
//
// 前置：后端 8000 + 前端 3000 已起（scripts/start-demo.ps1）
// 跑法：
//   npm install && npx playwright install chromium
//   node e2e.mjs                          # 跑 1-4
//   $env:SECOND_TOKEN="tok-bob"; node e2e.mjs   # 加跑 5（需后端 DEMO_USERS 含该 token）
//   node e2e.mjs --copilot                # 额外试跑 CopilotKit 页（当前预期失败）
//   node e2e.mjs --dir ../docs/screenshots
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:3000";
const DEMO_TOKEN = process.env.DEMO_TOKEN ?? "demo-token";
const SECOND_TOKEN = process.env.SECOND_TOKEN ?? "";
const WITH_COPILOT = process.argv.includes("--copilot");
const OUT = process.argv.includes("--dir")
  ? process.argv[process.argv.indexOf("--dir") + 1]
  : path.join(import.meta.dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });

// 每轮唯一公司名：副本库有历史数据，is_new 会变、卡片标题会变；
// 断言只认「确认入库」按钮和回执文本，不认标题。
const STAMP = Date.now() % 10000;
const C1 = `星云数据${STAMP}`;
const C2 = `启航科技${STAMP}`;
const C3 = `长风物流${STAMP}`;
const text = (c) => `今天见了${c}的王总，对数据分析平台有兴趣，预算60万，说下周一前要初步方案`;

const results = [];
function record(name, ok, detail = "") {
  const tag = ok === null ? "SKIP" : ok ? "PASS" : "FAIL";
  results.push(`${tag} ${name}${detail ? " | " + detail : ""}`);
  console.log(results[results.length - 1]);
}
function fail(name, err) {
  results.push(`FAIL ${name} | ${String(err).slice(0, 200)}`);
  console.log(results[results.length - 1]);
}

// 浏览器来源：优先用系统已装的 Chrome / Edge（国内下载 Playwright 自带 Chromium 常超时）。
//   PW_CHANNEL=chrome  -> Google Chrome
//   PW_CHANNEL=msedge  -> Microsoft Edge
//   不设 -> 先试 chrome，失败再回退到 Playwright 自带 Chromium
async function launchBrowser() {
  const prefer = process.env.PW_CHANNEL;
  if (prefer) return chromium.launch({ channel: prefer });
  try {
    return await chromium.launch({ channel: "chrome" });
  } catch {
    console.log("系统 Chrome 启动失败，回退到 Playwright 自带 Chromium（需先 npx playwright install chromium）");
    return chromium.launch();
  }
}

const browser = await launchBrowser();
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 900 },
  extraHTTPHeaders: { "X-Demo-Token": DEMO_TOKEN },
});
const page = await ctx.newPage();
page.setDefaultTimeout(90_000);

const input = () => page.getByPlaceholder(/输入拜访记录/);
const send = () => page.getByRole("button", { name: "发送" });

/** 独立跑一条链路：失败不影响后面 */
async function step(name, fn) {
  try {
    await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    await input().waitFor();
    await fn();
  } catch (err) {
    await page.screenshot({ path: path.join(OUT, `FAIL-${name}.png`), fullPage: true }).catch(() => {});
    fail(name, err);
  }
}

// ---------- 1. 录入 → 确认入库 ----------
await step("1 录入确认入库", async () => {
  await input().fill(text(C1));
  await send().click();
  await page.getByRole("button", { name: "确认入库" }).waitFor();
  await page.screenshot({ path: path.join(OUT, "1-confirm-card.png") });
  await page.getByRole("button", { name: "确认入库" }).click();
  await page.getByText(/已记录/).waitFor();
  record("1 录入确认入库", true, (await page.getByText(/已记录/).first().textContent())?.trim());
});

// ---------- 2. 驳回 → 重抽 → 再确认 ----------
await step("2 驳回纠错", async () => {
  await input().fill(text(C2));
  await send().click();
  await page.getByRole("button", { name: "确认入库" }).waitFor();

  await page.getByRole("button", { name: "驳回" }).click();
  const reason = page.getByPlaceholder(/驳回原因/);
  await reason.waitFor();
  await reason.fill("客户名请写全称，联系人补一下");
  await page.screenshot({ path: path.join(OUT, "2-reject-reason.png") });
  await page.getByRole("button", { name: "提交驳回" }).click();

  // 重抽后应再次出现确认卡片（不是结束流程）
  await page.getByRole("button", { name: "确认入库" }).waitFor();
  record("2 驳回后重新出卡片", true);
  await page.getByRole("button", { name: "确认入库" }).click();
  await page.getByText(/已记录/).waitFor();
  record("2 驳回后可再次确认入库", true);
});

// ---------- 3. 自然语言查询 ----------
await step("3 自然语言查询", async () => {
  await input().fill("上周联系过哪些客户？");
  await send().click();
  // 允许两种正确结果：有结果列表 / 明确空态；不允许一直转圈或报错
  const found = page.getByText(/为你找到以下/);
  const empty = page.getByText(/没有符合条件/);
  await Promise.race([found.waitFor(), empty.waitFor()]);
  const which = (await found.count()) ? "有结果" : "明确空态";
  await page.screenshot({ path: path.join(OUT, "3-query.png") });
  record("3 查询有明确响应", true, which);
});

// ---------- 4. 右侧面板渲染 ----------
await step("4 面板渲染", async () => {
  await page.getByText("今日待跟进").waitFor();
  await page.getByText("停滞客户提醒").waitFor();
  const body = await page.locator("body").innerText();
  const bad = /加载失败|Failed to fetch|Internal Server Error|error/i.test(body);
  await page.screenshot({ path: path.join(OUT, "4-side-panel.png") });
  record("4 面板两个区块在，且无错误态", !bad);
});

// ---------- 5. 跨租户（可选） ----------
if (SECOND_TOKEN) {
  await step("5 跨租户隔离", async () => {
    const ctx2 = await browser.newContext({
      viewport: { width: 1280, height: 900 },
      extraHTTPHeaders: { "X-Demo-Token": SECOND_TOKEN },
    });
    const p2 = await ctx2.newPage();
    await p2.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    await p2.getByPlaceholder(/输入拜访记录/).waitFor();
    const body = await p2.locator("body").innerText();
    // demo 租户刚建的 C1，bob 看不到
    if (body.includes(C1)) throw new Error(`跨租户泄露：bob 看到了 ${C1}`);
    await p2.screenshot({ path: path.join(OUT, "5-cross-tenant.png") });
    await ctx2.close();
    record("5 跨租户不可见", true);
  });
} else {
  record("5 跨租户隔离", null, "未设置 SECOND_TOKEN，跳过（见文件头注释）");
}

// ---------- CopilotKit（可选，预期失败，保留为待办） ----------
if (WITH_COPILOT) {
  await step("6 CopilotKit", async () => {
    await page.goto(BASE + "/copilot", { waitUntil: "domcontentloaded" });
    await page.locator("textarea").first().waitFor();
    await page.locator("textarea").first().fill(text(C3));
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "确认入库" }).waitFor();
    await page.getByRole("button", { name: "确认入库" }).click();
    await page.getByText(/已记录/).waitFor();
    record("6 CopilotKit 页确认入库", true);
  });
}

await browser.close();
console.log("\n====\n" + results.join("\n"));
process.exit(results.some((r) => r.startsWith("FAIL")) ? 1 : 0);
