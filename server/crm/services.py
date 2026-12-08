"""业务服务层：MCP 工具 与 Agent 节点 共用同一份实现（单一事实来源）。

对应 docs/04「MCP 工具清单」：这里的每个函数 ≈ 一个 MCP 工具。
分层原因：MCP 只是"协议包装"；如果 Agent 节点绕开 MCP 又写一份逻辑，
两边迟早烂掉。这里不 import mcp——它是纯 Python 业务，谁都能调。
"""
from datetime import date

from crm import db

# 意向阶段的合法取值（工具参数校验的枚举来源）
STAGES = ("初步接触", "需求确认", "方案报价", "谈判", "赢单", "输单")

# "高意向"在查询/推荐里的等价阶段集合（docs/03 决策 3 的落点）
HIGH_INTENT_STAGES = ("需求确认", "方案报价", "谈判")

# 终态：成交/放弃之后不需要再跟进。提醒（停滞扫描）必须排除，
# 否则销售会在面板上看到"赢单客户 39 天未跟进"这种无意义提醒。
CLOSED_STAGES = ("赢单", "输单")


def find_customer(name: str, owner: str | None = None, conn=None) -> list[dict]:
    """写库前去重、判 is_new。精确命中 100 分，包含匹配 60 分（粗打分即可）。

    owner 传入时只在该销售名下查重 —— 否则 A 销售建档会命中 B 销售的客户，
    去重就成了跨租户数据泄露。
    """
    rows = db.find_customers_by_name(name, owner=owner, conn=conn)
    out = []
    for r in rows:
        score = 100 if r["name"] == name else 60
        out.append({"id": r["id"], "name": r["name"], "score": score, "owner": r["owner"]})
    return out


def _validate_stage(stage: str | list[str] | None):
    """校验单个或一组意向阶段；返回原值（list 语义 = 多阶段并集，查询用）。"""
    if stage is None:
        return stage
    stages = stage if isinstance(stage, (list, tuple)) else [stage]
    bad = [s for s in stages if s not in STAGES]
    if bad:
        raise ValueError(f"非法意向阶段: {bad}，合法值: {STAGES}")
    return stage


def create_customer(name: str, owner: str = "demo", industry: str | None = None,
                    scale: str | None = None, contact_name: str | None = None,
                    contact_role: str | None = None, contact_phone: str | None = None,
                    conn=None) -> int:
    """新建客户（is_new=True 时调用）。联系人随客户一起建。"""
    if not name or not name.strip():
        raise ValueError("客户名不能为空")
    cid = db.insert_customer(name.strip(), industry, scale, owner, conn=conn)
    if contact_name:
        db.insert_contact(cid, contact_name.strip(), contact_role, contact_phone, conn=conn)
    return cid


def log_followup(customer_id: int, owner: str, content: str, intent: str | None = None,
                 deal_stage: str | None = None, amount: float | None = None,
                 next_action: str | None = None, next_date: str | None = None,
                 created_at: str | None = None, conn=None) -> dict:
    """核心写入工具（粗粒度原则）：一条调用完成
    写跟进 + 确保/更新 deal + 自动建任务。返回结构化结果供 Agent 说人话。
    created_at 仅种子脚本/测试回填历史时间线用，MCP 工具不暴露。
    conn 由调用方传入时表示"参与外层事务"（见 record_visit）。"""
    deal_stage = _validate_stage(deal_stage)
    deal = db.get_deal_by_customer(customer_id, conn=conn)
    if deal is None:
        deal_id = db.insert_deal(customer_id, None, deal_stage or "初步接触", amount, conn=conn)
    else:
        deal_id = deal["id"]
        db.update_deal(customer_id, deal_stage, amount, conn=conn)

    fid = db.insert_followup(customer_id, deal_id, owner, content, intent, next_action,
                             next_date, created_at=created_at, conn=conn)

    task_id = None
    if next_action:
        task_id = db.insert_task(customer_id, owner, next_action, next_date, conn=conn)
    return {"followup_id": fid, "task_id": task_id, "task_created": task_id is not None}


def record_visit(draft: dict, owner: str, content: str, is_new: bool) -> dict:
    """一次拜访记录**原子落库**：新客建档（含联系人）+ 写跟进 + 更新阶段/金额 + 建任务。

    全部在同一个事务里：任一步失败整体回滚，不会留下"有客户、没跟进"的孤儿数据。
    入参 draft 里的 deal_stage/amount/next_date 需已由调用方归一化（见 agent/nodes.py）。
    """
    with db.transaction() as conn:
        if is_new:
            customer_id = create_customer(
                draft["customer_name"], owner=owner,
                industry=draft.get("industry"), scale=draft.get("scale"),
                contact_name=draft.get("contact_name"),
                contact_role=draft.get("contact_role"),
                contact_phone=draft.get("contact_phone"),
                conn=conn,
            )
        else:
            customer_id = draft.get("customer_id")
            if not customer_id:
                raise ValueError("既有客户缺少 customer_id，无法写跟进")

        res = log_followup(
            customer_id, owner, content,
            intent=draft.get("intent"),
            deal_stage=draft.get("deal_stage"),
            amount=draft.get("amount"),
            next_action=draft.get("next_action"),
            next_date=draft.get("next_date"),
            conn=conn,
        )
    return {"customer_id": customer_id, **res}


def query_customers(owner: str | None = None, stage: str | None = None,
                    min_amount: float | None = None, stagnant_days: int | None = None,
                    keyword: str | None = None) -> list[dict]:
    """查询链路主力。stagnant_days=N 筛"N 天没跟进"。
    演示数据量小，停滞过滤放 Python 里做，可读性优先；生产量级改回 SQL（见 db.query_customers 注释）。
    """
    _validate_stage(stage)
    rows = db.query_customers(owner, stage, min_amount, keyword)
    if stagnant_days is not None:
        rows = [r for r in rows if r["stagnant_days"] is None or r["stagnant_days"] >= stagnant_days]
    return [dict(r) for r in rows]


def get_customer_timeline(customer_id: int, owner: str | None = None) -> dict | None:
    """离职交接/新人接手场景：客户信息 + 完整跟进时间线 + deal。

    owner 传入时校验归属：别人的客户抛 PermissionError（HTTP 层映射成 403）。
    """
    row = db._fetch_one("SELECT * FROM customers WHERE id = ?", (customer_id,))
    if row is None:
        return None
    if owner and row["owner"] != owner:
        raise PermissionError("无权访问该客户")
    return {
        "customer": dict(row),
        "deal": dict(db.get_deal_by_customer(customer_id)) if db.get_deal_by_customer(customer_id) else None,
        "followups": [dict(r) for r in db.get_followups(customer_id)],
    }


def scan_stagnant(days: int = 7, owner: str | None = None) -> list[dict]:
    """主动提醒链路的数据源：停滞 N 天以上的**在跟进**客户（排除赢单/输单终态）。

    终态客户已经成交或放弃，不需要再跟进；把它们放进提醒会让销售不信任这个面板。
    推荐链路（recommend_customers）用 HIGH_INTENT_STAGES 白名单，天然不含终态。
    """
    rows = query_customers(owner=owner, stagnant_days=days)
    return [r for r in rows if r.get("stage") not in CLOSED_STAGES]


def recommend_customers(owner: str | None = None, stage: str | None = None,
                        stagnant_days: int = 7) -> list[dict]:
    """推荐 = 停滞 + 高意向（阶段默认收敛到 需求确认/方案报价/谈判）。
    结果是"候选 + 事实"（停滞天数/阶段/预算/最近意向），话术由 recommend 节点生成。
    """
    rows = query_customers(owner=owner, stagnant_days=stagnant_days)
    if stage:
        stages = set(stage) if isinstance(stage, (list, tuple)) else {stage}
        _validate_stage(stage)
        rows = [r for r in rows if r["stage"] in stages]
    else:
        rows = [r for r in rows if r["stage"] in HIGH_INTENT_STAGES]
    return rows


def list_today_tasks(owner: str | None = None) -> list[dict]:
    """今日面板：到期 + 逾期未完成的跟进任务。"""
    return [dict(r) for r in db.list_pending_tasks(owner, due_on_or_before=date.today().isoformat())]


def build_reminders(owner: str | None = None, stagnant_days: int = 7) -> list[dict]:
    """主动提醒链路数据源：停滞客户 + 到期/逾期任务 合并成提醒列表。
    演示期"按需计算"（前端打开即见，docs/01 D18）；
    D17 接 IM 推送时，换 APScheduler 定时调用本函数并落 reminders 表即可，函数体不用动。
    """
    out: list[dict] = []
    for r in scan_stagnant(owner=owner, days=stagnant_days):
        out.append({
            "kind": "stagnant",
            "customer_id": r["id"],
            "customer_name": r["name"],
            "stage": r.get("stage"),
            "days": r.get("stagnant_days"),
            "last_intent": r.get("last_intent"),
            "reason": f"{r.get('stage') or '初步接触'}阶段已 {r.get('stagnant_days')} 天未跟进",
        })
    for t in list_today_tasks(owner):
        out.append({
            "kind": "task_due",
            "task_id": t["id"],
            "customer_id": t["customer_id"],
            "customer_name": t["customer_name"],
            "title": t["title"],
            "due_date": t["due_date"],
            "reason": f"跟进任务已到期或逾期：{t['title']}",
        })
    return out