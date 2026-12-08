# Security Policy

> 这是一个**演示项目**：默认只绑定 `127.0.0.1`，没有面向公网的部署承诺。
> 下面写清楚哪些是"已经做了的边界"，哪些是"上线前必须补的"。

## 1. 密钥

- LLM Key 只放在 `server/.env`（已在 `.gitignore` 和 `.dockerignore` 中排除），
  仓库历史里从未出现过（可用 `git log --all --name-only | findstr /i ".env"` 自检）。
- `server/.env.example` 里只有占位符 `sk-你的Key`，不含真实凭据。
- **轮换建议**：一旦 Key 出现在聊天记录、录屏、截图、zip 包里，立即到厂商控制台吊销重建。
- 多供应商兜底（`LLM_FALLBACK_PROVIDERS`）同样只从环境变量读，不写进代码。

## 2. 认证与多租户

- 每个 `/api/*` 请求必须带 `X-Demo-Token`，后端映射成 `owner`（`settings.DEMO_USERS`）；
  无效/缺失 → **401**。
- 会话归属校验：拿别人的 `thread_id` 继续聊或确认 → **403**；
  客户详情跨租户 → **403**，不存在 → **404**。
- 去重、查询、提醒、任务全部按 `owner` 过滤（模型不参与决定 owner）。

**未做（上线前必须补）**：

- 没有密码/会话/令牌过期，token 是静态映射 —— 应换成 JWT/OAuth + RBAC；
- `/graphql`（CopilotKit runtime）**未纳入鉴权**，当前仅本地演示用；
- 没有审计日志（谁在什么时候改了哪条客户记录）。

## 3. 数据边界

- 数据存放在 `server/data/*.db`（SQLite 单文件）。演示脚本全部跑在临时库或副本库上，
  `conftest.py` 强制每个测试用独立临时库，**不会碰演示库**。
- 演示数据由 `scripts/seed_data.py` 生成，全部是虚构公司名/联系人，不含真实客户信息。
- 日志**不记录用户消息正文**：只记录 `thread_id / owner / node / status / 耗时`；
  模型异常时记录的是异常类型与堆栈，不是提示词全文。

**未做**：字段级加密、数据导出审计、备份文件加密。

## 4. 网络暴露

- `deploy/docker-compose.yml` 默认只绑 `127.0.0.1:8000/3000`；
- CORS 默认只放行 `http://127.0.0.1:3000`、`http://localhost:3000`（可用 `CORS_ORIGINS` 覆盖），
  不再使用 `allow_origins=["*"]`；
- 公网化 = 风险操作：需要先确认域名、HTTPS、鉴权方案与数据合规，再改绑定地址。

## 5. 报告问题

个人项目，直接开 issue 或在仓库 Discussions 留言即可，不需要私密渠道。