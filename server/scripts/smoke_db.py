"""M1 冒烟脚本（不需要 LLM Key）：数据层 + 业务层端到端。
验收（对照 D2）：跑完数据库里真的有多行，去重/停滞/任务都能查出来。

跑在**临时库**上，不碰演示库 server/data/crm.db（与 conftest.py 同一条铁律）。

运行：cd server && .venv\\Scripts\\python.exe scripts\\smoke_db.py
"""
import os
import sys
import tempfile
from pathlib import Path

# 必须在 import settings 之前设置：settings.py 在导入时读 DATABASE_PATH。
_SMOKE_DB = Path(tempfile.gettempdir()) / "sales_copilot_smoke.db"
if _SMOKE_DB.exists():
    _SMOKE_DB.unlink()
os.environ["DATABASE_PATH"] = str(_SMOKE_DB)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # server/

from crm import db, services  # noqa: E402

db.init_db()

# 1) 新建客户（带联系人）
cid = services.create_customer(
    "某某科技有限公司", owner="demo", industry="软件服务", scale="中",
    contact_name="王经理", contact_role="采购", contact_phone="13800000000",
)
print(f"[1] 新建客户 id={cid}")

# 2) 写跟进（核心写入：跟进 + deal 阶段/金额 + 自动建任务）
res = services.log_followup(
    cid, "demo",
    content="今天见了某科技采购王经理，对方案有兴趣，预算50万左右，下周三前给报价",
    intent="有明确预算，兴趣度高",
    deal_stage="方案报价", amount=500000,
    next_action="周三前发送报价单", next_date="2026-11-04",
)
print(f"[2] 写跟进 -> {res}")

# 3) 去重：录入时先查，命中 = 既有客户（不新建，走追加跟进）
dup = services.find_customer("某某科技")
assert dup, "find_customer 应命中"
print(f"[3] 去重检查 -> {dup}")

# 4) 查询：高意向/停滞
q = services.query_customers(stage="方案报价", stagnant_days=0)
print(f"[4] 查 方案报价 -> {len(q)} 条，首条停滞 {q[0]['stagnant_days']} 天")

# 5) 时间线（离职交接场景）
tl = services.get_customer_timeline(cid)
print(f"[5] 时间线 -> 跟进 {len(tl['followups'])} 条，deal 阶段 {tl['deal']['stage']}")

# 6) 今日面板
tasks = services.list_today_tasks("demo")
print(f"[6] 今日待办 -> {len(tasks)} 条")

# 7) 停滞扫描
stagnant = services.scan_stagnant(days=7)
print(f"[7] 停滞>=7天客户 -> {len(stagnant)} 条")

print("\nSMOKE_DB_OK")
print(f"本次跑在临时库（演示库未触碰）：{_SMOKE_DB}")
print(f'可复查：sqlite3 "{_SMOKE_DB}" "select id,name,owner from customers;"')