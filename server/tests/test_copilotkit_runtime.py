"""CopilotKit 自托管 runtime 的协议级测试（stub LLM，全链路确定、不依赖 Key/网络）。

覆盖 npm @copilotkit/runtime-client-gql 1.89 的真实契约：
availableAgents / loadAgentState / generateCopilotResponse（含 HITL 双程）。
stub 方式：monkeypatch agent.llm.chat_json / chat_text（图节点统一走 from agent import llm）。
"""
import json

import pytest
from fastapi.testclient import TestClient

import main as main_module
from agent import llm


# ---------- stub LLM：router 判 log_record，抽取给固定值 ----------

def _stub_chat_json(system, user, temperature=0.2):
    if "log_record" in system:            # router.md：意图分类
        return {"intent": "log_record"}
    if "query_customers" in system:        # query.md：查询参数
        return {"keyword": None, "min_amount": None, "stage": None, "stagnant_days": None}
    if "customer_name" in system:          # extract.md：结构化抽取
        return {
            "customer_name": "破浪科技",
            "contact_name": "王总",
            "contact_role": "市场",
            "contact_phone": None,
            "industry": None,
            "scale": None,
            "needs": "AI客服",
            "intent": "有兴趣",
            "deal_stage": "需求确认",
            "amount": 300000,
            "next_action": "下周三前给报价",
            "next_date": None,
        }
    return {}


def _stub_chat_text(system, user, temperature=0.5):
    return "已确认写入 CRM。"


def _agent_state_msg(thread_id: str) -> dict:
    """前端聊天里始终带着线程状态消息；runtime 靠它取 thread_id（也是多线程的依据）。"""
    return {"id": "ast-0", "createdAt": 0, "agentStateMessage": {
        "threadId": thread_id, "role": "assistant", "agentName": "sales_copilot",
        "nodeName": None, "runId": None, "active": False, "running": False,
        "state": "{}"}}


@pytest.fixture(autouse=True)
def _stub_llm(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", _stub_chat_json)
    monkeypatch.setattr(llm, "chat_text", _stub_chat_text)


RAW_QUERY = "query availableAgents { availableAgents { agents { name id description } } }"


def _gql(client, operation, variables, query=""):
    return client.post("/graphql", json={
        "query": query or f"mutation {operation}", "operationName": operation, "variables": {"data": variables},
    })


def test_available_agents():
    with TestClient(main_module.app) as client:
        r = client.post("/graphql", json={"query": RAW_QUERY, "operationName": "availableAgents"})
    assert r.status_code == 200
    agents = r.json()["data"]["availableAgents"]["agents"]
    assert agents[0]["name"] == "sales_copilot"
    assert agents[0]["id"] == "sales_copilot"


def test_generate_interrupt_then_confirm_roundtrip():
    """第一程：发拜访记录 -> Pending 确认卡片 + metaEvents 中断；第二程：resultMessage -> Success 回执。"""
    with TestClient(main_module.app) as client:
        tid = "protocol-1"

        # 第一程：新消息进入，图走到 confirm 中断
        r1 = _gql(client, "generateCopilotResponse", {
            "messages": [
                _agent_state_msg(tid),
                {"id": "m1", "createdAt": 1, "textMessage": {
                    "content": "今天见了破浪科技的王总，对AI客服有兴趣，预算30万", "role": "user"}},
            ],
            "frontend": {"actions": [], "url": "http://localhost:3000"},
            "metadata": {"requestType": "Chat"},
        })
        assert r1.status_code == 200
        body1 = r1.json()["data"]["generateCopilotResponse"]
        assert body1["threadId"] == tid
        msgs1 = body1["messages"]
        assert msgs1[0]["__typename"] == "ActionExecutionMessageOutput"
        assert msgs1[0]["name"] == "confirm_customer_draft"
        assert msgs1[0]["status"]["code"] == "Pending"
        # arguments 是 JSON 分片数组（前端 getPartialArguments 拼接解析）
        draft = json.loads("".join(msgs1[0]["arguments"]))
        assert draft["draft"]["customer_name"] == "破浪科技"
        assert draft["is_new"] is True
        # metaEvents 给出中断事件（v1 的 HITL 通道）
        me = body1["metaEvents"][0]
        assert me["__typename"] == "LangGraphInterruptEvent"
        assert me["name"] == "confirm_customer_draft"
        assert me["value"]["draft"]["amount"] == 300000

        # 第二程：用户点了"确认入库" -> 前端回传 resultMessage -> 恢复图写库
        r2 = _gql(client, "generateCopilotResponse", {
            "messages": [
                _agent_state_msg(tid),
                {"id": "m1", "createdAt": 1, "textMessage": {
                    "content": "今天见了破浪科技的王总，对AI客服有兴趣，预算30万", "role": "user"}},
                {"id": "m2", "createdAt": 2, "resultMessage": {
                    "actionName": "confirm_customer_draft", "actionExecutionId": "a1",
                    "result": {"confirmed": True, "draft": draft["draft"]}}},
            ],
        })
        assert r2.status_code == 200
        body2 = r2.json()["data"]["generateCopilotResponse"]
        assert body2["messages"][0]["__typename"] == "TextMessageOutput"
        assert "".join(body2["messages"][0]["content"])  # 字符串数组拼接为非空回执
        assert body2["messages"][0]["status"]["code"] == "Success"
        assert body2["metaEvents"] == []

        # 客户真的入库了（stub 走 mcp_write 写临时库）
        from crm import services
        assert services.find_customer("破浪科技")


def test_load_agent_state_after_thread_exists():
    with TestClient(main_module.app) as client:
        _gql(client, "generateCopilotResponse", {
            "threadId": "protocol-3",
            "messages": [{"id": "m1", "createdAt": 1, "textMessage": {
                "content": "今天见了破浪科技的王总", "role": "user"}}],
        })
        r = _gql(client, "loadAgentState", {"threadId": "protocol-3"})
    body = r.json()["data"]["loadAgentState"]
    assert body["threadExists"] is True
    assert body["threadId"] == "protocol-3"
    assert json.loads(body["state"])["intent"] == "log_record"


def test_unknown_operation_returns_errors():
    with TestClient(main_module.app) as client:
        r = client.post("/graphql", json={"query": "query foo", "operationName": "foo", "variables": {}})
    assert r.status_code == 200
    assert "errors" in r.json()


def test_runtime_info_detect_both_transports():
    """客户端 runtime 探测：GET {url}/info 与 JSON-RPC POST {method:info} 都要有 agents 映射。"""
    with TestClient(main_module.app) as client:
        r_get = client.get("/graphql/info")
        assert r_get.status_code == 200
        info = r_get.json()
        assert "agents" in info and isinstance(info["agents"], dict), "agents 必须是对象映射"
        assert "sales_copilot" in info["agents"]
        assert "default" in info["agents"], "v1 聊天默认找 default agent"
        assert r_get.headers.get("X-CopilotKit-Runtime-Version") == "1.89.0"

        r_post = client.post("/graphql", json={"method": "info"})
        assert r_post.status_code == 200
        assert r_post.json()["agents"] == info["agents"]