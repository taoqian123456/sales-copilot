# SalesCopilot 设计速览（文件地图）

> 详细决策与面试讲法见 `sales-copilot-docs/`（00-05）。本文件只放"文件在哪、数据怎么流"。

## 后端（server/）依赖方向

```
settings.py            # 环境变量 -> 全局配置（LLM 三件套 + 数据库路径）
   │
   ├─ crm/db.py        # SQLite 原始读写（只有 SQL，没有业务规则）
   │      ▲
   │      │
   ├─ crm/services.py  # 业务服务：find/create/log_followup/query/timeline/scan/today
   │      ▲ ▲        ▲     ← 单一事实来源
   │      │ │        │
   │  mcp_server/  agent/nodes.py   main.py(REST)
   │  （协议层包装）  （图节点直接调用）   （面板端点直接调用）
   │
   ├─ agent/           # LangGraph 状态机
   │     state.py  llm.py  prompts/  nodes.py  graph.py
   ├─ main.py          # FastAPI 入口：/api/chat /api/confirm /api/today-tasks /api/scan-stagnant
   ├─ scripts/         # 冒烟脚本 + 造数（不打 LLM）
   └─ eval/            # golden set + 评分脚本（M3 起用）
```

## 一次录入的数据流（M2 目标链）

1. 用户发文字 -> `/api/chat` -> `graph.invoke`（thread_id 贯穿）
2. `router` 判 `log_record` -> `extract` 调 LLM 抽 JSON + `services.find_customer` 判 is_new
3. `check_missing` 按 is_new 分叉检查 -> 缺字段进 `clarify`（追问并结束本轮，等用户回答）
4. 用户回答 -> `router` 识别为 clarify_reply -> `merge` 只补缺字段 -> `check_missing`
5. 字段齐 -> `confirm`：`interrupt()` 挂起，前端出确认卡片
6. 用户点确认 -> `/api/confirm` -> `Command(resume=...)` 恢复 -> `mcp_write` 写库 + 自动建任务
7. 用户点驳回 -> 回 `extract` 重抽（≤2 次），再出卡片；仍不行用户在卡片上直接改字段

## 关键"为什么"（详见 docs/03 决策 1-7）

- 确认后才写库：写操作不可逆，LLM 有幻觉；确认率本身就是评估指标。
- 单一 HITL 机制（interrupt + Command）：resume 是全网最难 debug 的点，杜绝两套并存。
- 查询用参数化工具而非 NL2SQL：安全可控、可评估。
- 扫描器/面板不走 Agent：定时任务不消耗 LLM 轮次，减少故障面。
- owner 从会话上下文取，不由模型发挥：团队视角的数据基础。