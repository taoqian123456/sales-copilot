"""幂等回归：同一线程重复确认，不得重复入库（written 护栏的守护测试）。

由来：破坏实验里注释掉 nodes.mcp_write_node 的 written 护栏后，
39 条测试全绿——说明这个护栏没有测试保护。本条补上。
"""
from fastapi.testclient import TestClient

from agent import llm as llm_module
from crm import services
import main as main_module


def _stub_chat_json(system, user, temperature=0.2):
    if "意图分类器" in system:
        return {"intent": "log_record"}
    if "结构化抽取器" in system:
        return {
            "customer_name": "幂等科技", "contact_name": "李经理", "contact_role": "采购",
            "intent": "对方案感兴趣", "deal_stage": "方案报价",
            "amount": 300000, "next_action": "下周一前发方案",
        }
    return {}


def _stub_chat_text(system, user, temperature=0.5):
    return "好的。"


def test_duplicate_confirm_does_not_write_twice(monkeypatch):
    monkeypatch.setattr(llm_module, "chat_json", _stub_chat_json)
    monkeypatch.setattr(llm_module, "chat_text", _stub_chat_text)

    with TestClient(main_module.app) as client:
        client.headers["X-Demo-Token"] = "demo-token"
        r = client.post("/api/chat?thread_id=idem1",
                        json={"message": "今天见了幂等科技的李经理，预算30万，下周一前发方案"})
        assert r.json()["status"] == "awaiting_confirm"

        r1 = client.post("/api/confirm?thread_id=idem1", json={"confirmed": True})
        assert r1.status_code == 200
        assert "已记录" in r1.json()["reply"]

        # 第二次确认：接口怎么回不重要，库不能多一条（别把接口形状写死）
        client.post("/api/confirm?thread_id=idem1", json={"confirmed": True})

    rows = services.find_customer("幂等科技", owner="demo")
    assert len(rows) == 1, f"重复确认导致重复入库：{rows}"


def test_written_guard_blocks_second_write(monkeypatch):
    """written 护栏的直接回归测试（单测到节点，不走 HTTP）。

    为什么不能只靠上面那条 HTTP 用例：
    线程走到 done 之后再 confirm，LangGraph 直接返回终态，**不会重新进入写节点**，
    所以"确认两次"在 HTTP 层根本碰不到护栏——破坏实验会证明它照样绿。
    护栏真正防的是"任何原因导致的写节点二次执行"（重试、并发、重新 invoke），
    因此必须直接调用节点，并断言 record_visit 没有被调用。
    """
    from langchain_core.messages import HumanMessage

    from agent import nodes

    calls = []

    def fake_record_visit(*args, **kwargs):
        calls.append(1)
        return {"customer_id": 1, "task_created": False}

    monkeypatch.setattr(nodes.services, "record_visit", fake_record_visit)

    state = {
        "written": True,                      # 已经写过一次
        "draft": {"customer_name": "重复科技"},
        "messages": [HumanMessage(content="今天见了重复科技")],
        "is_new": True,
        "owner": "demo",
    }
    out = nodes.mcp_write_node(state)

    assert "已经入库" in out["messages"][0].content
    assert calls == [], "written=True 时不应再调用 record_visit（护栏失效）"