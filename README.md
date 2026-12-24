# SalesCopilot

![tests](https://github.com/taoqian123456/sales-copilot/actions/workflows/test.yml/badge.svg)
![pytest](https://img.shields.io/badge/pytest-46%20tests%20(44%2B2%20skip)-brightgreen)
![python](https://img.shields.io/badge/Python-3.13-3776AB)
![next](https://img.shields.io/badge/Next.js-16.4.6-black)
![node](https://img.shields.io/badge/Node-22-5FA04E)

面向 To B 销售的客户跟进 Agent：业务员拜访完客户，发一段文字（或语音），Agent 自动抽取客户/联系人/需求/预算/意向阶段/承诺事项，经**确认卡片**人工核对后写入 CRM，并支持自然语言查询、客户推荐与停滞/到期主动提醒。

![确认卡片（HITL）](docs/screenshots/trackA-card.png)

- **演示视频（2 分 27 秒，4.7 MB）**：[下载观看](docs/videos/SalesCopilot-演示-A版-final.mp4)（GitHub 不内嵌播放，打开后点 Download / View raw）
- **一键起（副本库隔离，不污染演示数据）**：`powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1`
- **测试**：`cd server && pytest` → 44 passed + 2 skipped（46 条；不碰演示库）
- **浏览器 E2E**：`tests/e2e/`（Playwright，5 条主链路：录入/驳回/查询/面板/跨租户；默认用系统 Chrome，免下载）

> 规格与计划见父目录 `sales-copilot-docs/`（00-05，v1.1）；技术决策见 `docs/decisions.md`（19 条 ADR）。
> **阶段档案**见 `docs/phases/00-阶段索引.md`：每个阶段一份报告（做了什么 / 怎么做的 / 验收了什么 / 踩坑与教训 / 产物清单 / 下一步）。

## 演示快速开始（录屏/交付用）

```powershell
# 1) 一键起（后端 8000 + 前端 3000，自动用全新副本库 data/crm_demo_run.db，演示库零污染）
#    ✔ 脚本已修复 UTF-8 BOM 问题：右键"使用 PowerShell 运行"或命令行运行均可
#    ✔ zip 包首次解压后第一次跑会自动自举：创建 .venv + 装后端依赖 + 生成演示数据
#       (seed_data.py，无需 LLM Key) + npm install 并构建前端（需联网；之后秒起）
#    ✔ 在此之前只需一步：把 server/.env.example 复制为 server/.env 并填入你的 LLM_API_KEY
#    ✔ 没有 Key 也能跑：不建 .env 时脚本自动切换离线桩模型（LLM_MOCK=1），
#       能完整体验「抽取 → 确认卡片 → 写库 → 建任务」，抽取结果为规则生成
powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
# 2) 浏览器打开
#     首页（主链路演示）: http://127.0.0.1:3000/
#     CopilotKit 附录   : http://127.0.0.1:3000/copilot
# 3) 录屏文案逐段复制：docs/demo-inputs.md；分镜脚本：docs/demo-video-script.md
```

## 没有 Key 也能体验（离线桩模式）

```powershell
cd server
$env:LLM_MOCK = "1"
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000
```

规则桩在 `server/agent/mock_llm.py`：按 Prompt 标题分派、返回结构合法的 JSON，不联网、不花钱。
它**不代表模型效果**（真实效果见下方评估基线），用途是让 clone 的人 5 分钟内看到主链路，
同时给 `tests/` 和浏览器 E2E 提供一个不依赖 Key 的稳定上游。

手动起（不依赖脚本）：`server/` 里 `.venv\Scripts\python -m uvicorn main:app --port 8000` +
`web/` 里 `npm install && npm run build && npm run start -- -p 3000`（zip 首次需先装 web 依赖并构建）。

## 状态

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M1（D1-D2） | 后端骨架：SQLite 数据层 + MCP Server(6 工具) + LangGraph 状态机 + FastAPI 服务 | ✅ 完成（2026-11-20） |
| M2（D3-D7） | 录入链路打通：抽取 -> 追问 -> 确认卡片(HITL) -> 写库 -> 建任务 | ✅ 真实 LLM 已跑通（`scripts/e2e_real_demo.py`，2026-11-21） |
| M3（D8-D14） | 录入侧做深：去重、驳回闭环、评估集起步 | 🟢 评估 4 轮迭代：抽取 **97.8%（44/45）**、查询 **100%（7/7）**（17 样本，真实 qwen-plus；README 评估表） |
| M4（D15-D21） | 查询/推荐 + 主动扫描 + 前端(CopilotKit+shadcn) | 🟢 **Track A 浏览器级 E2E 全 PASS（Playwright+真实模型，截图存档）**；CopilotKit 版后端 `/graphql` 协议层已验证（协议测试 5 条，全套 46 条）；`/copilot` 浏览器点亮待 AG-UI broker（决策 15，留档） |
| M5（D22-D28） | 评估收敛 + 部署 + 演示视频 | 🟢 演示视频 **2:27** 已交付（`docs/videos/`）；一键起 / 分镜脚本 / 输入速查 / `deploy/` 部署件就绪（默认绑 loopback）；公网部署待确认 |

## 踩坑记录

- **PowerShell + 中文脚本 = 必须 UTF-8 BOM**（2026-11-22 实测）：中文 Windows 上，
  Windows PowerShell 5.1 把无 BOM 的 UTF-8 .ps1 当 ANSI/GBK 读，中文注释解码成乱码
  并吞掉后面的 ASCII 标点（`param(`、引号、`$(`），脚本解析直接失败、右键"使用
  PowerShell 运行"一闪就没反应。修复：ps1 文件前 3 字节加 `EF BB BF`（UTF-8 BOM）。
  写 .ps1 时用编辑器选"UTF-8 with BOM"，或 `git` 提交时避免自动转码。
- **mcp 锁 <2**：pip 默认会装 mcp 2.x，其中 `FastMCP` 改名 `MCPServer` 且客户端 API 大变。
  本项目用 v1 写法（与教程一致），`requirements.txt` 已锁 `mcp>=1.2,<2`。
- **LangGraph 版本差异**：`Command` / `interrupt` 新版本统一从 `langgraph.types` 导入，
  nodes.py / graph.py 里做了 try 兼容，跑通即说明当前版本 OK。
- **重复确认会重复入库**（测试逼出来的）：对已结束的线程再次 resume，
  LangGraph 会从入口重跑。已加 `written` 护栏：mcp_write 只执行一次。
- **FastAPI 简单类型参数默认是 query 参数**：`def chat(thread_id: str, message: str)`
  收不到 JSON body（422 `message Field required`）。接 body 必须用 Pydantic 模型
  （`class ChatRequest(BaseModel)`），这是 FastAPI 最常见的新手坑。

## 架构（四层）

```
[Next.js + CopilotKit 前端]          <- 对话流 + 确认卡片（Human-in-the-loop）     （M4 开始）
        |  /api/chat /api/confirm
[FastAPI + LangGraph Agent 层]       <- 状态机：router/extract/merge/confirm/write/query
        |  工具实现 crm/services.py（与 MCP 同一份代码）
[MCP Server 工具层]                   <- 6 个工具：find/create/log_followup/query/timeline/recommend
        |
[SQLite CRM 数据库]                   <- customers/contacts/deals/followups/tasks
```

系统服务例外（不经过 Agent）：定时扫描器与"今日待跟进"面板 -> 直接调 db.py / REST 端点。

## 快速开始（后端）

```powershell
cd server                                  # （zip 解压后进入解压出的 SalesCopilot/server 目录）
# 0) 首次：创建虚拟环境并安装依赖（zip 里不含 .venv / node_modules / 数据库）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env                # 填你的 LLM_API_KEY
# 1) 数据层 + 业务层冒烟（不需要 LLM Key）
.\.venv\Scripts\python.exe scripts\smoke_db.py
# 2) 通过 MCP 协议调用工具冒烟（不需要 LLM Key）
.\.venv\Scripts\python.exe scripts\smoke_mcp.py
# 3) HITL 状态机全路径测试（桩 LLM，不需要 Key；16 条断言）
.\.venv\Scripts\python.exe scripts\test_graph_hitl.py
# 4) 造演示数据（30 客户 + 跟进/任务/停滞样本）
.\.venv\Scripts\python.exe scripts\seed_data.py
# 5) 起服务
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
#    验证：http://127.0.0.1:8000/health
#    面板：http://127.0.0.1:8000/api/today-tasks
# 6) 全量测试（46 条 = 44 passed + 2 skipped，不需要 LLM Key；conftest 强制临时库，绝不碰演示数据）
.\.venv\Scripts\python.exe -m pytest
# 7) 评估集（需要 LLM Key）：抽取字段准确率 + 查询参数准确率
.\.venv\Scripts\python.exe -X utf8 eval\run_eval.py
# 8) 真实端到端三动线（需要 LLM Key；在演示库副本上跑，crm.db 不受影响）
.\.venv\Scripts\python.exe -X utf8 scripts\e2e_real_demo.py
```

对话接口（M4 前端接入前先用 curl 验证链路）：

```powershell
# 所有 /api/* 都要带 X-Demo-Token（后端把它映射成 owner，见「多租户与最小鉴权」）
# 发一条拜访记录（会走到 confirm 中断，返回"等待确认"）
curl.exe -X POST "http://127.0.0.1:8000/api/chat?thread_id=demo-1" -H "Content-Type: application/json" -H "X-Demo-Token: demo-token" -d '{"message":"今天见了某某科技的采购王经理，他们对方案有兴趣，预算50万左右，下周三前给报价"}'
# 确认（body 即 respond 内容；thread_id 不变）
curl.exe -X POST "http://127.0.0.1:8000/api/confirm?thread_id=demo-1" -H "Content-Type: application/json" -H "X-Demo-Token: demo-token" -d '{"confirmed":true}'
# 流式版（M4 前端用它）：SSE，event: node / interrupt / done
curl.exe -N -X POST "http://127.0.0.1:8000/api/chat-stream?thread_id=demo-2" -H "Content-Type: application/json" -H "X-Demo-Token: demo-token" -d '{"message":"今天见了蓝海数据的张工"}'
```

## 多租户与最小鉴权

每个 `/api/*` 请求都要带 `X-Demo-Token`，后端把它映射成 `owner`（销售），
查询 / 写库 / 提醒 / 去重全部按这个 owner 过滤：

```powershell
# 默认只有一个演示 token（与前端 lib/api.ts 的默认值一致）
curl.exe -H "X-Demo-Token: demo-token" http://127.0.0.1:8000/api/today-tasks

# 演示两个租户：起服务前设置映射，之后 alice / bob 各用各的 token
$env:DEMO_USERS='{"tok-alice":"alice","tok-bob":"bob"}'
```

- 映射在 `settings.py::DEMO_USERS`（默认 `{"demo-token": "demo"}`），无效 token → **401**；
- 会话归属校验：拿别人的 `thread_id` 继续聊或确认 → **403**（`main.py::_ensure_thread_owner`）；
- 客户详情 `/api/customers/{id}` 跨租户 → **403**，不存在 → 404；
- 去重按 owner 做（`find_customer(..., owner=...)`）：A 销售不会命中 B 销售的客户。

> 这是**演示级**认证：没有密码、会话、角色权限，只把「谁的数据」从写死变成可验证的输入。
> 生产应替换成 JWT/OAuth + RBAC，并把 `/graphql`（CopilotKit runtime）也纳入同一套鉴权。

## 模型配置

`.env` 支持 GLM / DeepSeek / 阿里云百炼（都兼容 OpenAI 协议，改三个变量即可切换）：

| 变量 | GLM | DeepSeek | 阿里云百炼 |
|---|---|---|---|
| LLM_API_KEY | 智谱开放平台 Key | DeepSeek Key | 百炼 API-KEY（sk-，非账号 AK/SK） |
| LLM_BASE_URL | https://open.bigmodel.cn/api/paas/v4 | https://api.deepseek.com | https://dashscope.aliyuncs.com/compatible-mode/v1 |
| LLM_MODEL | glm-4-flash | deepseek-chat | qwen-plus / qwen-turbo / qwen-max（也托管 deepseek-v3/r1） |

> 已在 `.env.example` 里写好三种配置的注释块，取消注释你要的那组即可。

**多模型兜底（`LLM_FALLBACK_PROVIDERS`）**：主供应商失败（超时/限流/鉴权/5xx）时，
按 JSON 列表顺序自动切换下一个，全部失败才报错（错误信息列出每家失败原因）。例：

```ini
LLM_FALLBACK_PROVIDERS=[
  {"api_key":"sk-...","base_url":"https://dashscope.aliyuncs.com/compatible-mode/v1","model":"qwen-plus"},
  {"api_key":"sk-...","base_url":"https://api.deepseek.com","model":"deepseek-chat"}
]
```

另外两个自动兜底：① 模型名以 `qwen`/`deepseek`/`glm` 开头而 `base_url` 还是默认值时，
自动换成对应官方地址（治"百炼 Key + 忘改地址"）；② 模型返回的 JSON 带 ```` ```json ```` 围栏
也能解析，解析失败自动重试 1 次。单次请求超时 `LLM_TIMEOUT`（秒，默认 60）。

## 评估基线（真实 qwen-plus，2026-11-21 起）

| 轮次 | 抽取字段准确率 | 查询参数准确率 | 本轮做了什么 |
|---|---|---|---|
| 1 | 81.0%（17/21） | 40.0%（2/5） | 首轮真实基线 |
| 2 | 90.5%（19/21） | 100%（5/5） | query.md 补 keyword 规则+示例；extract.md 约束 next_action 带时间、stage 推断规则；后端支持 stage 多阶段并集 |
| 3 | 100%（21/21） | 100%（5/5） | 金标准校准到与 Prompt 同一标准（2 条） |
| 4 | 97.8%（44/45） | 100%（7/7） | testset 扩到 17 条（谈判边界/无承诺/金额更新）；修评估器自身两 bug（期望 None=反幻觉断言、next_action 两侧归一化）；extract.md 补"赢单=明确已完成语态" |

> 小样本基线（最新 11 抽取 + 6 查询），按"翻车样本 -> testset"的闭环持续加量。
> 真实动线演示：`scripts/e2e_real_demo.py`（录入 HITL + 查询推荐 + 提醒，三动线全通）；
> CopilotKit 协议版：`scripts/e2e_copilotkit_protocol.py`（/graphql 双程，真实模型）；
> 浏览器端到端：`tests/e2e/e2e.mjs`（Playwright，Track A 全链路；CopilotKit 页加 `--copilot`，当前待 AG-UI broker），截图在 `docs/screenshots/`。

## 已知边界（当前是演示版，不是生产系统）

- **鉴权是演示级**：`X-Demo-Token` 静态映射到 owner，没有密码/会话/角色权限；生产要换 JWT/OAuth + RBAC，并覆盖 `/graphql`。
- **状态在内存**：`MemorySaver` 只在本进程有效，服务重启会丢 HITL 线程；多 worker 需换 Postgres checkpointer。
- **SQLite 单机**：演示量级（30 客户 / 90 条跟进）够用，并发写与迁移要换 PostgreSQL。
- **提醒是"按需计算"**：打开页面才扫描，未接定时推送（APScheduler 已在依赖里，`services.build_reminders` 接口已留好）。
- **任务只有 pending**：没有完成/关闭状态与接口，提醒会持续累积。
- **`/copilot` 浏览器未点亮**：`/graphql` 协议层完成并测试，客户端执行面需 AG-UI 实时 broker（见 `docs/decisions.md` 决策 15）。
- **公网未部署**：`deploy/` 默认只绑 loopback，公网化需单独确认密钥与数据边界。

## 交付与验收

- 验收单：`docs/delivery-checklist.md`（三条主链路 + 证据位置 + 未决项）
- 阶段报告：`docs/phases/`（11 份，含根因分析与取舍）
- 决策记录：`docs/decisions.md`（19 条 ADR）
- 讲解稿：`docs/walkthrough-interview.md`（LangGraph / MCP / CopilotKit 三段的技术叙事）
- 部署与运维：`docs/deploy.md`（启动、健康检查、备份恢复、升级回滚、排障）
- 安全边界：`SECURITY.md`（密钥、鉴权、数据边界、未做的部分）

## 运维与可观测性

- **健康检查**：`GET /health` → `{"status":"ok","db":"ok","mode":"mock|real","version":"0.1.0"}`；
  DB 不可达返回 **503**，可直接做存活探针。
- **request_id 贯穿**：请求头带了就沿用、没带就生成，响应头回传 `X-Request-ID`，
  日志里自动带 `request_id / thread_id / owner / node / status / duration_ms`。
- **日志格式**：默认一行一条 JSON（`LOG_FORMAT=json`），本地调试可切 `text`。
- **CORS**：默认只放行本地 3000，不再用 `*`（`CORS_ORIGINS` 可覆盖）。