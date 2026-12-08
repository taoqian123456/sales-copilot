# 部署与运维手册

> 目标：拿到这台机器的人，**30 分钟内**从零起服务、能验证、能备份、出问题知道去哪看。
> 所有命令都在仓库根目录执行（Windows PowerShell）。

## 0. 前置条件

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | 3.11+ | 后端；脚本会自建 `server/.venv` |
| Node.js | 22+ | 前端构建（Next 16） |
| Docker | 可选 | 只想跑镜像时用；不装也能本地起 |
| LLM Key | 可选 | 没有也能跑（`LLM_MOCK=1`，见下） |

## 1. 配置

```powershell
cd server
Copy-Item .env.example .env
# 编辑 .env：至少填 LLM_API_KEY（GLM / DeepSeek / 百炼任选一组）
```

**环境变量速查**

| 变量 | 默认 | 作用 |
|---|---|---|
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | 空 / GLM 地址 / glm-4-flash | 主供应商 |
| `LLM_MOCK` | `0` | `1` = 离线桩模型，不联网（演示/测试用） |
| `DEMO_USERS` | `{"demo-token":"demo"}` | `X-Demo-Token` → owner 映射 |
| `CORS_ORIGINS` | `http://127.0.0.1:3000,http://localhost:3000` | 允许的前端来源 |
| `LOG_FORMAT` / `LOG_LEVEL` | `json` / `INFO` | 结构化日志开关与级别 |
| `DATABASE_PATH` | `server/data/crm.db` | SQLite 路径（**备份对象**） |
| `APP_VERSION` | `0.1.0` | 出现在 `/health` 里，便于确认部署版本 |

## 2. 启动

**A. 一键（推荐演示/验收）**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
# 首次：建 venv、装依赖、造演示数据、构建前端（约 3-5 分钟）
# 之后：秒起；每次用全新副本库 data/crm_demo_run.db，演示库零污染
```

**B. 手动**

```powershell
# 后端（8000）
cd server
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
# 前端（3000）——另开一个窗口
cd web
npm run build; npm run start -- -p 3000
```

> `--no-access-log`：我们有自己的结构化访问日志（`msg=http_request`），
> 关掉 uvicorn 的默认文本日志避免重复。

**C. Docker（仅本机）**

```powershell
docker compose -f deploy/docker-compose.yml up --build
# 端口默认只绑 127.0.0.1；公网化前先读 SECURITY.md
```

## 3. 健康检查

```powershell
curl.exe http://127.0.0.1:8000/health
# {"status":"ok","db":"ok","mode":"mock|real","version":"0.1.0"}
```

| 返回 | 含义 | 处理 |
|---|---|---|
| `200 ok / db ok` | 正常 | — |
| `503 degraded / db error` | 数据库不可达 | 看日志 `health_db_check_failed`，检查 `DATABASE_PATH` 与磁盘 |
| `mode` | 当前用的是真实模型还是离线桩 | 演示前确认不是 mock |

健康检查响应头会带 `X-Request-ID`；请求时也可以自带，便于和网关/前端日志对齐。

## 4. 备份与恢复

SQLite 单文件，备份就是**一致性快照**（不要在写入高峰直接 copy 文件）：

```powershell
$db = "server\data\crm.db"
$bak = "server\data\backup-$(Get-Date -Format yyyyMMdd-HHmm).db"
# 用 SQLite 自带备份命令（服务运行中也安全）
python -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" $db $bak
```

恢复：

```powershell
# 1) 停后端  2) 备份当前坏库  3) 覆盖  4) 起服务
Copy-Item $bak "server\data\crm.db" -Force
```

Docker 部署时数据卷是 `server/data`，备份同一个目录即可。

## 5. 升级与回滚

```powershell
git pull
cd server; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\web; npm install; npm run build
# 重启两个进程；确认 /health 的 version 变了
```

回滚：`git checkout <上一个 tag/commit>` + 重新 `npm run build` + 重启。
**升级前先做第 4 步的备份**——目前没有迁移工具，表结构变更需人工处理。

## 6. 日志

- 默认输出到 stdout（Docker 下 `docker logs salescopilot-server`，本地下直接看窗口）。
- JSON 一行一条，关键字段：`request_id / thread_id / owner / node / status / duration_ms / msg`。
- 常用排查方法：

```powershell
# 看某次请求的全过程（把同一个 X-Request-ID 传进来更准）
Get-Content server\logs.txt | Select-String "trace-abc"
# 看某个会话走了哪些节点
Get-Content server\logs.txt | Select-String "log-1"
```

- 想让日志更好读：`$env:LOG_FORMAT="text"`。

## 7. 故障排查

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `401` | 没带 `X-Demo-Token` 或映射里没有 | 用默认 `demo-token`，或检查 `DEMO_USERS` |
| `403` | 拿别人的 `thread_id` / 客户 id | 正常拦截，换自己的 token |
| `500` 且日志里有 `没有可用的 LLM_API_KEY` | 没配 Key 且没开 mock | 配 `.env`，或 `LLM_MOCK=1` |
| 前端一直「出错了，请检查后端」 | 后端没起 / CORS 拦了 | 看 Network 面板；确认 `CORS_ORIGINS` 含当前地址 |
| `database is locked` | 多个进程同时写 | 只跑一个后端进程；或换 WAL（见 `db.py` 注释） |
| 页面空白 | 前端没构建 | `cd web && npm run build` |

## 8. 清理

```powershell
scripts\stop-demo.ps1          # 关掉演示进程
Remove-Item server\data\crm_demo_run.db   # 演示副本（可随时重建）
```