"""离线桩 LLM：`LLM_MOCK=1` 时启用，不需要 Key、不联网。

目的：任何人 clone 下来，不配 Key 也能走完「抽取 → 确认卡片 → 写库 → 建任务」，
用来演示和跑集成测试。它按 Prompt 里的标题做规则匹配，返回**结构合法**的 JSON；
效果不代表真实模型（真实效果见 `eval/` 的 17 条样本基线）。

约定：只做确定性规则，不引模型、不引网络；新增节点时在这里补一个分支即可。
"""
import json
import re
from datetime import date, timedelta

_WEEKDAYS_CN = "一二三四五六日"
_LABELS = ("客户公司名", "联系人", "意向阶段", "下一步动作")


def _intent(text: str) -> str:
    if re.search(r"见了|聊了|拜访|电话|会议|沟通|跟进", text):
        return "log_record"
    if re.search(r"哪些|谁|多少|查|停滞|推荐|高意向", text):
        return "query"
    return "chat"


def _amount(text: str) -> float | None:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万|千|元)?", text)
    if not m:
        return None
    unit = {"亿": 1e8, "万": 1e4, "千": 1e3, "元": 1}[m.group(2) or "元"]
    return float(m.group(1)) * unit


def _stage(text: str) -> str:
    if re.search(r"已签|签了|盖章|成交|赢单|付款", text):
        return "赢单"
    if re.search(r"放弃了|选了别家|输单|不做了", text):
        return "输单"
    if re.search(r"谈判|讨价|还价|砍价|走流程", text):
        return "谈判"
    if re.search(r"报价|方案|预算|价格|比价", text):
        return "方案报价"
    if re.search(r"兴趣|需求|想了解|试用", text):
        return "需求确认"
    return "初步接触"


def _next_action(text: str) -> str:
    if "报价" in text:
        return "准备报价单"
    if "方案" in text:
        return "发初步方案"
    if "合同" in text:
        return "发合同"
    if "演示" in text:
        return "安排产品演示"
    if re.search(r"见|拜访|约", text):
        return "约下次拜访"
    return "跟进沟通"


def _next_date(text: str, today: date) -> str:
    m = re.search(r"(下|这|本)?周([一二三四五六日])", text)
    if not m:
        return (today + timedelta(days=3)).isoformat()
    idx = _WEEKDAYS_CN.index(m.group(2))
    target = today + timedelta(days=(idx - today.weekday()) % 7)
    if m.group(1) == "下":
        target += timedelta(days=7)
    elif target < today:
        target += timedelta(days=7)
    return target.isoformat()


def _extract(text: str) -> dict:
    today = date.today()
    name = ""
    m = re.search(r"见了([^，,。；;\s]{2,20}?)的", text) or re.search(r"见了([^，,。；;\s]{2,20})", text)
    if m:
        name = m.group(1)

    m = re.search(r"的([\u4e00-\u9fa5]{1,3}(?:总|经理|工|主任|总监|老师|老板))", text)
    contact = m.group(1) if m else None

    m = re.search(r"对([^，,。]{2,12}?)(?:有|很|比较)?兴趣", text)
    needs = m.group(1) if m else None

    intent = re.split(r"[。！？\n]", text.strip())[0][:40] or None

    return {
        "customer_name": name or None,
        "contact_name": contact,
        "contact_role": None,
        "contact_phone": None,
        "industry": None,
        "scale": None,
        "needs": needs,
        "intent": intent,
        "deal_stage": _stage(text),
        "amount": _amount(text),
        "next_action": _next_action(text),
        "next_date": _next_date(text, today),
    }


def _query(text: str) -> dict:
    params: dict = {}
    if re.search(r"高意向|重点客户|有戏", text):
        params["stage"] = ["需求确认", "方案报价", "谈判"]
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*万", text)
    if m and re.search(r"以上|超过|大于", text):
        params["min_amount"] = float(m.group(1)) * 1e4
    if re.search(r"两周|14\s*天", text):
        params["stagnant_days"] = 14
    m = re.search(r"查(?:一下)?([^，,。？?]{2,8})", text)
    if m and not re.search(r"哪些|客户|高意向", m.group(1)):
        params["keyword"] = m.group(1).strip()
    return params


def _clarify(system: str) -> str:
    missing = [label for label in _LABELS if label in system]
    if not missing:
        return "还需要补充一点信息，方便再说细一点吗？"
    return "还需要补充：" + "、".join(missing) + "。方便说一下吗？"


def respond(system: str, user: str) -> str:
    """按 Prompt 标题分派；返回值与真实模型同构（JSON 字符串或纯文本）。"""
    if "意图分类器" in system:
        return json.dumps({"intent": _intent(user)}, ensure_ascii=False)
    if "结构化抽取器" in system:
        return json.dumps(_extract(user), ensure_ascii=False)
    if "还缺以下关键字段" in system:
        return _clarify(system)
    if "查询参数转换器" in system:
        return json.dumps(_query(user), ensure_ascii=False)
    if "销售教练" in system:
        return json.dumps({"recommendations": []}, ensure_ascii=False)
    if "草稿 JSON 和缺失字段" in system:
        return "{}"
    return "还需要补充：客户公司名、联系人。"