"""CopilotKit /graphql 协议端到端（真实模型，副本库隔离）。

浏览器实际走的路径原样复刻：
  POST /graphql {availableAgents}
  POST /graphql {generateCopilotResponse}  -> Pending 确认卡片 + LangGraphInterruptEvent
  POST /graphql {generateCopilotResponse(带 resultMessage)} -> Success 回执 + 客户入库

隔离：复制 data/crm.db -> data/crm_proto_copy.db，绝不碰演示库。
跑法：cd server && .venv/Scripts/python.exe -X utf8 scripts/e2e_copilotkit_protocol.py
"""
import json
import os
import shutil
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER_DIR))

DATA_DIR = SERVER_DIR / "data"
COPY_DB = DATA_DIR / "crm_proto_copy.db"
if COPY_DB.exists():
    COPY_DB.unlink()
shutil.copy2(DATA_DIR / "crm.db", COPY_DB)
os.environ["DATABASE_PATH"] = str(COPY_DB)

from fastapi.testclient import TestClient  # noqa: E402

import main as main_module  # noqa: E402


def gql(client, operation: str, variables: dict | None = None, query: str = ""):
    return client.post("/graphql", json={
        "query": query or f"mutation {operation}",
        "operationName": operation,
        "variables": {"data": variables} if variables is not None else {},
    })


def main() -> None:
    text = "今天见了极云数据的林总，他们对我们的数据分析平台感兴趣，预算120万，说下周三前要初步方案"
    with TestClient(main_module.app) as client:
        # 1) availableAgents
        r = client.post("/graphql", json={
            "query": "query availableAgents { availableAgents { agents { name id description } } }",
            "operationName": "availableAgents",
        })
        assert r.status_code == 200 and r.headers.get("X-CopilotKit-Runtime-Version"), "缺少版本头"
        agents = r.json()["data"]["availableAgents"]["agents"]
        assert agents[0]["name"] == "sales_copilot"
        print("[1] availableAgents OK ->", agents[0]["name"], "| 版本头:", r.headers["X-CopilotKit-Runtime-Version"])

        # 2) 第一程：发拜访记录 -> 等确认卡片
        r1 = gql(client, "generateCopilotResponse", {
            "messages": [
                {"id": "ast-0", "createdAt": 0, "agentStateMessage": {
                    "threadId": "proto-e2e", "role": "assistant", "agentName": "sales_copilot",
                    "nodeName": None, "runId": None, "active": False, "running": False, "state": "{}"}},
                {"id": "m1", "createdAt": 1, "textMessage": {"content": text, "role": "user"}},
            ],
            "metadata": {"requestType": "Chat"},
        })
        body1 = r1.json()["data"]["generateCopilotResponse"]
        msgs1 = body1["messages"]
        assert msgs1 and msgs1[0]["__typename"] == "ActionExecutionMessageOutput"
        assert msgs1[0]["name"] == "confirm_customer_draft"
        assert msgs1[0]["status"]["code"] == "Pending"
        payload = json.loads("".join(msgs1[0]["arguments"]))
        draft = payload["draft"]
        assert draft["customer_name"] == "极云数据" and draft["amount"] == 1200000, draft
        me = body1["metaEvents"][0]
        assert me["__typename"] == "LangGraphInterruptEvent" and me["name"] == "confirm_customer_draft"
        print("[2] 对话 -> 确认卡片 OK | customer_name =", draft["customer_name"], "| amount =", draft["amount"])

        # 3) 第二程：用户确认 -> 成功回执
        r2 = gql(client, "generateCopilotResponse", {
            "messages": [
                {"id": "ast-0", "createdAt": 0, "agentStateMessage": {
                    "threadId": "proto-e2e", "role": "assistant", "agentName": "sales_copilot",
                    "nodeName": None, "runId": None, "active": False, "running": False, "state": "{}"}},
                {"id": "m1", "createdAt": 1, "textMessage": {"content": text, "role": "user"}},
                {"id": "m2", "createdAt": 2, "resultMessage": {
                    "actionName": "confirm_customer_draft", "actionExecutionId": "a1",
                    "result": {"confirmed": True, "draft": draft}}},
            ],
        })
        body2 = r2.json()["data"]["generateCopilotResponse"]
        out = body2["messages"][0]
        assert out["__typename"] == "TextMessageOutput" and out["status"]["code"] == "Success"
        reply = "".join(out["content"])
        assert body2["metaEvents"] == []
        print("[3] 确认 -> 成功回执 OK | reply =", reply[:60], "...")

    # 4) 入库校验（副本库）
    from crm import services
    cust = services.find_customer("极云数据")
    assert cust, "确认后应写入副本库"
    if isinstance(cust, dict):
        print(f"[4] 客户已入库 -> id={cust.get('id')} stage={cust.get('deal_stage')} 副本库: {COPY_DB}")
    else:
        print(f"[4] 客户已入库 -> {cust} 副本库: {COPY_DB}")
    print("\n=== CopilotKit /graphql 协议 E2E 全部通过（真实模型） ===")


if __name__ == "__main__":
    main()