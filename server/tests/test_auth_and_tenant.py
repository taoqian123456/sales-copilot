"""多租户 + 最小鉴权：token -> owner，越权返回 403，数据按 owner 隔离。

对应 P1（FDE 面试第一问）：客户 A 能不能看到客户 B 的数据？
"""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from agent import llm as llm_module
from crm import services
import main as main_module

USERS = {"tok-alice": "alice", "tok-bob": "bob"}
H_ALICE = {"X-Demo-Token": "tok-alice"}
H_BOB = {"X-Demo-Token": "tok-bob"}


def test_missing_or_invalid_token_is_401():
    with TestClient(main_module.app) as client:
        assert client.get("/api/today-tasks").status_code == 401
        assert client.get("/api/today-tasks", headers={"X-Demo-Token": "nope"}).status_code == 401
        assert client.get("/api/today-tasks", headers={"X-Demo-Token": "demo-token"}).status_code == 200


def test_cross_tenant_customer_is_403(monkeypatch):
    monkeypatch.setattr(main_module, "DEMO_USERS", USERS)
    cid = services.create_customer("爱丽丝的客户", owner="alice")

    with TestClient(main_module.app) as client:
        assert client.get(f"/api/customers/{cid}", headers=H_ALICE).status_code == 200
        r = client.get(f"/api/customers/{cid}", headers=H_BOB)
        assert r.status_code == 403, r.text
        # 不存在 -> 404，不与 403 混淆
        assert client.get("/api/customers/99999", headers=H_ALICE).status_code == 404


def test_tenant_data_is_isolated(monkeypatch):
    monkeypatch.setattr(main_module, "DEMO_USERS", USERS)
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    alice_id = services.create_customer("爱丽丝客户", owner="alice")
    services.log_followup(alice_id, "alice", "昨天的跟进", next_action="回访", next_date=yesterday)
    bob_id = services.create_customer("鲍勃客户", owner="bob")

    with TestClient(main_module.app) as client:
        alice_tasks = client.get("/api/today-tasks", headers=H_ALICE).json()
        bob_tasks = client.get("/api/today-tasks", headers=H_BOB).json()
        assert any(t["customer_id"] == alice_id for t in alice_tasks)
        assert all(t["customer_id"] != alice_id for t in bob_tasks)

        # 查重也按 owner 隔离：同一个名字在别人名下不算重复
        assert services.find_customer("爱丽丝客户", owner="bob") == []
        assert services.find_customer("爱丽丝客户", owner="alice")
        assert bob_id != alice_id


def test_thread_hijack_is_403(monkeypatch):
    """拿到别人的 thread_id 也不能替他确认入库。"""
    monkeypatch.setattr(main_module, "DEMO_USERS", USERS)
    monkeypatch.setattr(llm_module, "LLM_MOCK", True)

    with TestClient(main_module.app) as client:
        r = client.post("/api/chat?thread_id=hijack-1",
                        json={"message": "今天见了云杉科技的王总，对数据分析平台有兴趣，预算50万"},
                        headers=H_ALICE)
        assert r.status_code == 200 and r.json()["status"] == "awaiting_confirm"

        bad = client.post("/api/confirm?thread_id=hijack-1", json={"confirmed": True}, headers=H_BOB)
        assert bad.status_code == 403, bad.text

        ok = client.post("/api/confirm?thread_id=hijack-1", json={"confirmed": True}, headers=H_ALICE)
        assert ok.status_code == 200 and "已记录" in ok.json()["reply"]

    assert services.find_customer("云杉科技", owner="alice")
    assert services.find_customer("云杉科技", owner="bob") == []