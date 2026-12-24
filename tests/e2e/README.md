# 浏览器端到端（tests/e2e）

Playwright 无头 Chromium，跑真实后端 + 真实前端，不用桩。

## 跑法

```bash
# 前置：后端 8000 + 前端 3000 已起（scripts/start-demo.ps1 会同时起两个）
npm install
# 不需要 `npx playwright install chromium`：脚本默认用系统已装的 Chrome。
# 国内下载自带 Chromium 常超时（cdn.playwright.dev / googleapis 不可达）。

node e2e.mjs                              # 跑 1-4
$env:SECOND_TOKEN="tok-bob"; node e2e.mjs # 再加跑 5（跨租户，需后端 DEMO_USERS 含该 token）
node e2e.mjs --copilot                    # 追加 CopilotKit 页（当前预期失败，见下）
node e2e.mjs --dir ../docs/screenshots    # 截图归档
```

环境变量：`BASE_URL`（默认 `http://127.0.0.1:3000`）、`DEMO_TOKEN`（默认 `demo-token`）、`SECOND_TOKEN`（第二租户，缺省则用例 5 跳过）、`PW_CHANNEL`（`chrome` / `msedge`，缺省先试系统 Chrome）。

### 浏览器下载失败怎么办（国内常见）

`npx playwright install chromium` 会从 `cdn.playwright.dev` / `storage.googleapis.com` 拉 316MB，
国内经常超时。三种解法，按推荐排序：

1. **不下载**（本脚本默认）：直接用系统 Chrome，`node e2e.mjs` 即可；
2. 换 Edge：`$env:PW_CHANNEL="msedge"; node e2e.mjs`；
3. 走镜像：`$env:PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"; npx playwright install chromium`

## 覆盖范围（5 条主链路）

| # | 用例 | 断言什么 | 状态 |
|---|---|---|---|
| 1 | 录入 → 确认卡片 → 确认入库 | 出现「确认入库」按钮；点击后出现「已记录…」回执 | ✅ |
| 2 | 驳回（带原因）→ 重抽 → 再确认 | 提交驳回后**重新出现**确认卡片（不是结束流程）；再次确认成功 | ✅ |
| 3 | 自然语言查询 | 出现「为你找到以下…」或「没有符合条件的客户」——**必须有明确响应**，不允许空白/报错 | ✅ |
| 4 | 右侧面板渲染 | 「今日待跟进」「停滞客户提醒」两个区块都在，且页面无「加载失败 / Failed to fetch / 500」 | ✅ |
| 5 | 跨租户隔离 | 用第二个 token 打开页面，**看不到** demo 租户刚建的客户 | ⚠️ 需 `SECOND_TOKEN` |
| 6 | CopilotKit 页（`/copilot`） | 协议层已完成，浏览器执行面待 AG-UI broker | ⏸ 待办（`--copilot` 可复现卡点） |

## 三条断言约定（踩过坑，别改回去）

1. **每轮用唯一公司名**（时间戳后缀）。副本库可能已有历史记录，同一客户会让卡片标题从「确认建档」变成「确认跟进记录」，按标题断言就会假失败。
2. **断言认按钮和回执文本**，不认卡片标题。
3. **每条链路独立 `goto` 重置页面**，且单条失败不中断其余（`step()` 包了一层）——E2E 最怕"第一条挂了后面全不跑"。

## 证据

截图默认写 `tests/e2e/shots/`（gitignored，属于每次运行的临时产物）。归档到仓库的证据在 `docs/screenshots/`。
