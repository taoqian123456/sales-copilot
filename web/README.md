# web（SalesCopilot 前端）

Next.js 16 App Router + TypeScript + Tailwind v4 + shadcn/ui，两条演示路径：

- `/`：Track A（自绘 UI + 直连后端 REST/SSE），**演示主线，浏览器 E2E 全通过**
- `/copilot`：CopilotKit 组件版（`CopilotKit runtimeUrl → 自托管 /graphql`），后端协议层已验证，浏览器点亮待 AG-UI broker

## 现状（2026-12-08）

- ✅ Track A：`app/page.tsx` 两栏布局 + `components/TopBar/ChatPanel/ConfirmCard/SidePanel`
  + `lib/api.ts`（SSE 事件流解析）+ `lib/types.ts`（与 `server/agent/nodes.py` 对齐）
- ✅ CopilotKit 版：`app/copilot/page.tsx` + `components/CopilotActionCard.tsx`，
  直连 `http://127.0.0.1:8000/graphql`（`server/copilotkit_runtime.py`，自实现 GraphQL 协议，零 pip 依赖），
  `useCopilotAction` 的 `renderAndWaitForResponse` 复用 `ConfirmCard`
- ✅ 构建通过（TS strict + 双路由 `/` `/copilot`）；后端 pytest 32/32
- 🔬 剩余：`/copilot` 浏览器端到端（npm 1.89 客户端执行面走 AG-UI broker，见 `../docs/decisions.md` 决策 15）

## 技术栈（已锁定版本）

- Next.js **16.4.6**（App Router + TypeScript + Tailwind v4）+ React 19
- shadcn/ui：card / button / badge / textarea / label / input / select / separator / scroll-area（`components/ui/*`）
- CopilotKit `@copilotkit/react-core` / `react-ui` / `react-textarea`（1.89.0，接线时按版本文档核对 API）

> ⚠️ `AGENTS.md`（Next 官方生成）：Next 16 有破坏性变更，写代码前先查
> `node_modules/next/dist/docs/`，不要凭训练记忆写。

## 本地运行

```bash
npm install
npm run dev     # http://localhost:3000（后端 uvicorn 需在 8000 起）
npm run build   # 生产构建（已验证通过）
npm run start -- -p 3000
```

浏览器 E2E（Playwright）：

```bash
cd ../tests/e2e && npm install && npx playwright install chromium && node e2e.mjs
```

## 对接蓝本

- 布局与后端契约：`../docs/frontend-layout.md`
- 接线路径与版本风险：`../docs/decisions.md` 决策 12/13/14（含 spike 实测结论 13+）
- 卡片交互规格：`../sales-copilot-docs/05-CopilotKit确认卡片.md`

## 下一步

1. （可选）实现 AG-UI broker，点亮 `/copilot` 页面：`connect`/`run` + `joinToken`/`realtime.clientUrl`/`topic` + SSE 主题订阅
2. 面板联动：确认入库后右侧「今日待跟进 / 停滞客户」自动刷新（当前需手点刷新）
3. 面板增强：任务完成/关闭接口 + 定时扫描推送