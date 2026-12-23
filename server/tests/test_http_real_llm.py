"""真实 LLM 的 HTTP 层集成测试：验证浏览器将要走的完整契约。

路径 = /api/chat-stream(SSE) -> interrupt 卡片 -> /api/confirm -> done 回执 -> DB 新客户。
conftest 的 autouse fixture 已把 DATABASE_PATH 指到每测试独立的临时库，写库不碰演示数据。
没有 LLM Key 时自动跳过（有 Key 时才是真的在验证）。
"""
import json
import os

import pytest
from fastapi.testclient import TestClient

import main as main_module
from settings import LLM_API_KEY

# 默认跳过：只有「有 Key」+「显式开启」才跑。
# 只判断 Key 存在是不够的——Key 在但网络不通时，这两条会红，且红得毫无信息量。
pytestmark = [
    pytest.mark.real_llm,
    pytest.mark.skipif(
        not (LLM_API_KEY and os.getenv("RUN_REAL_LLM") == "1"),
        reason="真实模型测试默认跳过：需要 LLM_API_KEY 且设置 RUN_REAL_LLM=1",
    ),
]


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    """把 SSE 原始文本解析成 [(event, data_json), ...]。与浏览器端 lib/api.ts 同一逻辑。"""
    frames: list[tuple[str, dict]] = []
    for frame in raw.split("\n\n"):
        lines = frame.split("\n")
        event_line = next((l for l in lines if l.startswith("event:")), None)
        data_line = next((l for l in lines if l.startswith("data:")), None)
        if event_line and data_line:
            frames.append((event_line[6:].strip(), json.loads(data_line[5:].strip())))
    return frames


def test_real_llm_sse_confirm_roundtrip():
    from crm import services

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        with client.stream(
            "POST",
            "/api/chat-stream?thread_id=real-http-1",
            json={"message": "今天见了破浪科技的市场王总，对AI客服产品有兴趣，预算30万，希望下周五前发方案"},
        ) as resp:
            assert resp.status_code == 200, "SSE 端点应 200"
            raw = b"".join(resp.iter_bytes()).decode("utf-8")

    events = _parse_sse(raw)
    nodes = [d["node"] for e, d in events if e == "node"]
    assert "router" in nodes and "extract" in nodes, f"应出现节点事件，实际: {nodes}"

    interrupt = next((d for e, d in events if e == "interrupt"), None)
    assert interrupt, f"应以 interrupt 事件结束（等待确认卡片），实际事件: {[e for e, _ in events]}"
    assert interrupt["type"] == "confirm_customer_draft"
    draft = interrupt["draft"]
    assert draft.get("customer_name") == "破浪科技"
    assert draft.get("contact_name") == "王总"
    assert draft.get("amount") == 300000, f"30万应换算为 300000，实际 {draft.get('amount')}"
    assert interrupt["is_new"] is True

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        r = client.post("/api/confirm?thread_id=real-http-1", json={"confirmed": True})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "done"
        assert "已记录" in body["reply"]

    assert services.find_customer("破浪科技"), "确认后客户应入库（临时库）"


def test_real_llm_nl_query_through_http():
    """真实链路：造"停滞+高意向"数据 -> 查询 -> 应走到 done 且回复点名该客户。"""
    from datetime import date, timedelta

    from crm import services

    cid = services.create_customer("星火传媒")
    services.log_followup(
        cid, "demo", "报了方案在等反馈", deal_stage="方案报价", amount=600000,
        created_at=f"{(date.today() - timedelta(days=15)).isoformat()} 09:00:00",
    )

    with TestClient(main_module.app) as client:
        client.headers['X-Demo-Token'] = 'demo-token'   # 最小鉴权：token -> owner
        r = client.post(
            "/api/chat?thread_id=real-http-2",
            json={"message": "最近两周高意向但没跟进的客户有哪些"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "done", f"查询不应挂起确认，实际: {body['status']}"
        assert "星火传媒" in body["reply"], f"回复应点名星火传媒，实际: {body['reply'][:120]}"