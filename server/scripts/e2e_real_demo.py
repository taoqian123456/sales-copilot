"""真实模型端到端演示脚本（需要 server/.env 里配好 LLM Key）。

在演示库的【副本】上跑完整动线，绝不碰正式演示库 data/crm.db：
  动线1 智能录入 HITL：发拜访记录 -> 模型抽取 -> 确认卡片 -> 确认入库 -> 自动建任务
  动线2 自然语言查询：高意向停滞客户 -> 参数化查询 -> 推荐话术
  动线3 主动提醒：build_reminders 数据源（REST 面板同源）

用法：.venv/Scripts/python.exe scripts/e2e_real_demo.py
"""
import os
import shutil
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))   # 直接 python scripts/xxx.py 启动时也能 import agent/crm

_DEMO_DB = SERVER / "data" / "crm.db"
_E2E_DB = SERVER / "data" / "crm_e2e_copy.db"

# 必须在 import crm.db 之前：把 DATABASE_PATH 指到副本
shutil.copy2(_DEMO_DB, _E2E_DB)
os.environ["DATABASE_PATH"] = str(_E2E_DB)

from langchain_core.messages import HumanMessage  # noqa: E402

from agent.graph import graph, resume  # noqa: E402
from crm import db, services  # noqa: E402

db.init_db()  # 幂等


def run_message(thread_id: str, text: str) -> tuple[dict | None, str | None]:
    result = graph.invoke(
        {"messages": [HumanMessage(content=text)]},
        config={"configurable": {"thread_id": thread_id}},
    )
    if "__interrupt__" in result:
        return result["__interrupt__"][0].value, None
    msgs = result.get("messages") or []
    return None, (msgs[-1].content if msgs else "")


def demo_intake() -> None:
    print("动线 1｜智能录入 HITL（真实 qwen-plus 抽取 -> 人工确认 -> 入库）")
    thread = "e2e-intake"
    payload, _ = run_message(
        thread,
        "今天见了聚力软件的刘总，他们对我们的数据分析平台有兴趣，预算60万左右，说下周一前要初步方案",
    )
    assert payload, "应到达确认卡片（interrupt）"
    print("  · 模型抽取 draft：")
    for key, val in payload["draft"].items():
        print(f"      {key}: {val}")
    print(f"  · is_new={payload['is_new']}  missing_fields={payload['missing_fields']}  duplicate_hint={payload['duplicate_hint']}")

    result = resume(thread, {"confirmed": True})  # 销售点"确认入库"
    reply = result.get("messages", [])[-1].content
    print(f"  · 确认回执：{reply}")
    hits = services.find_customer("聚力软件")
    assert hits, "确认后客户应入库"
    tl = services.get_customer_timeline(hits[0]["id"])
    print(f"  · DB 校验：聚力软件 id={hits[0]['id']} 阶段={tl['deal']['stage']} "
          f"跟进数={len(tl['followups'])} 任务={len(services.list_today_tasks())} 条")


def demo_query() -> None:
    print("\n动线 2｜自然语言查询 + 推荐（真实 qwen-plus）")
    _, reply = run_message("e2e-query", "最近两周高意向但没跟进的客户")
    print(f"  · 回复：\n{reply}")


def demo_reminders() -> None:
    print("\n动线 3｜主动提醒（build_reminders 数据源，REST 面板同源）")
    reminders = services.build_reminders()
    from collections import Counter
    kinds = Counter(r["kind"] for r in reminders)
    print(f"  · 提醒总数 {len(reminders)}：stagnant={kinds['stagnant']}  task_due={kinds['task_due']}")
    for r in reminders[:3]:
        print(f"      [{r['kind']}] {r['customer_name']}：{r['reason']}")


if __name__ == "__main__":
    demo_intake()
    demo_query()
    demo_reminders()
    print("\n✔ 三条动线全部走通（基于演示库副本，data/crm.db 未受影响）")