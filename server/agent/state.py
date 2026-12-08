"""AgentState：整张图共用的"状态容器"（docs/03）。
规则：
- messages 用 add_messages reducer：节点只要返回新消息，框架自动追加，不用自己拼历史。
- 其余字段是"中间产物 / 控制标记"，节点直接读写。
- 谁写谁读一目了然，面试就这么讲。
"""
from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage


class AgentState(TypedDict, total=False):
    # 对话消息流（LLM 需要的历史就在这）
    messages: Annotated[list[AnyMessage], add_messages]

    # 会话归属销售：来自 X-Demo-Token（main.py::current_owner），
    # 查询/写库/去重都按它过滤——多租户的第一道闸，不能交给模型发挥。
    owner: str

    # —— 录入链路 ——
    intent: str                      # log_record | query | clarify_reply | chat
    draft: dict[str, Any]            # 抽取出的待确认草稿
    is_new: bool                     # True=新客户建档 / False=既有客户追加跟进
    duplicate_hint: str | None       # find_customer 命中的疑似重复提示
    missing_fields: list[str]        # 缺失关键字段（按 is_new 分叉计算）
    clarify_rounds: int              # 已追问轮数（上限 2，超限转确认卡片人工补全）
    confirmed: bool | None           # True=通过 / False=驳回 / None=未决
    reject_reason: str | None        # 驳回原因（统计 + 重抽参考）
    revise_count: int                # 驳回重抽次数（上限 2）
    written: bool                    # 护栏：mcp_write 已执行则拒绝重复入库
                                    #（防止前端/脚本对已结束线程重复 confirm）

    # —— 查询链路 ——
    query_result: list[dict]         # 查询/推荐候选（含停滞天数等事实）
    recommendations: list[dict]      # 推荐理由 + 话术（LLM 生成）