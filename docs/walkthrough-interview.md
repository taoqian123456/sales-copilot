# 讲解稿：LangGraph / MCP / CopilotKit 怎么对你的面试官讲

> 用途：项目是"边做边讲"练出来的，这份稿把三块技术栈压缩成
> "一句话 -> 我们怎么用它 -> 你踩了什么坑 -> 一句话证明"。面试答 30-60 秒/块。

## 1) LangGraph —— 状态机 + 人类的在场

- **一句话**：LangGraph 把你的 Agent 流程画成图（节点=动作，边=条件），状态全程可查可断点。
- **我们怎么用**：12 节点状态机，5 条意图路线。核心是 **HITL（Human-in-the-Loop）**：
  `confirm` 节点 `interrupt()` 挂起整张图，等人工确认/驳回；`resume(thread_id, payload)`
  原地接着走。MemorySaver 按 thread_id 存检查点 —— 所以每次对话、每张卡片都挂在同一 thread 上。
- **坑**：① 对已结束线程再 resume，LangGraph 会从入口重跑导致**重复入库**
  -> 加了 `written` 护栏（状态里一个布尔，mcp_write 只走一次）；② 新老版本 Command/interrupt
  导入路径不同 -> try/fallback 双路径 import。
- **一句话证明**：评测中"高意向"跨多个阶段（需求确认/方案报价/谈判）的并集查询，
  就是给状态机加一条参数化工具调用链实现的；HITL 往返有专门测试（test_http_hitl）。

## 2) MCP —— 工具协议，别写成内部函数

- **一句话**：MCP 是"AI 工具的标准插座"：模型侧/服务侧只要都讲这个协议，插上就能用。
- **我们怎么用**：MCP Server（FastMCP）暴露 6 个 CRM 工具（建档/跟进/查询/推荐…）。
  关键设计：**MCP 只是协议薄壳，业务逻辑全在 services.py** —— Agent 节点与 MCP 工具
  调用同一层，拒绝两套逻辑漂移。Agent 生成**参数**，工具按参数查库（参数化，不拼 SQL）。
- **坑**：mcp 2.x 把 FastMCP 改名 MCPServer，客户端 API 全变 -> requirements 锁 `mcp<2`；
  直接 `python mcp_server/server.py` 导不到 crm -> 入口 sys.path 兜底。
- **一句话证明**：`scripts/smoke_mcp.py` 走真实 MCP 子进程协议调全部 6 工具，
  这是"协议真的连通了"而不是"函数调用通了"的证据。

## 3) CopilotKit —— 版本黑洞与自托管 runtime

- **一句话**：CopilotKit 负责"前端对话框 ⟷ 你的 Agent"的运行时，含消息流与工具/确认卡片渲染。
- **我们撞的坑（最有故事）**：npm 1.89 与 pip copilotkit 0.1.97 **协议不匹配**——
  1.89 前端走 **GraphQL runtime 协议**（urql、`@stream/@defer`），0.1.97 只给 REST
  `/copilotkit/agent/*`。按规格乖乖装包，理应是"接上就亮"，实际两端口径完全对不上。
- **怎么破**：不装 pip 包，**自托管实现 GraphQL 契约**（`server/copilotkit_runtime.py`，
  零新依赖）：`POST /graphql` 三操作 availableAgents / loadAgentState / generateCopilotResponse；
  HITL 通道对齐官方 —— interrupt 进 `metaEvents.LangGraphInterruptEvent` + Pending 确认卡片；
  前端 `useCopilotAction -> renderAndWaitForResponse` 渲染 ConfirmCard，确认 = respond。
  协议细节全部从 node_modules 源码取证（字符串数组 content、JSON 分片 arguments、
  `X-CopilotKit-Runtime-Version` 版本头比对…），写进代码注释当文档。
- **坑**：CopilotKitSDK 0.1.31 起废弃换 CopilotKitRemoteEndpoint；Next 16 cacheComponents
  禁 `dynamic` 段配置 -> 官方解法 Suspense 流式边界包客户端子树（库内部 randomUUID 预渲染炸）。
- **一句话证明**：`scripts/e2e_copilotkit_protocol.py` 用真实模型走完
  「对话 -> 确认卡片 -> 确认 -> 入库建任务」，协议级测试 4 条 + 全套 24 项绿。

## 4) CopilotKit 续集 —— AG-UI 版本黑洞（第 7-8 轮实测，最硬的面试故事）

- **一句话**：npm 1.89 的"自托管"客户端其实走的是 **AG-UI 实时 broker 协议**
  （connect/run 换凭证 + SSE 主题订阅 + 重连游标），不是文档眼里的"接个 URL 就能用"。
- **实测证据链**（Playwright 无头 + uvicorn 访问日志 + 读客户端 chunk 反编译）：
  1. `GET {url}/info` 成功 → 客户端判定 transport="rest" → 发 `POST {url}/agent/{name}/connect` + `/run`
  2. `normalizeJoinCredentials` 硬性要求 `joinToken + realtime.clientUrl + realtime.topic`，
     再订阅主题收消息部件流；`204`（connect）与 `409`（run 线程冲突）都有语义
  3. pip copilotkit 0.1.97 的 fastapi.py 是**旧 REST v1**（`/agent/{name}` 单端点）；
     逐行对比证明新旧两代协议对不上，"版本黑洞"拿到第二份物证
- **方法（可复用）**：先看日志它**到底请求什么**，再读源码确认响应契约（对象字段名、
  状态码语义），最后按契约实现/降级——不要照着 1.0 协议文档猜 1.89 的行为。
- **架构决策**：Track A（自绘 UI + SSE 直连后端）作为演示主线（浏览器级 E2E 全 PASS）；
  /copilot 后端协议层自托管实现（GQL 三操作 + info + default 别名）已验证；
  浏览器点亮需实现 AG-UI broker（约 1-2 天），按交付优先级存档（决策 15）。
- **一句话证明**：`scripts/e2e_copilotkit_protocol.py` 真实模型跑通协议双程；
  `docs/screenshots/trackA-card.png` 是浏览器级确认卡片的硬证据。

## 通用加分句（30 秒收尾）

「评估是迭代闭环而不是验收仪式：testset 攒翻车样本，Prompt/代码二选一修，
金标准与 Prompt 同标准校准、绝不迁就模型；抽取 44/45、查询 7/7（小样本基线）。」

## 反问题库（你问面试官/同事）

1. interrupt 挂起时你希望拿到什么信息来渲染 HITL UI？（答 metaEvents + 状态快照）
2. MCP 工具与内部函数你如何避免双写？（答 单一服务层 + 协议薄壳）
3. 前端框架协议跳版本时你的止损线是什么？（答 版本锁定 + 协议取证 + 自实现降级路径）