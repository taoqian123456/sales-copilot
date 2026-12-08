# 交付验收单（SalesCopilot · 2026-11-22）

> 用途：交付/演示前逐项打勾。结论行给出证据位置，方便复查。

## A. 三条主链路（规格 sales-copilot-docs v1.1）

| # | 链路 | 状态 | 证据 |
|---|---|---|---|
| 1 | 智能录入含确认卡片 HITL | ✅ 浏览器级 | `/` 实测：发记录→卡片→改预算→确认→入库+建任务（`docs/screenshots/trackA-card.png`、`tests/e2e` Track A 断言 PASS） |
| 2 | 自然语言查询与推荐 | ✅ 真实模型 | 查询 7/7=100%；e2e_real_demo 动线2；推荐话术含阶段与停滞天数 |
| 3 | 停滞/到期主动提醒 | ✅ 真实模型 | `/api/scan-stagnant` + 右侧面板；e2e_real_demo 动线3（49 条：21 stagnant + 28 task_due） |
| + | 驳回纠错（revise 护栏） | ✅ | 卡片驳回带原因→重抽≤2 次（Track A 已实现） |

## B. 评估集（真实 qwen-plus，小样本基线）

- testset 17 条（11 抽取 + 6 查询）；抽取 **44/45=97.8%**、查询 **7/7=100%**（README 评估表 4 轮曲线）
- 唯一 FAIL：华辰 next_action 措辞变体（语义等价的边界案例，如实记录；金标准与 Prompt 同标准）

## C. 自动化测试

- pytest **39/39**（协议/图/HITL/真实模型 HTTP/信息契约）
- `scripts/e2e_real_demo.py` 三动线 ✅；`scripts/e2e_copilotkit_protocol.py` 协议双程 ✅

## D. 前两端

- Track A（自绘 + SSE）：浏览器级 E2E 全 PASS —— **演示主线**
- CopilotKit 版 `/copilot`：npm 1.89 客户端 + 自托管 GraphQL runtime（零依赖）；
  后端协议层已验证；浏览器点亮待 AG-UI broker（决策 15 存档，可选续做）

## E. 交付物清单

- 代码：`server/`（FastAPI+LangGraph+MCP）+ `web/`（Next 16+shadcn+CopilotKit）
- 文档：`docs/phases/` 11 份阶段报告 + 索引；`docs/decisions.md` 15 条 ADR；
  讲解稿 `docs/walkthrough-interview.md`；分镜脚本 + 输入速查
- 部署件：`deploy/`（Dockerfile×2 + compose，默认绑 loopback；公网需确认）
- 演示启动：`scripts/start-demo.ps1`（一键起，副本库隔离）；`scripts/stop-demo.ps1`
- 演示视频：`docs/videos/SalesCopilot-演示-A版-final.mp4`（2:27 成片，5 段无损拼接）
- 视频拼接：`scripts/concat-demo.mjs`（素材在 `D:\deepseek\创作2\video\`）

## F. 未决项（等用户）

- [x] A 版演示视频录制（场1 录入+HITL / 场2 挖坑+驳回纠错（2026-11-22 重录）/ 场3 查询+推荐 / 场3.5 面板滚动 / 结尾）—— 已完成，成片见上
- [ ] A 版最终视频人工复核（场3.5/结尾存在 Edge 地址栏建议条小瑕疵，可接受则无需处理）
- [ ] M5 公网部署（风险节点：先确认）；B 版视频（公网）可选
- [ ] （可选）AG-UI broker 点亮 /copilot 浏览器卡片

## 风险与合规自查

- 演示/测试全程副本库（crm.db 未被污染）；LLM Key 仅存 .env（gitignored）；
- 无公网暴露、无真实外部系统写入、无采集真实客户信息 —— 全部待办均需先确认后执行。