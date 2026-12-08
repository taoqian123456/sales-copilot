# 前端布局与数据契约（web/ 蓝图）

> 状态：M4 进行中。本文只写**后端已锁定、不会变**的契约；CopilotKit 的具体
> 事件/schema 写法等依赖落地后按锁定版本文档补（见 `decisions.md` 决策 13）。

## 页面布局（规格 05，shadcn/ui 拼装）

```
┌────────────────────────────────────────────────┐
│ 顶部栏：SalesCopilot | 今日待跟进(N) 徽标/计数      │
├───────────────────────┬────────────────────────┤
│ 左侧 对话流             │ 右侧 面板                │
│ - 用户消息 / 助手回复    │ - 确认卡片（当前任务）     │
│ - 输入框 + 发送          │ - 今日待跟进列表          │
│                       │ - 停滞客户提醒            │
└───────────────────────┴────────────────────────┘
```

## 后端契约（已测，32 项测试背书）

### 对话（单一 HITL 机制）
- `POST /api/chat?thread_id=<id>` body `{"message": str}`
  → `{"status": "awaiting_confirm"|"done", "interrupt": {...}|null, "reply": str|null}`
- `POST /api/confirm?thread_id=<id>` body `{"confirmed": bool, "draft"?: dict, "reason"?: str}`
  → 同上（pending 时 status=done 且 reply 为"已记录…"）
- `POST /api/chat-stream?thread_id=<id>`（SSE，前端首选）
  - `event: node` `{"node": "router"|"extract"|"check_missing"|"confirm"|...}`
  - `event: interrupt` —— 确认卡片载荷（见下）
  - `event: done` `{"reply": str}`

### 确认卡片载荷（`interrupt.value`，type=confirm_customer_draft）
```json
{
  "type": "confirm_customer_draft",
  "draft": {
    "customer_name": "…", "contact_name": "…", "contact_role": "…",
    "industry": null, "scale": null, "needs": null, "intent": "对方案感兴趣",
    "deal_stage": "方案报价", "amount": 500000, "next_action": "…", "next_date": null
  },
  "is_new": true,
  "missing_fields": ["industry", "scale"],
  "duplicate_hint": "疑似已有客户：云杉科技（最近跟进 2026-11-18）" | null
}
```
- `is_new=true`：卡片展示客户建档字段（客户名/联系人/角色/行业/规模/意向阶段等），确认后 `create_customer` 建档
- `is_new=false`：只展示跟进字段（意向阶段/金额/承诺/下次日期），客户名等灰置或隐藏；`duplicate_hint` 提示条
- 缺失字段标红
- 驳回：`{"confirmed": false, "reason": "…"}` → 后端 revise 重抽（≤2 次）再出卡片

### 面板（不走 Agent）
- `GET /api/today-tasks?owner=demo` → 今日待跟进任务列表（due ≤ today）
- `GET /api/scan-stagnant?days=7` → 停滞客户
- `GET /api/reminders` → 合并提醒 `{kind: "stagnant"|"task_due", ...}`（顶部计数可直接用它）

## 组件清单（待 CopilotKit 版本落锁后实现）
- `components/ConfirmCard.tsx`（核心，规格 05 的交互：字段可编辑 + 确认/驳回 + 缺失标红 + is_new 双形态 + duplicate_hint 提示条）
- `components/TopBar.tsx`、`components/ChatPanel.tsx`、`components/SidePanel.tsx`（待跟进列表 / 停滞提醒）
- `hooks/useConfirmCustomerAction.ts`：`useCopilotAction(name="confirm_customer_draft", renderAndWaitForResponse=...)`
- `app/page.tsx`：两栏布局；`app/layout.tsx`：shadcn 主题 + 中文字体