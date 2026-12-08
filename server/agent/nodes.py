"""LangGraph 各节点：一个函数 = 图上一个节点（docs/03 状态机）。

三大纪律（面试讲这些）：
1. 纯规则节点（check_missing/merge 判断/recommend 组装）不碰 LLM；
   LLM 只出现在 router/extract/clarify/query/recommend 等"语义"节点。
2. 工具调用直接复用 crm/services.py（与 MCP 工具同一份实现），
   省掉进程往返；MCP Server 是给"外部协议演示"用的薄包装。
3. 节点只返回"要更新的字段"（return dict 会被 merge 进 state），
   不修改 state 本身——不可变更新的心智模型，debug 靠 checkpoint 回放。

说明：owner 目前写死 'demo'，M4 接登录后从会话上下文取（docs/04 原则 4）。
"""
import json
import logging
import re
from datetime import date

from langchain_core.messages import AIMessage, HumanMessage

try:  # langgraph 新版本统一在 types 导出；老版本回溯兼容
    from langgraph.types import interrupt
except ImportError:  # pragma: no cover
    from langgraph.graph import interrupt

from crm import services
from agent import llm
from agent.prompts import load_prompt

logger = logging.getLogger("salescopilot.nodes")

# 缺字段时的中文标签（clarify 提问用）
_FIELD_LABELS = {
    "customer_name": "客户公司名",
    "contact_name": "联系人",
    "deal_stage": "意向阶段",
    "next_action": "下一步动作",
}

# 新客户 vs 老客户的关键字段（docs/03 决策 2）
_KEY_FIELDS_NEW = ["customer_name", "contact_name", "deal_stage"]
_KEY_FIELDS_OLD = ["next_action"]

_WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

def _owner(state) -> str:
    """会话归属销售：由 main.py 从 X-Demo-Token 解析后写进图状态。"""
    return state.get("owner") or "demo"


def _today() -> tuple[str, str]:
    d = date.today()
    return d.isoformat(), _WEEKDAYS[d.weekday()]


def latest_user_text(state) -> str:
    """取对话里最后一条用户消息（多条用户消息时取最后一条）。"""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            return msg.content
    return ""


# ---------- 意图入口 ----------

def router_node(state) -> dict:
    """意图分类：log_record / query / chat。
    特例：若正处于追问流程中（有草稿、有缺字段、未决），用户下一条消息
    一定是"对追问的回答"，直接标 clarify_reply，不做语义分类（省一次误判）。
    """
    if (state.get("missing_fields") and state.get("draft")
            and state.get("confirmed") is None and not state.get("reject_reason")):
        return {"intent": "clarify_reply"}
    data = llm.chat_json(load_prompt("router"), latest_user_text(state))
    return {"intent": data.get("intent", "chat")}


# ---------- 录入链路 ----------

def extract_node(state) -> dict:
    """抽取结构化字段 + 判新/老客户（内部先调 find_customer，docs/03）。
    驳回重抽时：user 带着驳回原因回来（extra），提示模型修正。"""
    text = latest_user_text(state)
    today, weekday = _today()
    extra = ""
    if state.get("reject_reason"):
        # 驳回原因 = 用户对上次抽取的权威修正（演示/真实场景都需要可靠纠正）
        extra = (
            f"【上次驳回原因】{state['reject_reason']}\n"
            "用户对上次抽取结果不满意，你必须在本次抽取中采纳驳回原因里的修正意见："
            "若原因明确指出某字段的值不对（如客户名称、联系人、预算、日期等），"
            "直接以原因中的正确值为准覆盖原文信息，不要照抄原文的错误值。"
        )
    data = llm.chat_json(
        load_prompt("extract").format(today=today, weekday=weekday, extra=extra),
        text,
    )

    name = (data.get("customer_name") or "").strip()
    dup = services.find_customer(name, owner=_owner(state)) if name else []
    amount = _to_amount(data.get("amount"))

    draft = {
        "customer_name": name,
        "contact_name": data.get("contact_name"),
        "contact_role": data.get("contact_role"),
        "contact_phone": data.get("contact_phone"),
        "industry": data.get("industry"),
        "scale": data.get("scale"),
        "needs": data.get("needs"),
        "intent": data.get("intent"),
        "deal_stage": data.get("deal_stage") if data.get("deal_stage") else None,
        "amount": amount,
        # 原始金额解析失败时给确认卡片一个显式提示，不再静默丢成 null
        "amount_warning": _amount_warning(data.get("amount"), amount),
        "next_action": data.get("next_action"),
        "next_date": data.get("next_date"),
    }

    if dup:  # 疑似已有客户 -> 追加跟进模式
        draft["customer_id"] = dup[0]["id"]
        return {
            "draft": draft,
            "is_new": False,
            "duplicate_hint": f"疑似已有客户「{dup[0]['name']}」，将追加为该客户的跟进",
            "missing_fields": [],
            "reject_reason": None,
        }
    return {
        "draft": draft,
        "is_new": True,
        "duplicate_hint": None,
        "missing_fields": [],
        "reject_reason": None,
    }


def merge_node(state) -> dict:
    """追问回答合并：只从回答里抽取缺失字段的值，绝不重抽整条（docs/03 决策 6）。"""
    draft = dict(state["draft"])
    missing = state.get("missing_fields") or []
    if not missing:
        return {"draft": draft}
    today, weekday = _today()
    system = load_prompt("merge").format(
        today=today,
        missing="、".join(_FIELD_LABELS.get(m, m) for m in missing),
        draft=json.dumps(draft, ensure_ascii=False),
        answer=latest_user_text(state),
    )
    try:
        data = llm.chat_json(system, "")
    except Exception:
        logger.exception("merge 节点解析失败，保留原草稿（不打断对话）")
        data = {}
    for key, val in data.items():
        if key in _KEY_FIELDS_NEW + _KEY_FIELDS_OLD and val:
            if key == "amount":
                val = _to_amount(val)
            if key == "deal_stage":
                val = _coerce_stage(val)
            if key == "next_date":
                val = _coerce_date(val)
            draft[key] = val
    return {"draft": draft}


def check_missing_node(state) -> dict:
    """按 is_new 分叉检查关键字段（新客户 vs 老客户，docs/03 决策 2）。"""
    draft = state.get("draft") or {}
    if not draft:
        return {"missing_fields": []}
    keys = _KEY_FIELDS_NEW if state.get("is_new") else _KEY_FIELDS_OLD
    missing = [k for k in keys if not draft.get(k)]
    return {"missing_fields": missing}


def clarify_node(state) -> dict:
    """缺字段 -> 生成追问（结束本轮，等用户回答；回答经 router 回到 merge）。"""
    missing = state.get("missing_fields") or []
    labels = "、".join(_FIELD_LABELS.get(m, m) for m in missing)
    question = llm.chat_text(
        load_prompt("clarify").format(missing_fields=labels),
        latest_user_text(state),
    )
    return {
        "messages": [AIMessage(content=question)],
        "clarify_rounds": (state.get("clarify_rounds") or 0) + 1,
    }


def confirm_node(state) -> dict:
    """唯一 HITL 触发点：interrupt() 挂起整张图，payload 交给前端确认卡片；
    前端 respond() 的内容作为 interrupt() 的返回值恢复执行（docs/03 决策 5）。"""
    user = interrupt({
        "type": "confirm_customer_draft",   # 与前端 useCopilotAction 的 name 一致
        "draft": state["draft"],
        "is_new": state["is_new"],
        "missing_fields": state["missing_fields"],
        "duplicate_hint": state["duplicate_hint"],
    })
    return {
        "confirmed": user["confirmed"],
        "draft": user.get("draft") or state["draft"],   # or：前端没回 draft 时保留 checkpoint 里的
        "reject_reason": user.get("reason"),
    }


def revise_node(state) -> dict:
    """驳回 -> 计数器 +1，回 extract 重抽（上限 2 次，之后走 abort）。"""
    return {
        "revise_count": (state.get("revise_count") or 0) + 1,
        "confirmed": None,
        "missing_fields": [],
    }


def mcp_write_node(state) -> dict:
    """确认通过 -> 原子写库（客户/联系人/跟进/任务同一事务）+ 自动建任务。
    written 护栏：同一个线程重复确认（前端连点/脚本重复 resume）不产生二次入库。"""
    if state.get("written"):
        return {"messages": [AIMessage(content="这条记录已经入库了，无需重复确认。")]}

    draft = state["draft"]
    content = latest_user_text(state)
    payload = {
        "customer_name": draft.get("customer_name"),
        "customer_id": draft.get("customer_id"),
        "contact_name": draft.get("contact_name"),
        "contact_role": draft.get("contact_role"),
        "contact_phone": draft.get("contact_phone"),
        "industry": draft.get("industry"),
        "scale": draft.get("scale"),
        "intent": draft.get("intent"),
        "deal_stage": _coerce_stage(draft.get("deal_stage")),
        "amount": _to_amount(draft.get("amount")),
        "next_action": draft.get("next_action"),
        "next_date": _coerce_date(draft.get("next_date")),
    }
    res = services.record_visit(payload, owner=_owner(state), content=content,
                                is_new=bool(state.get("is_new")))

    name = draft.get("customer_name") or f"客户#{res['customer_id']}"
    reply = f"已记录【{name}】的跟进"
    if res["task_created"]:
        reply += f"，并创建了任务：{payload['next_action']}（{payload['next_date']}）"
    return {"messages": [AIMessage(content=reply + "。")], "written": True}


def abort_node(state) -> dict:
    """多次驳回放弃写库（不会自动放弃——卡片上可以直接改字段再确认）。"""
    return {"messages": [AIMessage(content="已放弃本次写入。你可以直接修改卡片字段后再次确认。")]}


def chat_reply_node(state) -> dict:
    """闲聊兜底：别让图没有出口。"""
    return {"messages": [AIMessage(content="我是销售助理。发一段拜访记录（如：今天见了某某公司…），我可以帮你建档和安排跟进；也可以问我客户进展。")]}


# ---------- 查询/推荐链路 ----------

def query_agent_node(state) -> dict:
    """自然语言 -> 参数化查询（不是 NL2SQL，docs/03 决策 3）。"""
    try:
        data = llm.chat_json(load_prompt("query"), latest_user_text(state))
    except Exception:
        logger.exception("查询参数解析失败，退化为无条件查询")
        data = {}
    allowed = {k: data[k] for k in ("stage", "min_amount", "stagnant_days", "keyword")
               if k in data and data[k] is not None}
    owner = _owner(state)          # owner 不由模型决定，永远取会话上下文
    try:
        rows = services.query_customers(owner=owner, **allowed)
    except ValueError:  # 模型给了非法 stage 等：参数校验在 services 内兜底
        rows = services.query_customers(owner=owner)
    return {"query_result": rows}


def recommend_node(state) -> dict:
    """给候选客户生成 推荐理由 + 跟进话术（事实来自数据，话术来自 LLM）。"""
    rows = state.get("query_result") or []
    if not rows:
        return {"recommendations": [], "messages": [AIMessage(content="没有符合条件的客户。")]}

    cards = [{
        "customer_id": r["id"], "name": r["name"], "stage": r.get("stage"),
        "stagnant_days": r.get("stagnant_days"), "amount": r.get("amount"),
        "last_intent": r.get("last_intent"),
    } for r in rows[:5]]
    try:
        data = llm.chat_json(
            load_prompt("recommend"),
            json.dumps(cards, ensure_ascii=False),
            temperature=0.7,
        )
        recs = data.get("recommendations", [])
    except Exception:
        logger.exception("推荐话术生成失败，退化为基础文案")
        recs = [{"customer_id": c["customer_id"], "name": c["name"],
                 "reason": f"停滞 {c.get('stagnant_days')} 天未跟进", "script": ""} for c in cards]

    lines = [f"【{r.get('name')}】{r.get('reason','')} 建议：{r.get('script','')}" for r in recs]
    reply = "为你找到以下高意向客户：\n" + "\n".join(lines)
    return {"recommendations": recs, "messages": [AIMessage(content=reply)]}


# ---------- 兜底工具函数 ----------

_UNIT_FACTORS = {"亿": 1e8, "万": 1e4, "千": 1e3, "元": 1.0}


def _to_amount(v) -> float | None:
    """金额归一化：50万 / 8千 / 1.2亿 / 50,000 / 500000 统一换算成"元"。
    无法识别返回 None —— 由 _amount_warning 在确认卡片上提示，不静默吞掉。"""
    if v in (None, "", "null") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("，", "").replace("￥", "").replace("¥", "")
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万|千|元)?", s)
    if not m:
        return None
    return float(m.group(1)) * _UNIT_FACTORS[m.group(2) or "元"]


def _amount_warning(raw, parsed) -> str | None:
    """模型给了金额但解析不出来时，回一个能在卡片上显示的原因。"""
    if parsed is not None or raw in (None, "", "null"):
        return None
    return f"金额「{raw}」无法识别，请手动填写"


def _coerce_stage(v: str | None) -> str | None:
    if v in services.STAGES:
        return v
    return None


def _coerce_date(v: str | None) -> str | None:
    if not v:
        return None
    try:
        d = date.fromisoformat(str(v)[:10])
        return d.isoformat()
    except ValueError:
        return None