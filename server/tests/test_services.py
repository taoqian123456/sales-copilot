"""业务层单元测试（docs/01 D13 前移：M1 收尾阶段就补上测试习惯）。
日期一律相对"今天"计算，不依赖系统时钟的具体值。
"""
from datetime import date, timedelta

import pytest

from crm import services

TODAY = date.today()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()
LATER = (TODAY + timedelta(days=5)).isoformat()


def test_create_customer_with_contact_and_find():
    cid = services.create_customer(
        "某某科技有限公司", owner="demo", industry="软件服务",
        contact_name="王经理", contact_role="采购", contact_phone="13800000000",
    )
    assert cid > 0

    exact = services.find_customer("某某科技有限公司")
    assert exact and exact[0]["id"] == cid and exact[0]["score"] == 100
    fuzzy = services.find_customer("某某科技")   # 包含匹配
    assert fuzzy and any(r["id"] == cid for r in fuzzy)


def test_log_followup_auto_creates_task():
    cid = services.create_customer("蓝海数据")
    res = services.log_followup(
        cid, "demo", "见了张工，有明确预算",
        deal_stage="方案报价", amount=300000,
        next_action="周五前发报价", next_date=YESTERDAY,
    )
    assert res["task_created"] is True
    tasks = services.list_today_tasks("demo")
    assert any(t["title"] == "周五前发报价" for t in tasks)


def test_invalid_stage_raises():
    cid = services.create_customer("云杉科技")
    with pytest.raises(ValueError):
        services.log_followup(cid, "demo", "内容", deal_stage="胡说八道阶段")


def test_query_filters_and_stagnant_days():
    cid = services.create_customer("光速科技")
    services.log_followup(
        cid, "demo", "第一次沟通",
        deal_stage="方案报价", amount=500000,
        created_at=f"{(TODAY - timedelta(days=15)).isoformat()} 10:00:00",
    )
    rows = services.query_customers(stage="方案报价", min_amount=400000)
    assert len(rows) == 1
    assert rows[0]["stagnant_days"] >= 7     # 15 天前的跟进 => 停滞


def test_scan_and_recommend():
    cid = services.create_customer("恒通物流")
    services.log_followup(
        cid, "demo", "报了价在等内部审批",
        deal_stage="方案报价", amount=800000,
        created_at=f"{(TODAY - timedelta(days=12)).isoformat()} 09:00:00",
    )
    assert any(r["id"] == cid for r in services.scan_stagnant(days=7))
    assert any(r["id"] == cid for r in services.recommend_customers())  # 高意向+停滞


def test_timeline_orders_and_updates_stage():
    cid = services.create_customer("明灯能源")
    services.log_followup(cid, "demo", "第一次接触", deal_stage="初步接触")
    services.log_followup(cid, "demo", "确认了需求", deal_stage="需求确认", amount=400000)
    tl = services.get_customer_timeline(cid)
    assert tl is not None
    assert len(tl["followups"]) == 2
    assert tl["deal"]["stage"] == "需求确认"      # 阶段被第二轮覆盖
    assert tl["deal"]["amount"] == 400000


def test_today_tasks_excludes_future_due():
    cid = services.create_customer("白鹭酒店")
    services.log_followup(cid, "demo", "约了下周拜访", next_action="下周拜访", next_date=LATER)
    assert not any(t["title"] == "下周拜访" for t in services.list_today_tasks("demo"))


def test_scan_stagnant_excludes_closed_stages():
    """赢单/输单是终态：不能再出现在停滞提醒里（提醒链路与推荐链路口径一致）。"""
    old = f"{(TODAY - timedelta(days=20)).isoformat()} 10:00:00"

    won = services.create_customer("金石矿业")
    services.log_followup(won, "demo", "合同已签，开始交付", deal_stage="赢单", created_at=old)

    lost = services.create_customer("远望安防")
    services.log_followup(lost, "demo", "客户选了别家", deal_stage="输单", created_at=old)

    open_ = services.create_customer("磐石制造")
    services.log_followup(open_, "demo", "还在谈价格", deal_stage="方案报价", created_at=old)

    ids = {r["id"] for r in services.scan_stagnant(days=7)}
    assert won not in ids and lost not in ids
    assert open_ in ids                                   # 在跟进的客户照常提醒

    reminder_ids = {r["customer_id"] for r in services.build_reminders("demo") if r["kind"] == "stagnant"}
    assert won not in reminder_ids and lost not in reminder_ids


def test_record_visit_is_atomic(monkeypatch):
    """写库是原子的：中途失败整体回滚，不留「有客户、没跟进」的孤儿数据。"""
    from crm import db

    def boom(*args, **kwargs):
        raise RuntimeError("模拟第 3 步写跟进失败")

    monkeypatch.setattr(db, "insert_followup", boom)

    with pytest.raises(RuntimeError):
        services.record_visit(
            {"customer_name": "原子测试客户", "deal_stage": "方案报价", "amount": 1000,
             "next_action": "跟进", "next_date": None},
            owner="demo", content="今天见了原子测试客户", is_new=True,
        )

    assert services.find_customer("原子测试客户") == []      # 客户没留下
    assert db._fetch_one("SELECT COUNT(*) AS n FROM contacts")["n"] == 0   # 联系人也没留下


def test_record_visit_writes_all_rows():
    res = services.record_visit(
        {"customer_name": "原子成功客户", "deal_stage": "需求确认", "amount": 200000,
         "next_action": "发方案", "next_date": None},
        owner="demo", content="今天见了原子成功客户，聊了需求", is_new=True,
    )
    assert res["customer_id"] > 0 and res["task_created"] is True
    assert services.find_customer("原子成功客户")[0]["id"] == res["customer_id"]


def test_build_reminders_merges_stagnant_and_due():
    cid = services.create_customer("绿洲环保")
    services.log_followup(
        cid, "demo", "报了方案",
        deal_stage="方案报价",
        created_at=f"{(TODAY - timedelta(days=10)).isoformat()} 10:00:00",
        next_action="跟进反馈", next_date=YESTERDAY,
    )
    reminders = services.build_reminders("demo")
    kinds = {r["kind"] for r in reminders if r.get("customer_id") == cid}
    assert "stagnant" in kinds and "task_due" in kinds