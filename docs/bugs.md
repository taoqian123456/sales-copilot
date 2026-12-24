# 缺陷清单（SalesCopilot）

> 5 条主缺陷 + 2 条跨项目（campus-qa）。每条含：复现步骤、实际/预期、根因（代码位置）、修复建议、回归用例。
> 状态：已修复 3 / 已知边界 2。面试挑 **BUG-001、BUG-002** 讲，它们最能体现"测试逼出设计修正"。

---

## BUG-001｜重复确认导致重复入库（P1 · 已修复）

| 项 | 内容 |
|---|---|
| 模块 | HITL / 写库 |
| 严重程度 | 严重（数据重复，报表失真） |
| 优先级 | P1 |
| 复现率 | 3/3 |

**前置**：`server/.venv` 就绪；临时库（conftest 已隔离）。

**步骤**
1. 注释掉 `agent/nodes.py:220-221` 的 `written` 护栏
2. `pytest tests/test_idempotency.py -q`
3. 或手工：`POST /api/chat` → `POST /api/confirm` → 再 `POST /api/confirm`

**实际**：`customers` / `followups` 各新增 1 条（共 2 条）。
**预期**：第二次确认幂等，库中仍 1 条。

**根因**：LangGraph 对已结束线程再次 `resume` 会从入口重跑；`mcp_write_node` 没有幂等护栏。
**修复**：`if state.get("written"): return "已入库"`，写节点只执行一次。
**回归**：`HITL-006` —— HTTP 不变量 + `test_written_guard_blocks_second_write` 节点单测。

**面试一句**：这条是"测试逼出来的设计修正"，而且 HTTP 用例测不到护栏，必须单测到节点（破坏实验证明）。

---

## BUG-002｜服务重启后首次确认静默重放卡片，需二次确认才落库（P1 · 已知边界）

| 项 | 内容 |
|---|---|
| 模块 | HITL / 状态持久化 |
| 严重程度 | 严重（用户以为没点上；不再点则记录丢失） |
| 优先级 | P1 |
| 复现率 | 3/3 |

**前置**：HITL 状态存于 `MemorySaver`（`agent/graph.py:78`，仅进程内存）。

**步骤**
1. `POST /api/chat?thread_id=rs-1`（触发确认卡片，状态 `awaiting_confirm`）
2. 重启服务（或清空内存 checkpointer）
3. `POST /api/confirm?thread_id=rs-1 {"confirmed":true}`
4. 再调一次 confirm

**实际**（真实进程重启实测，2026-12-24）：
```
chat       -> awaiting_confirm          （卡片正常弹出）
# 杀掉 uvicorn 进程 → 重新启动
confirm#1  -> 200 done  reply="我是销售助理。发一段拜访记录…"   ← 不是报错，是一条闲聊回复
confirm#2  -> 200 done  reply="我是销售助理。发一段拜访记录…"
DB rows    -> 0                          ← 一条都没写
```
**预期**：重启后 confirm 应返回 409 / 可读的"会话已失效，请重新提交"，且不能返回 `done`。

**根因**：`MemorySaver` 重启即丢。`resume()` 用 `Command(resume=...)` 调 `graph.invoke`，线程不存在时 LangGraph 从入口重跑，但**没有用户消息**，`router` 对空输入判成 `chat` → 走 `chat_reply` → 返回 200 `done` + 固定话术，写库分支根本没进入。

**为什么危险**：返回的是 **200 + done**，前端会当成功处理，用户以为记下了；实际是静默丢单。比 500 更难发现。

**两种路径的唯一区别（客户端几乎无法感知）**

| 场景 | HTTP | status | reply | 库 |
|---|---|---|---|---|
| 正常确认 | 200 | `done` | 已记录【某某科技】的跟进… | 1 条 |
| 重启后确认 | 200 | `done` | **我是销售助理。发一段拜访记录…** | **0 条** |

→ 状态码和 status **完全一样**，只有 reply 内容和数据库终态能区分。所以测试断言必须落到 **reply 语义 + DB 行数**，只看 status 会漏。

**修复建议**：① 换 Postgres/Redis checkpointer（根治）；② 短期在 `resume` 前用 `graph.get_state()` 校验线程存在，缺失直接 409 + 明确文案；③ 前端对 `done` 但 `reply` 为空/异常的情况要兜底提示。
**回归**：`HITL-009`（待自动化）——断言重启后 confirm 返回 4xx，且**绝不返回 `done`**、库中 0 条。

**面试一句**：这不是"报错"，是"200 + done 的静默丢单"——比报错难发现得多，因为我一开始以为它会 500 或报线程不存在。

---

## BUG-003｜FastAPI 简单类型参数默认按 query 解析，收不到 JSON body（P2 · 已修复）

| 项 | 内容 |
|---|---|
| 模块 | API 契约 |
| 严重程度 | 一般（功能不可用，但有明确报错） |
| 优先级 | P2 |
| 复现率 | 3/3 |

**步骤**：定义 `def chat(thread_id: str, message: str)`，发送 JSON body `{"message":"..."}`。
**实际**：422 `{"detail":[{"loc":["body","message"],"msg":"Field required"}]}`。
**预期**：从 body 正确读取 `message`。

**根因**：FastAPI 对非 Pydantic 的简单类型参数默认按 query 解析。
**修复**：改成 `class ChatRequest(BaseModel): message: str`，`def chat(thread_id: str, req: ChatRequest)`。
**回归**：`HITL-001`。

---

## BUG-004｜mcp 2.x 破坏性升级导致服务无法启动（P2 · 已修复）

| 项 | 内容 |
|---|---|
| 模块 | 依赖 / 环境 |
| 严重程度 | 一般（干净环境装不上就起不来） |
| 优先级 | P2 |
| 复现率 | 3/3 |

**步骤**：全新 venv → `pip install -r requirements.txt`（未锁上界时）→ 启动。
**实际**：`ImportError`：`FastMCP` 已改名 `MCPServer`。
**预期**：干净环境安装后可直接启动。

**根因**：`mcp` 2.x 为破坏性变更，而项目使用 v1 写法。
**修复**：`requirements.txt` 锁 `mcp>=1.2,<2`。
**回归**：`SEC-006`（干净环境安装冒烟），建议进 CI。

---

## BUG-005｜任务只有 pending 状态，提醒只增不减（P2 · 待产品确认）

| 项 | 内容 |
|---|---|
| 模块 | 任务 / 提醒 |
| 严重程度 | 一般（体验与数据累积） |
| 优先级 | P2 |
| 复现率 | 3/3 |

**步骤**：连续录入多条带 `next_action` 的拜访记录 → 反复打开面板 / 调 `/api/reminders`。
**实际**：`tasks` 始终 `status='pending'`，无完成/关闭接口；提醒条数单调增长。
**预期**：任务可标记完成/取消，提醒随之消失。

**根因**：数据模型缺状态流转，且未提供 `complete/cancel` 接口。
**修复建议**：加 `PATCH /api/tasks/{id}/status`，面板支持"完成"；或按 `due_date` 过期自动归档。
**回归**：`TASK-006`。

---

## 附录｜跨项目缺陷（campus-qa）

| 编号 | 标题 | 级别 | 状态 |
|---|---|---|---|
| BUG-006 | 删除知识库文档后索引未失效，已删内容仍被检索 | P1 | 已确认（未修） |
| BUG-007 | 重建索引非原子，中途失败导致全站降级 | P1 | 已确认（未修） |

> 目的：展示能跨项目迁移测试视角（数据一致性 + 可用性），不要求修完。

---

## 附：如何复现 BUG-002（5 分钟，面试可现场演）

```powershell
cd D:\deepseek\创作2\sales-copilot\server
# 1) 起服务（mock，免 Key）
$env:LLM_MOCK="1"
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000
# 2) 发一条记录（另开窗口）
curl.exe -X POST "http://127.0.0.1:8000/api/chat?thread_id=demo-rs" `
  -H "Content-Type: application/json" -H "X-Demo-Token: demo-token" `
  -d '{\"message\":\"今天见了某某科技的王经理\"}'
# 3) Ctrl+C 停服务，再起一次（内存 checkpointer 清空）
# 4) 再 confirm：会重新返回 awaiting_confirm；再 confirm 一次才 done
curl.exe -X POST "http://127.0.0.1:8000/api/confirm?thread_id=demo-rs" `
  -H "Content-Type: application/json" -H "X-Demo-Token: demo-token" `
  -d '{\"confirmed\":true}'
```
