# 技术决策记录（ADR 精简版）

> 面试讲"为什么"时的速查表，也是新同学（未来的你）接手代码的入口。
> 每条：背景 -> 决定 -> 理由 -> 落点。完整版见 `sales-copilot-docs/03` 的"决策记录"。

## 1. 录入 = 抽取 → 确认 → 写库（人在环中）
- **背景**：直接把模型抽取结果写库，"抽错 = 脏数据"；老板最怕的是数据不可信。
- **决定**：复用 LangGraph 的 `interrupt()` 做**唯一的** HITL 机制——节点挂起、载荷给前端确认卡片、
  `Command(resume=...)` 恢复。
- **理由**：一套机制覆盖"新客户/老客户/驳回"全部路径；不发明第二套 HITL。
- **落点**：`agent/nodes.py::confirm_node`、`agent/graph.py::resume`、`main.py::/api/confirm`。

## 2. is_new 分流：新客要全量字段，老客只要 next_action
- **决定**：抽取前先 `find_customer` 判新旧；旧客户 draft 只保留 next_action/下一步。
- **理由**：老客信息在库里，重复录入带来的是覆盖风险而不是信息增益；也贴合销售真实动线。
- **落点**：`agent/nodes.py`（check 前后分支）、`crm/services.py::find_customer`（100/60 打分）。

## 3. 澄清合并 vs 全量重抽
- **决定**：clarify 用户回答补丁式并进 draft（`merge` 节点），不重新过一遍 extract。
- **理由**：省 token、避免一次重抽打翻已确认字段；2 轮澄清上限 + draft 里保留笔记。
- **落点**：`agent/nodes.py::clarify_node/merge_node`、`agent/prompts/clarify.md`。

## 4. 查询禁 NL2SQL，一律参数化工具
- **决定**：自然语言 -> 结构化参数 -> `query_customers(...)` 参数化 SQL。
- **理由**：NL2SQL 在 SQLite 上是事故源头（删库风险、列名幻觉）；参数白名单可校验可审计。
- **扩展（2026-11，真实评估逼出）**：`stage` 支持字符串或数组——"高意向"= 需求确认/方案报价/谈判
  的**并集**查询（db.py IN 子句、services._validate_stage、评估口径 _param_ok 同步）。
- **落点**：`agent/prompts/query.md`、`crm/db.py::query_customers`、`mcp_server/server.py::query_customers`。

## 5. 工具粒度"粗"：log_followup 一把梭
- **决定**：一次跟进 = upsert 客户/联系人/交易 + 自动建任务，全部在 `log_followup` 内完成。
- **理由**：Agent 少一次工具调度就少一个出错点；业务规则集中在服务层，MCP 只是薄壳。
- **落点**：`crm/services.py::log_followup`（校验阶段、自动 task、`created_at` 透传）。

## 6. MCP 边界：只承载"Agent 会话内"的工具
- **决定**：MCP 服务只暴露 Agent 节点要用的 6 个工具；扫描器/今日面板/提醒走 `db.py` + REST。
- **理由**：MCP 是 agent-session 层的协议；系统级定时任务不需要"模型在环"，直连数据层更稳。
- **落点**：`mcp_server/server.py` vs `main.py::/api/scan-stagnant、/api/reminders`。

## 7. owner 不交给模型发挥
- **决定**：owner 一律来自会话上下文（现为 `demo`），抽取 Prompt 禁止输出 owner。
- **理由**：谁的数据写错名字，比字段抽错更致命；这是多租户的第一道闸。
- **落点**：`agent/nodes.py::CURRENT_OWNER`、`extract.md` 字段清单（无 owner 字段）。

## 8. written 护栏：防重复确认重复入库
- **背景**：对已结束线程再 resume，LangGraph 会从入口重跑（测试 t4 逼出来的真实事故）。
- **决定**：`written` 布尔标志，mcp_write 节点只执行一次写入。
- **落点**：`agent/state.py`、`agent/nodes.py::mcp_write_node`。

## 9. 多模型兜底：主供应商 + 自动切换
- **决定**：`LLM_FALLBACK_PROVIDERS`（JSON 数组）按序兜底；模型名前缀自动匹配官方 base_url；
  JSON 围栏容忍 + 解析失败重试一次；`LLM_TIMEOUT`。
- **理由**：Key 是用户最贵的资源，配置错不该让链路直接死掉；也让"Demo 换 Key"零成本。
- **落点**：`settings.py`（providers/超时/预设表）、`agent/llm.py`（chat_text 兜底链、_parse_json）。

## 10. 测试即隔离：conftest 强制临时库
- **决定**：pytest 会话级 + 函数级临时 SQLite；`DATABASE_PATH` 一律 monkeypatch 到 tmp_path。
- **理由**：测试永不碰演示库 `data/crm.db`——这是协作规则"风险节点先确认"在代码层的表达。
- **落点**：`server/conftest.py`、`tests/*`（共 17 项）。

## 11. 版本锁定
- **决定**：`mcp>=1.2,<2`（2.x 把 FastMCP 改名 MCPServer，破坏性）；LangGraph 导入路径
  `langgraph.types` 带 `langgraph.graph` 兜底。
- **理由**：快节奏库不以"新版本"为准，以"锁过的版本"为准；升级时单独验证。
- **落点**：`requirements.txt`、`agent/graph.py` 顶部 try/except import。

## 12. SSE 接口形状：M4 前端接入的前提
- **决定**：`/api/chat-stream` 用 SSE 推送 node 事件 + interrupt 事件（确认卡片载荷），
  与 `/api/chat` 同享 thread_id/图实例。
- **理由**：前端需要"正在抽取/等待确认"的过程感；SSE 比 WebSocket 简单，与 CopilotKit 对接成本低。
- **落点**：`main.py::chat_stream`、`tests/test_http_hitl.py::test_chat_stream_sse_shape`。

## 13. 前端接入 CopilotKit 的路径（M4 决定，未最终落锁）
- **背景**：规格 05 的 `parameters: [...]` 是 CopilotKit 旧版 API；
  当前（2026，v2/并入 LangChain 生态后）的事件与 schema 写法已变
  （[LangChain 集成文档](https://docs.langchain.com/oss/python/langchain/frontend/integrations/copilotkit.md)、
  [CopilotKit Python SDK](https://deepwiki.com/CopilotKit/CopilotKit/5-python-sdk)），
  且有已知 issue（[#2011](https://github.com/CopilotKit/CopilotKit/issues/2011)）。
- **决定**：方案 = FastAPI 侧装 CopilotKit Python SDK 补 `/copilotkit/*` 路由（空实现 501 是它的占位）；
  前端 `CopilotProvider(runtimeUrl="http://127.0.0.1:8000")` + `useCopilotAction` 的
  `renderAndWaitForResponse` 渲染确认卡片；**落地前先按锁定版本文档核对事件/schema 写法**。
- **理由**：HITL 的前端一半必须与 LangGraph interrupt 配对，不能绕开框架自造轮子；
  API 变动风险大，故"装版本 -> 核对文档 -> 再写代码"。
- **落点**：`web/`（待 M4）、`main.py::/copilotkit/*`（占位）。

### 13+ 可行性 spike 实测结论（2026-11-21，探索 venv `server/.copilotkit-explore/`，不含 Key）
- **已验证**：`LangGraphAGUIAgent(name, graph=我们编译好的图)` 能直接包装现成图，
  `add_fastapi_endpoint(app, sdk, prefix="copilotkit")` 挂载后
  `GET /copilotkit/` 返回 `{"agents":[{name,type:"langgraph_agui"}],"sdkVersion":"0.1.97"}`。
- **协议路由（0.1.97 实测）**：info=`/copilotkit/`；执行=`POST /copilotkit/agent/{name}`
  （body: threadId/messages/actions/nodeName）；取态=`POST /copilotkit/agent/{name}/state`；action=`POST /copilotkit/action/{name}`。
  注意：不是 AGUI 规范路径 `run/agents/{name}`（返回 404），是 `agent/{name}`。
- **发现版本坑**：`CopilotKitSDK` 在 0.1.31 起**弃用**，要用 `CopilotKitRemoteEndpoint`；
  `LangGraphAGUIAgent` 没有 SDK 执行路由期待的 `.execute()`（它是 AG-UI `run` 流式接口），
  直接挂会 500 `no attribute 'execute'`。
- **落点（下一轮）**：写一个 `Agent(ABC)` 子类实现 `execute()`，把我们的图
  （`graph.invoke/astream` + interrupt 恢复）翻译成 CopilotKit 协议事件流；
  或等 CopilotKit 官方 AG-UI 执行路由补齐后再验。前端 npm 1.89 协议对齐最后一步须浏览器端到端验证。
- **风险提示**：copilotkit 0.1.97 依赖自带 langgraph/langchain 版本，装进工作 venv 前
  先在探索 venv 验证不破坏我们已锁的图；若冲突，用 sed 到的方案：独立进程代理或锁版本。

## 14. 自托管 CopilotKit runtime（/graphql，阶段5 落锁）
- **背景（版本黑洞实证）**：npm `@copilotkit/react-core` 1.89 用的是 **GraphQL remote
  runtime 协议**（`runtime-client-gql`，urql fetchExchange，整包 JSON）；pip `copilotkit`
  0.1.97 只提供 REST `/copilotkit/agent/*` 老协议 —— 二者协议不匹配，pip 包路线直接否决。
- **决定**：不装 pip copilotkit，**自己实现 GraphQL 契约**（`server/copilotkit_runtime.py`，
  零新增依赖）：`POST /graphql` 三个操作 availableAgents / loadAgentState /
  generateCopilotResponse；HITL = 图 interrupt -> Pending 确认卡片 + metaEvents
  LangGraphInterruptEvent；确认 -> resultMessage -> `resume(thread_id, payload)`。
- **协议要点（全部来自 web/node_modules 源码取证，见阶段5报告）**：
  `TextMessageOutput.content`=字符串数组、`ActionExecutionMessageOutput.arguments`=JSON 分片数组、
  thread 走 `agentStateMessage.threadId`、响应头必须回 `X-CopilotKit-Runtime-Version: 1.89.0`
  （客户端会比对，不一致抛 CopilotKitVersionMismatchError）。
- **理由**：0 新依赖、图与 HITL 全复用、协议可查（注释即文档）；"自托管 CopilotKit
  runtime"是完整体验链路。
- **落点**：`server/copilotkit_runtime.py`、`main.py::/graphql`、`web/app/copilot/page.tsx`、
  `web/components/CopilotActionCard.tsx`、`tests/test_copilotkit_runtime.py`（4 项）、
  `scripts/e2e_copilotkit_protocol.py`（真实模型协议 E2E）。

## 15. 浏览器联调实证：npm 1.89 自托管执行 = AG-UI 实时 broker（阶段7 判定）
- **浏览器实测抓到的事实**（Playwright 无头、真实 qwen-plus、副本库）：
  `GET /graphql/info` 成功后客户端 transport 判定为 "rest"，随后发
  `POST /graphql/agent/{name}/connect` 与 `/run`；响应经 `normalizeJoinCredentials`
  **硬性要求** `joinToken + realtime.clientUrl + realtime.topic`，再连 SSE/WS 主题、
  带重连游标/回放（observeThreadSession$）。即：**1.89 的自托管 REST 模式已经是
  AG-UI 实时 broker 协议**（凭证换取 + 主题订阅 + 消息部件流），不是简单一问一答。
- **推论（重要）**：pip `copilotkit==0.1.97` 的 `/copilotkit/agent/{name}` v1 REST 实现
  与 npm 1.89 客户端不在同一代协议（pip 是旧 REST，npm 是实时 broker）——两条路线
  都印证第 8 轮"版本黑洞"结论，且**不存在配置开关把 1.89 客户端切回简单 REST/GQL 执行**。
- **本轮证据**：`docs/screenshots/trackA-card.png`（首页确认卡片，浏览器级）、
  `e2e_browser` 日志（Track A 全 PASS + /copilot 的 connect/run 请求序列）。
- **状态与取舍**：Track A（自绘 UI，REST/SSE 直连）已**浏览器级完整可用** = 演示主线；
  /copilot（CopilotKit 组件）后端协议层已验证，**浏览器内点亮需实现 AG-UI broker**
  （join+SSE 事件流，约 1-2 天工作量）——按演示交付优先级搁置，路线留档。
## 16. 离线桩模式（`LLM_MOCK=1`）：让没有 Key 的人也能看到主链路

- **背景**：README 写"冒烟不需要 Key"，但主链路（抽取 → 确认卡片）必须调模型；
  面试官 clone 下来没有 Key，发一句话只会看到 500 —— 可演示性直接归零。
- **决定**：新增 `agent/mock_llm.py`（按 Prompt 标题分派、返回结构合法的 JSON），
  `LLM_MOCK=1` 时 `llm.chat_text()` 直接走它；`scripts/start-demo.ps1` 检测不到
  `server/.env` 时自动开启并提示原因。
- **理由**：可演示性优先于模拟精度。规则桩只保证"链路真实"（状态机、HITL、写库、建任务、
  幂等护栏），**不冒充模型能力**；真实抽取效果仍以 `eval/` 的 17 条样本基线为准。
- **落点**：`server/agent/mock_llm.py`、`settings.LLM_MOCK`、`agent/llm.py::chat_text`、
  `scripts/start-demo.ps1`、`tests/test_mock_and_amount.py`。

## 17. 写库原子性：一次拜访 = 一个事务

- **背景**：原实现里 `create_customer` 与 `log_followup` 各开一个连接，第二步失败会留下
  "有客户、没跟进"的孤儿数据；金额解析失败（"50万"）静默变成 `null`，卡片上看不出来。
- **决定**：① `db.transaction()` + 所有 db 函数支持可选 `conn`，参与外层事务；
  ② `services.record_visit()` 把建档 / 联系人 / 跟进 / 阶段金额 / 任务包进同一事务；
  ③ `_to_amount` 统一换算 万/千/亿，解析失败由 `amount_warning` 在确认卡片上显式提示。
- **理由**：写操作要么全成、要么全不成；错误必须可见，不能靠"数据看起来对"。
- **落点**：`crm/db.py`、`crm/services.py::record_visit`、
  `agent/nodes.py::mcp_write_node/_to_amount/_amount_warning`、
  `web/components/ConfirmCard.tsx`、`tests/test_services.py::test_record_visit_*`。
## 18. 多租户与最小鉴权：owner 从 token 来，不由模型发挥

- **背景**：原来 `owner` 写死 `demo`，查询只按传入参数过滤——To B 场景第一问就是
  "客户 A 能不能看到客户 B 的数据"。这不是"以后再说"的问题，而是数据边界。
- **决定**：① 每个 `/api/*` 带 `X-Demo-Token`，`settings.DEMO_USERS` 映射成 owner，
  无效 token → 401；② owner 随消息写进图状态（`AgentState.owner`），查询/写库/提醒/去重
  全部按它过滤，模型不参与；③ 会话归属校验：拿别人的 `thread_id` 确认 → 403；
  ④ `/api/customers/{id}` 跨租户 → 403、不存在 → 404；⑤ 去重按 owner 查。
- **理由**：权限是"过滤条件 + 归属校验"，不是 UI 上的一个账号名。演示级认证也要把
  这条链跑通，面试时才能讲清楚"换 JWT 时改哪里"。
- **落点**：`server/settings.py::DEMO_USERS`、`main.py::current_owner/_ensure_thread_owner`、
  `agent/state.py::owner`、`agent/nodes.py::_owner`、`crm/services.py::find_customer/get_customer_timeline`、
  `web/lib/api.ts`（请求头）、`tests/test_auth_and_tenant.py`（4 条）。
## 19. 可观测性：request_id 贯穿 + JSON 日志 + 健康检查

- **背景**：FDE 到客户现场第一问是"出问题你怎么定位"。原来只有 uvicorn 默认文本日志，
  一次对话跨 6-8 个节点，没有关联键，没法把请求、会话、节点串起来。
- **决定**：① `request_id` 中间件：请求头带 `X-Request-ID` 就沿用，否则生成，
  响应头回传，并注入 ContextVar 供所有日志使用；② JSON 日志（`ts/level/logger/msg` +
  `request_id/thread_id/owner/node/status/duration_ms`），`LOG_FORMAT=text` 可切回人读格式；
  ③ `/health` 检 DB 连通性 + 返回 `mode`（mock/real）与版本，DB 挂返回 503；
  ④ CORS 从 `*` 收紧为白名单（`CORS_ORIGINS`）。
- **理由**：日志是给人查的；不能"按时间猜哪几行属于同一个请求"。
  健康检查要能区分"进程活着"和"数据库可用"——这是存活探针与就绪探针的区别。
- **落点**：`server/observability.py`、`main.py`（中间件 / `/health` / CORS）、
  `tests/test_observability.py`、`docs/deploy.md`。