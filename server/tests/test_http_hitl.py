"""HTTP 层 HITL 往返测试（TestClient + 桩 LLM）：
证明 /api/chat -> awaiting_confirm -> /api/confirm -> 入库 在真实 HTTP 链路上可用；
同时含面板/提醒端点。桩只替换模型调用，链路全部走真代码。
"""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from agent import llm as llm_module
from crm import services
import main as main_module


def _stub_chat_json(system, user, temperature=0.2):
    if "意图分类器" in system:
        return {"intent": "log_record"}
    if "结构化抽取器" in system:
        return {
            "customer_name": "某某科技", "contact_name": "王经理", "contact_role": "采购",
            "industry": None, "scale": None, "needs": None, "intent": "对方案感兴趣",
            "deal_stage": "方案报价", "amount": 500000, "next_action": "周五前给报价",
            "next_date": None,
        }
    return {}


def _stub_chat_text(system, user, temperature=0.5):
    return "好的。请问客户当前处在哪个阶段？"


def test_chat_confirm_roundtrip(monkeypatch):
    monkeypatch.setattr(llm_module, "chat_json", _stub_chat_json)
    monkeypatch.setattr(llm_module, "chat_text", _stub_chat_text)

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        r = client.post("/api/chat?thread_id=h1",
                        json={"message": "今天见了某某科技的王经理，预算50万左右"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "awaiting_confirm"
        assert body["interrupt"]["is_new"] is True   # 中断载荷里带 is_new

        r2 = client.post("/api/confirm?thread_id=h1",
                         json={"confirmed": True})
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["status"] == "done"
        assert "已记录" in body2["reply"]

    assert services.find_customer("某某科技"), "确认后客户应入库"


def test_reject_then_confirm(monkeypatch):
    """驳回一次 -> 再次出卡片 -> 确认 -> 入库（revise 环路的 HTTP 形态）。"""
    monkeypatch.setattr(llm_module, "chat_json", _stub_chat_json)
    monkeypatch.setattr(llm_module, "chat_text", _stub_chat_text)

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        client.post("/api/chat?thread_id=h2",
                    json={"message": "今天见了某某科技的王经理"})
        r = client.post("/api/confirm?thread_id=h2",
                        json={"confirmed": False, "reason": "客户名请写全称"})
        assert r.json()["status"] == "awaiting_confirm"   # 重抽后再次挂起
        r2 = client.post("/api/confirm?thread_id=h2",
                         json={"confirmed": True})
        assert "已记录" in r2.json()["reply"]


def test_chat_stream_sse_shape(monkeypatch):
    """SSE 流式端点：应看到 node 事件流 + 结尾 interrupt 事件（等待确认卡片）。
    这是 M4 前端接入用的接口形状，桩 LLM 下也要能拿到完整事件序列。"""
    monkeypatch.setattr(llm_module, "chat_json", _stub_chat_json)
    monkeypatch.setattr(llm_module, "chat_text", _stub_chat_text)

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        with client.stream("POST", "/api/chat-stream?thread_id=s1",
                           json={"message": "今天见了某某科技的王经理"}) as resp:
            assert resp.status_code == 200
            raw = b"".join(resp.iter_bytes()).decode("utf-8")

    assert "event: node" in raw
    assert '"node": "router"' in raw or '"node":"router"' in raw
    assert "event: interrupt" in raw
    assert "confirm_customer_draft" in raw


def test_panel_and_reminder_endpoints(monkeypatch):
    # 直接造数据（走业务层），再验证 REST 端点读得到
    cid = services.create_customer("北辰零售")
    services.log_followup(
        cid, "demo", "报了方案",
        deal_stage="方案报价",
        created_at=f"{(date.today() - timedelta(days=9)).isoformat()} 10:00:00",
        next_action="跟进反馈", next_date=(date.today() - timedelta(days=1)).isoformat(),
    )
    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        assert client.get("/api/today-tasks").json(), "今日待办应有到期/逾期任务"
        assert client.get("/api/scan-stagnant?days=7").json(), "停滞扫描应有结果"
        reminders = client.get("/api/reminders").json()
        kinds = {r["kind"] for r in reminders if r.get("customer_id") == cid}
        assert {"stagnant", "task_due"} <= kinds