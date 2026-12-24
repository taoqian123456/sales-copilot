# SalesCopilot 测试报告 v1.0

| 项 | 内容 |
|---|---|
| 被测版本 | M5 / 2026-12（commit 见仓库） |
| 测试时间 | 2026-12-24 |
| 环境 | Windows 11 / Python 3.13.9 / pytest 9.2.0 / SQLite（临时库） |
| 执行人 | 魏炫安 |
| 结论 | **可交付**（4 条遗留风险，见第 5 节） |

---

## 1. 执行结果

| 项 | 数值 |
|---|---|
| 自动化用例 | **46 条** |
| 通过 | **44** |
| 跳过 | **2**（真实模型用例，需 `RUN_REAL_LLM=1`） |
| 失败 | 0 |
| 耗时 | 6.7s（不含覆盖率统计） |
| 手工用例 | 8 条（E2E / 重启 / 并发，见 `08-用例与缺陷表.xlsx`） |

**运行命令**

```powershell
cd server
.\.venv\Scripts\python.exe -m pytest -q
```

---

## 2. 覆盖率

`pytest --cov=crm --cov=agent --cov=main --cov-report=term-missing`

| 模块 | 语句 | 覆盖 | 说明 |
|---|---|---|---|
| `crm/services.py` | 81 | **91%** | 业务核心，缺口是 `create_customer` 的兜底分支 |
| `crm/db.py` | 118 | **93%** | 数据层 |
| `main.py` | 130 | **92%** | 路由与中间件；缺口是异常兜底分支 |
| `agent/graph.py` | 48 | **92%** | 路由分支，缺口是 clarify/abort 两条边 |
| `agent/nodes.py` | 154 | **68%** | 缺口集中在澄清合并、多轮追问、推荐话术 |
| `agent/llm.py` | 63 | **75%** | 真实供应商调用被桩替换，属预期缺口 |
| `agent/mock_llm.py` | 96 | 51% | 桩本身，不追求全覆盖 |
| **合计** | **715** | **80%** | |

### 未覆盖分支及处理

| 位置 | 未覆盖原因 | 是否补 |
|---|---|---|
| `nodes.py:139-164` merge（澄清合并） | 需要"追问 → 用户补充 → 合并"的多轮场景，当前用例只测了单轮 | **建议补**（1 条） |
| `nodes.py:171-185` clarify | 缺"信息不足先追问"的用例（`HITL-011` 仍待自动化） | **建议补** |
| `nodes.py:284-303` recommend | 依赖 LLM 生成话术，验证价值低 | 不补 |
| `llm.py:41-72` 真实供应商/降级链 | 被桩替换；降级链本身已由 `test_llm.py` 5 条单独覆盖 | 不补 |
| `mock_llm.py` | 桩代码 | 不补 |

> 结论：**80% 的覆盖率里，业务层（services/db）已到 91-93%，这是真正的质量指标**；nodes 的 68% 缺口集中在异常/多轮分支，属于已知待补项，不是盲区。

---

## 3. 本次新增的测试

| 文件 | 条数 | 覆盖点 |
|---|---|---|
| `tests/test_idempotency.py` | 2 | HTTP 幂等不变量 + `written` 护栏单测 |
| `tests/test_injection.py` | 5 | 绕过 HITL、跨租户查询、owner 篡改、超长消息、XSS 客户名 |

**破坏实验验证（关键）**

| 变异 | 结果 |
|---|---|
| 注释 `written` 护栏 | HTTP 用例仍绿（假绿），**节点单测红** → 证明护栏有测试保护 |
| 注释 `interrupt()`（拆掉 HITL） | **注入用例红**：`assert 'done' == 'awaiting_confirm'` |

> 这两次变异是本次测试工作的核心证据：**绿灯不等于有效**。

---

## 4. 缺陷

本次共记录 8 条（详见 `08-用例与缺陷表.xlsx`「缺陷清单」）：

| 级别 | 数量 | 代表 |
|---|---|---|
| P1 | 3 | 重复确认重复入库（已修复）、服务重启丢 HITL 线程（已知边界）、删除文档后索引未失效（campus-qa） |
| P2 | 4 | FastAPI 参数绑定 422、mcp 2.x 破坏性升级、任务无完成态、提醒按需计算 |
| P3 | 1 | 无登出/token 吊销（campus-qa） |

---

## 5. 遗留风险（交付时需知会）

1. **鉴权是演示级**：`X-Demo-Token` 静态映射 owner，无密码/角色；生产需 JWT + RBAC，并覆盖 `/graphql`。
2. **HITL 状态在内存**：`MemorySaver`，服务重启丢线程。**实测**：重启后再 confirm 返回 **200 + `done` + 一句闲聊回复**，库里 0 条——静默丢单，前端会当成功（见 `docs/bugs.md` BUG-002）。
3. **SQLite 单机**：并发写会锁；压测量级控制在 50 并发以内。
4. **注入防护只到应用层**：HITL 不可绕过已验证，但模型本身是否会被"越狱"未做对抗测试；XSS 转义依赖前端，E2E 待补。

---

## 6. 已知问题（记录在案，未隐瞒）

| 问题 | 根因 | 状态 |
|---|---|---|
| **CI 上 2 条降级测试失败**（`test_fallback_chain_in_order` / `test_all_fail_raises_with_reasons`） | CI 设了 `LLM_MOCK=1`，`llm.chat_text` 一进来就返回桩，**根本没进入供应商降级循环**——测试测到的是桩，不是被测逻辑 | ✅ 已修：两条测试内 `monkeypatch.setattr(llm_module, "LLM_MOCK", False)` |
| Windows 上 `.ps1` 需要 UTF-8 BOM | PowerShell 5.1 按 ANSI 读脚本 | ✅ 已修（见 README 踩坑记录） |
| Linux 冒烟 job 装不上依赖 | `requirements.lock.txt` 是 Windows 全量 freeze（含 pywin32） | ✅ 已修：Linux 只装 `requirements.txt` |

**CI 现状（2026-12-24）**：`pytest (Windows)` ✅ + `clean install smoke (Linux)` ✅，徽章见 README 首屏。

> **这条教训值得单独记**：环境变量能把被测分支"短路"掉，测试照绿——本地不设 `LLM_MOCK` 所以一直没暴露。
> 定位方式：CI 失败 → 自动建 issue 附 pytest 尾部 → 看到返回值是桩文案，反推短路点。
> **验证方式**：本地用 `LLM_MOCK=1` 复跑，必须同样红；修完必须绿。

---

## 7. 结论

- 核心链路（录入 → 确认 → 写库 → 建任务）与安全边界（租户隔离、HITL 不可绕过、幂等）已有自动化保护，且经破坏实验验证有效；
- 业务层覆盖率 91-93%，整体 80%；
- 4 条遗留风险均为**已知且已文档化**的边界，不阻塞演示与实习展示；
- 建议下一步：补 2 条多轮澄清用例（把 nodes 覆盖率推到 75%+），再做 50 并发压测。

---

## 附：复现命令

```powershell
cd server
# 全量
.\.venv\Scripts\python.exe -m pytest -q
# 覆盖率
.\.venv\Scripts\python.exe -m pytest -q --cov=crm --cov=agent --cov=main --cov-report=term-missing
# HTML 报告
.\.venv\Scripts\python.exe -m pytest -q --html=report.html --self-contained-html
# 真实模型（需网络 + Key）
$env:RUN_REAL_LLM="1"; .\.venv\Scripts\python.exe -m pytest -q -m real_llm
```
