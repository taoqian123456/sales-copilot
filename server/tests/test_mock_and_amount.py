"""金额/日期归一化 + 离线桩模型（LLM_MOCK=1）的测试。

对应 P0 修复：
- 模型给「50万」这种带单位字符串时不再静默丢成 null（_to_amount / _amount_warning）；
- 没有 Key 也能走完 HITL 主链路（agent/mock_llm.py）。
"""
import json

from langchain_core.messages import HumanMessage

from agent import llm, mock_llm
from agent.graph import graph
from agent.nodes import _amount_warning, _to_amount
from agent.prompts import load_prompt


def test_amount_units_are_normalized():
    assert _to_amount("50万") == 500000
    assert _to_amount("8千") == 8000
    assert _to_amount("1.2亿") == 120000000
    assert _to_amount("50,000") == 50000
    assert _to_amount(600000) == 600000
    assert _to_amount(None) is None


def test_unparsable_amount_gets_warning_instead_of_silence():
    assert _to_amount("一堆钱") is None
    assert "无法识别" in _amount_warning("一堆钱", None)
    assert _amount_warning(None, None) is None          # 没给金额：不提示


def test_mock_llm_extracts_structured_draft():
    system = load_prompt("extract").format(today="2026-12-08", weekday="周二", extra="")
    data = json.loads(mock_llm.respond(system, "今天见了云杉科技的王总，对数据分析平台有兴趣，预算50万"))
    assert data["customer_name"] == "云杉科技"
    assert data["contact_name"] == "王总"
    assert data["amount"] == 500000
    assert data["deal_stage"] == "方案报价"


def test_mock_mode_runs_hitl_without_key(monkeypatch):
    """LLM_MOCK=1：不联网、不配 Key，也能从一句话走到确认卡片。"""
    monkeypatch.setattr(llm, "LLM_MOCK", True)
    result = graph.invoke(
        {"messages": [HumanMessage(content="今天见了蓝海数据的张工，对数据分析平台有兴趣，预算60万")]},
        config={"configurable": {"thread_id": "mock-hitl"}},
    )
    assert "__interrupt__" in result
    draft = result["__interrupt__"][0].value["draft"]
    assert draft["customer_name"] == "蓝海数据"
    assert draft["amount"] == 600000
    assert draft["amount_warning"] is None