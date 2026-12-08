// SalesCopilot 浏览器端到端（Playwright 无头）
//
// 默认只跑 Track A（可跑通）：
//   /  发拜访记录 -> 确认卡片 -> 确认入库 -> 回执「已记录…」
//
// CopilotKit 版加 --copilot 才跑（当前预期失败，保留为待办）：
//   /copilot 走自托管 GraphQL runtime，但 npm 1.89 客户端真正执行时走的是
//   AG-UI 实时 broker（connect/run + joinToken + SSE 主题订阅，见 docs/decisions.md 决策 15）。
//   仓库里完成的是协议层（/graphql 三操作 + info + 中断事件），浏览器点亮待 broker 实现。
//
// 前置：后端 8000 + 前端 3000 已起（scripts/start-demo.ps1）
// 跑法：npm install && npx playwright install chromium
//       node e2e.mjs            # 只跑 Track A
//       node e2e.mjs --copilot  # 加上 CopilotKit 页（预计失败）
//       node e2e.mjs --dir ../docs/screenshots
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:3000";
const WITH_COPILOT = process.argv.includes("--copilot");
const OUT = process.argv.includes("--dir")
  ? process.argv[process.argv.indexOf("--dir") + 1]
  : path.join(import.meta.dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });

// 每轮唯一公司名：副本库可能已有历史记录（is_new=false -> 标题变「确认跟进记录」）。
// 断言认「确认入库」按钮和回执文本，不认卡片标题 —— 否则测试会被上一轮的数据骗过。
const STAMP = Date.now() % 10000;
const C1 = `星云数据${STAMP}`;
const C2 = `启航科技${STAMP}`;
const text = (c) => `今天见了${c}的王总，对数据分析平台有兴趣，预算60万，说下周一前要初步方案`;
const results = [];

async function record(name, ok, detail = "") {
  results.push(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " | " + detail : ""}`);
  console.log(results[results.length - 1]);
}

const browser = await chromium.launch();
// 最小鉴权：后端把 X-Demo-Token 映射成 owner。默认 token 与 DEMO_USERS 默认值一致。
const DEMO_TOKEN = process.env.DEMO_TOKEN ?? "demo-token";
const page = await browser.newPage({
  viewport: { width: 1280, height: 900 },
  extraHTTPHeaders: { "X-Demo-Token": DEMO_TOKEN },
});
page.setDefaultTimeout(90_000);

try {
  // ---------- Track A：自绘 UI + SSE ----------
  await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
  await page.getByPlaceholder(/输入拜访记录/).waitFor();
  await record("TrackA 页面加载", true);

  await page.getByPlaceholder(/输入拜访记录/).fill(text(C1));
  await page.getByRole("button", { name: "发送" }).click();
  await page.getByRole("button", { name: "确认入库" }).waitFor();
  await record("TrackA 确认卡片弹出", true);

  const missing = await page.locator("text=缺").count();
  await record("TrackA 卡片字段完整（无缺失标红）", missing === 0, `missing=${missing}`);

  await page.screenshot({ path: path.join(OUT, "trackA-card.png"), fullPage: false });
  await page.getByRole("button", { name: "确认入库" }).click();
  await page.getByText(/已记录/).waitFor();
  await record("TrackA 确认入库回执", true, await page.getByText(/已记录/).first().textContent());

  // ---------- CopilotKit 版：/graphql 协议 + useCopilotAction 卡片 ----------
  if (WITH_COPILOT) {
    await page.goto(BASE + "/copilot", { waitUntil: "domcontentloaded" });
    await page.locator("textarea").first().waitFor();
    await record("Copilot 页面加载", true);

    await page.locator("textarea").first().fill(text(C2));
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "确认入库" }).waitFor();
    await record("Copilot 确认卡片弹出（/graphql 协议）", true);
    await page.screenshot({ path: path.join(OUT, "copilot-card.png"), fullPage: false });

    await page.getByRole("button", { name: "确认入库" }).click();
    await page.getByText(/已记录/).waitFor();
    await record("Copilot 确认入库回执", true, await page.getByText(/已记录/).first().textContent());
  } else {
    console.log("SKIP CopilotKit 页（需 AG-UI broker，见 docs/decisions.md 决策 15；加 --copilot 可试跑）");
  }
} catch (err) {
  await page.screenshot({ path: path.join(OUT, "FAIL.png"), fullPage: true }).catch(() => {});
  await record("浏览器 E2E", false, String(err).slice(0, 200));
} finally {
  await browser.close();
}

console.log("\n====\n" + results.join("\n"));
process.exit(results.some((r) => r.startsWith("FAIL")) ? 1 : 0);