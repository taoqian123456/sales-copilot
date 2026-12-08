# 浏览器端到端（tests/e2e）

Playwright 无头 Chromium，跑真实后端 + 真实前端，不用桩。

## 跑法

```bash
# 前置：后端 8000 + 前端 3000 已起（scripts/start-demo.ps1 会同时起两个）
npm install
npx playwright install chromium
node e2e.mjs                 # 只跑 Track A（可跑通）
node e2e.mjs --copilot       # 追加 CopilotKit 页（当前预期失败，见下）
node e2e.mjs --dir ../docs/screenshots
```

环境变量 `BASE_URL` 可改前端地址（默认 `http://127.0.0.1:3000`）。

## 覆盖范围

| 用例 | 状态 | 说明 |
|---|---|---|
| Track A 页面加载 + 发拜访记录 | ✅ | 首页自绘 UI + SSE 事件流 |
| 确认卡片弹出 | ✅ | 断言「确认入库」按钮出现 |
| 卡片字段完整 | ✅ | 卡片内「缺」徽标计数为 0 |
| 确认入库回执 | ✅ | 断言「已记录…」文本 |
| CopilotKit 页（`/copilot`） | ⏸ 待办 | 后端 `/graphql` 协议层已完成；npm 1.89 客户端执行面走 AG-UI 实时 broker（`connect`/`run` + `joinToken`/`realtime.clientUrl`/`topic` + SSE 主题订阅），尚未实现，见 `docs/decisions.md` 决策 15 |

`--copilot` 保留是为了「现状可复现」：跑一遍能看到它卡在哪一步，而不是把没做完的部分藏起来。

## 两条断言约定（踩过坑，别改回去）

1. **每轮用唯一公司名**（时间戳后缀）。副本库可能已有历史记录，同一客户会让卡片标题从「确认建档」变成「确认跟进记录」，按标题断言就会假失败。
2. **断言认按钮和回执文本**，不认卡片标题。

## 证据

截图默认写 `tests/e2e/shots/`（gitignored，属于每次运行的临时产物）。归档到仓库的证据在 `docs/screenshots/`。