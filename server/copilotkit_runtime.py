"""CopilotKit 自托管 remote runtime —— GraphQL v1 协议直实现。

对应 npm @copilotkit/runtime-client-gql **1.89** 的契约（证据就锁在
web/node_modules/@copilotkit/runtime-client-gql/dist 的源码里，见 docs/decisions.md 13+）：

- 传输：`POST /graphql`，urql fetchExchange => **整包 JSON** 响应（@stream/@defer 可忽略），
  Content-Type: application/json
- 操作：
  * `availableAgents`                     -> { agents: [{name,id,description}] }
  * `loadAgentState($data)`               -> { threadId, threadExists, state, messages }
  * `generateCopilotResponse($data)`      -> CopilotResponse:
        { threadId, runId, extensions, status:{code}, messages:[...], metaEvents:[...] }
- 消息入站（convertMessagesToGqlInput）：{ textMessage:{content,role} } / { resultMessage:{...} } /
  { actionExecutionMessage:{name,arguments} } / { agentStateMessage:{threadId,...} }
- 消息出站（convertGqlOutputToMessages）：必须带 __typename：
  TextMessageOutput.content 是**字符串数组**；ActionExecutionMessageOutput.arguments 是 **JSON 分片数组**
- 状态枚举：MessageStatusCode = Success|Pending|Failed；MetaEventName = LangGraphInterruptEvent 等

HITL 通道（规格 05 确认卡片）：
- 图 interrupt 时 -> messages[0] = ActionExecutionMessageOutput(confirm_customer_draft, Pending)
  + metaEvents[0] = LangGraphInterruptEvent(type="langgraph.interrupt", value=载荷)
- 用户确认/驳回 -> 前端回传 resultMessage -> 用 resume(thread_id, payload) 恢复图
  （payload 与 /api/confirm 完全同构：{"confirmed":true,"draft":{...}} 或 {"confirmed":false,"reason":...}）

零新增依赖：不用 pip copilotkit 包（它的 REST /copilotkit/agent/* 协议与 npm 1.89 的
GraphQL 不匹配，且自带 langgraph/langchain 版本可能破坏已锁图版本）。
"""
import json
import uuid

from fastapi import FastAPI, Request, Response
from langchain_core.messages import HumanMessage

from agent.graph import graph, resume

AGENT_NAME = "sales_copilot"
AGENT_DESC = "销售跟进 Copilot：建档/跟进/查询/提醒（自托管 CopilotKit runtime）"
INTERRUPT_ACTION = "confirm_customer_draft"
# npm 客户端的聊天组件默认找名为 "default" 的 agent（v1 约定），注册一个别名指向同一张图
# （本 runtime 的 dispatch 不挑 agent 名，永远执行我们的图）
AGENT_ALIASES = {"default": "默认别名（指向同一张图）"}
# npm @copilotkit/runtime-client-gql 1.89 会拿响应头 X-CopilotKit-Runtime-Version 与自身版本比对，
# 不一致会告警/抛 CopilotKitVersionMismatchError（见 CopilotRuntimeClient.mjs::getPossibleVersionMismatch）。
RUNTIME_VERSION_HEADER = {"X-CopilotKit-Runtime-Version": "1.89.0"}


# ---------- 小工具 ----------


def _tid() -> str:
    return str(uuid.uuid4())


def _thread_id_from_messages(messages: list) -> str | None:
    """前端把线程信息放在 agentStateMessage 里；有则用之，实现"多线程聊天"。"""
    for m in reversed(messages or []):
        ast = m.get("agentStateMessage")
        if ast and ast.get("threadId"):
            return ast["threadId"]
    return None


def _last_user_text(messages: list) -> str | None:
    for m in reversed(messages or []):
        t = m.get("textMessage")
        if t and t.get("role") == "user" and t.get("content"):
            return t["content"]
    return None


def _find_resume_payload(messages: list) -> dict | None:
    """取最后一条"结果消息"当作 respond() 内容（= /api/confirm 的 body）。"""
    for m in reversed(messages or []):
        rm = m.get("resultMessage")
        if rm and rm.get("actionName") == INTERRUPT_ACTION:
            result = rm.get("result")
            if isinstance(result, dict):
                return result  # 前端直接给了 {"confirmed": ..., "draft"/"reason": ...}
            return {"confirmed": True, "draft": result}
        am = m.get("actionExecutionMessage")
        if am and am.get("name") == INTERRUPT_ACTION:
            try:
                args = json.loads("".join(am.get("arguments") or []))
            except json.JSONDecodeError:
                args = {}
            if isinstance(args, dict) and "confirmed" in args:
                return args
            return {"confirmed": True, "draft": args}
    return None


# ---------- 出站消息构造（对齐 convertGqlOutputToMessages 的字段要求） ----------


def _text_output(content: str) -> dict:
    return {
        "__typename": "TextMessageOutput",
        "id": _tid(),
        "role": "assistant",
        "content": [content],          # 注意：字符串数组
        "parentMessageId": None,
        "status": {"code": "Success"},
    }


def _action_pending_output(value: dict) -> dict:
    return {
        "__typename": "ActionExecutionMessageOutput",
        "id": _tid(),
        "name": INTERRUPT_ACTION,
        "arguments": [json.dumps(value, ensure_ascii=False)],  # JSON 分片数组
        "parentMessageId": None,
        "status": {"code": "Pending"},
    }


def _copilot_response(thread_id: str, messages: list, meta_events: list | None = None) -> dict:
    return {
        "threadId": thread_id,
        "runId": _tid(),
        "extensions": None,
        "status": {"code": "Success"},
        "messages": messages,
        "metaEvents": meta_events or [],
    }


# ---------- 三个 GraphQL 字段的实现 ----------


def _available_agents() -> dict:
    agents = [{"name": AGENT_NAME, "id": AGENT_NAME, "description": AGENT_DESC}]
    agents += [{"name": alias, "id": alias, "description": desc} for alias, desc in AGENT_ALIASES.items()]
    return {"data": {"availableAgents": {"agents": agents}}}


def _info_payload() -> dict:
    """GET {runtimeUrl}/info 与 JSON-RPC POST {method:'info'} 的载荷。

    客户端 performRuntimeConnection 会 Object.entries(runtimeInfo.agents) 逐个
    validateAndAssignAgent —— agents 必须是**按名索引的对象**，缺失即 TypeError。
    """
    agents = {AGENT_NAME: {"name": AGENT_NAME, "description": AGENT_DESC}}
    agents.update({a: {"name": a, "description": d} for a, d in AGENT_ALIASES.items()})
    return {
        "runtimeVersion": "1.89.0",   # 与 npm 客户端版本对齐，避免版本比对噪音
        "agents": agents,
        "threadEndpoints": {},
        "mode": "remote",
        "devMode": False,
    }


def _load_agent_state(data: dict) -> dict:
    thread_id = data.get("threadId") or _tid()
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = graph.get_state(config)
    exists = snapshot is not None
    state_json = None
    if exists:
        plain = {}
        for key, value in snapshot.values.items():
            if key == "messages":
                continue
            plain[key] = value if isinstance(value, (str, int, float, bool, list, dict, type(None))) else str(value)
        state_json = json.dumps(plain, ensure_ascii=False)
    return {"data": {"loadAgentState": {
        "threadId": thread_id, "threadExists": exists, "state": state_json, "messages": [],
    }}}


def _generate_copilot_response(data: dict) -> dict:
    messages = data.get("messages") or []
    thread_id = _thread_id_from_messages(messages) or data.get("threadId") or _tid()
    config = {"configurable": {"thread_id": thread_id}}

    resume_payload = _find_resume_payload(messages)
    if resume_payload is not None:
        if resume_payload.get("confirmed") is False:
            resume_payload = {"confirmed": False, "reason": resume_payload.get("reason") or "用户驳回"}
        result = resume(thread_id, resume_payload)
    else:
        user_text = _last_user_text(messages)
        if not user_text:
            return _copilot_response(thread_id, [])
        result = graph.invoke({"messages": [HumanMessage(content=user_text)]}, config=config)

    if "__interrupt__" in result:
        value = result["__interrupt__"][0].value
        return _copilot_response(
            thread_id,
            [_action_pending_output(value)],
            meta_events=[{
                "__typename": "LangGraphInterruptEvent",
                "type": "langgraph.interrupt",
                "name": INTERRUPT_ACTION,
                "value": value,
            }],
        )

    msgs = result.get("messages") or []
    last = msgs[-1] if msgs else None
    content = last.content if last is not None else ""
    if isinstance(content, list):
        content = "".join(str(c) for c in content)
    return _copilot_response(thread_id, [_text_output(str(content))])


# ---------- FastAPI 挂载 ----------


def _dispatch(body: dict, raw_query: str) -> dict:
    operation = (body.get("operationName") or "").strip()
    data = (body.get("variables") or {}).get("data") or {}
    if operation == "availableAgents" or (not operation and "availableAgents" in raw_query):
        return _available_agents()
    if operation == "loadAgentState" or "loadAgentState" in raw_query:
        return _load_agent_state(data)
    if operation == "generateCopilotResponse" or "generateCopilotResponse" in raw_query:
        return {"data": {"generateCopilotResponse": _generate_copilot_response(data)}}
    return {"errors": [{"message": f"unsupported operation: {operation or raw_query[:80]}"}]}


def install_copilotkit_runtime(app: FastAPI) -> None:
    """挂载 /graphql（CopilotKit runtime 协议）。urql 发 {query, variables, operationName}。"""

    @app.get("/graphql")
    @app.get("/graphql/{rest:path}")
    async def graphql_get(request: Request, rest: str = "") -> Response:
        # GET {runtimeUrl}/info（含 /graphql/info 与任意子路径）：客户端 runtime 探测
        # （fetchRuntimeInfoAutoDetect 先试 GET，404 才回退 POST {method:info}）
        return Response(
            content=json.dumps(_info_payload(), ensure_ascii=False),
            headers={**RUNTIME_VERSION_HEADER, "Content-Type": "application/json"},
        )

    @app.post("/graphql")
    @app.post("/graphql/{rest:path}")
    async def graphql(request: Request, rest: str = "") -> Response:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001 - 协议端点对坏包宽容
            body = {}
        # JSON-RPC 风格探测：POST {method: "info"}（fetchRuntimeInfoSingle 回退路径）
        if isinstance(body, dict) and "query" not in body and body.get("method") == "info":
            result = _info_payload()
        elif isinstance(body, dict) and "method" in body and "query" not in body:
            # 自托管 REST 传输的执行类方法（execute_agent / RunAgent 等）——本实现尚未覆盖，
            # 先落日志，下轮按真实载荷补齐（避免静默失败难排查）
            print(f"[copilotkit_runtime] 未覆盖的 JSON-RPC method={body.get('method')!r} "
                  f"path=/graphql/{rest} body={json.dumps(body, ensure_ascii=False)[:300]}")
            result = {"error": f"unsupported method: {body.get('method')}"}
        else:
            raw = body.get("query") or ""
            result = _dispatch(body, raw)
        return Response(
            content=json.dumps(result, ensure_ascii=False),
            headers={**RUNTIME_VERSION_HEADER, "Content-Type": "application/json"},
        )