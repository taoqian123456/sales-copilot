"""LangGraph 状态机装配（docs/03）。
条件边汇总（每一条都要能讲出"什么情况走哪条路"）：
- router:   log_record -> extract / clarify_reply -> merge / query -> query_agent / 其他 -> chat_reply
- check_missing: 有缺且追问<2轮 -> clarify；否则 -> confirm（超限转卡片人工补全）
- clarify:  追问后结束本轮（等用户回答，下一条消息经 router 回到 merge）
- confirm:  通过 -> mcp_write；驳回且重抽<2 -> revise；驳回已 2 次 -> abort
"""
from langgraph.graph import END, StateGraph

try:  # 新版本 Command 在 types；老版本在 graph
    from langgraph.types import Command
except ImportError:  # pragma: no cover
    from langgraph.graph import Command

from langgraph.checkpoint.memory import MemorySaver

from agent.state import AgentState
from agent import nodes

CLARIFY_MAX_ROUNDS = 2
REVISE_MAX_TIMES = 2


# ---------- 条件边函数（返回"下一个节点名"或经映射表） ----------

def route_by_intent(state) -> str:
    intent = state.get("intent")
    if intent == "log_record":
        return "extract"
    if intent == "clarify_reply":
        return "merge"
    if intent == "query":
        return "query_agent"
    return "chat_reply"


def after_check_missing(state) -> str:
    missing = state.get("missing_fields") or []
    if missing and (state.get("clarify_rounds") or 0) < CLARIFY_MAX_ROUNDS:
        return "clarify"
    return "confirm"  # 没缺 / 追问超限 -> 直接确认卡片（超限字段用户在卡片上补）


def after_confirm(state) -> str:
    if state.get("confirmed"):
        return "mcp_write"
    if (state.get("revise_count") or 0) >= REVISE_MAX_TIMES:
        return "abort"
    return "revise"


# ---------- 装配 ----------

builder = StateGraph(AgentState)
for node_name in (
    "router", "extract", "merge", "check_missing", "clarify", "confirm",
    "mcp_write", "revise", "abort", "chat_reply", "query_agent", "recommend",
):
    builder.add_node(node_name, getattr(nodes, f"{node_name}_node"))

builder.set_entry_point("router")
builder.add_conditional_edges("router", route_by_intent)
builder.add_edge("extract", "check_missing")
builder.add_conditional_edges("check_missing", after_check_missing,
                              {"clarify": "clarify", "confirm": "confirm"})
builder.add_edge("clarify", END)          # 追问后停，等用户回答
builder.add_edge("merge", "check_missing")
builder.add_conditional_edges("confirm", after_confirm,
                              {"mcp_write": "mcp_write", "revise": "revise", "abort": "abort"})
builder.add_edge("revise", "extract")
builder.add_edge("mcp_write", END)
builder.add_edge("abort", END)
builder.add_edge("chat_reply", END)
builder.add_edge("query_agent", "recommend")
builder.add_edge("recommend", END)

# 演示用内存 checkpointer；README 注明生产换 Postgres 持久化
memory = MemorySaver()
graph = builder.compile(checkpointer=memory)


def resume(thread_id: str, payload: dict) -> dict:
    """前端确认/驳回后的唯一恢复入口（docs/03 决策 5）。
    payload 是前端 respond() 的内容，例如 {"confirmed": true, "draft": {...}}。
    """
    return graph.invoke(
        Command(resume=payload),
        config={"configurable": {"thread_id": thread_id}},
    )