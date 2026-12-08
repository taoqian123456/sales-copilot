"""MCP Server（stdio 传输）：把 crm/services.py 的业务能力暴露成 Agent 工具。

对应 docs/04「MCP 工具清单（6 个）」。
关键设计：这里只做"协议包装"——每个 @mcp.tool 的函数体就是一行转调 services。
Agent 节点（agent/nodes.py）直接 import services（同一份实现）；
而这个 Server 是给"外部 Agent / 想演示 MCP 协议的人"走的路径（scripts/smoke_mcp.py）。
这样业务逻辑只有一份，MCP 层永远薄。

启动：cd server && python -m mcp_server.server （或 scripts/smoke_mcp.py 自动拉起）
"""
import sys
from pathlib import Path

# 被 `python mcp_server/server.py` 直接执行时 sys.path[0]=mcp_server/，
# 需要先把 server/ 加进路径（settings.py 里也有同样的幂等兜底）。
SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from mcp.server.fastmcp import FastMCP  # noqa: E402
from crm import db, services  # noqa: E402

mcp = FastMCP("sales-copilot-crm")


@mcp.tool()
def find_customer(name: str, owner: str = "demo") -> list:
    """按客户名找已有客户（写库前去重、判断新老客户）。owner 决定查哪个销售的名下。"""
    return services.find_customer(name, owner=owner)


@mcp.tool()
def create_customer(name: str, industry: str | None = None, scale: str | None = None,
                    contact_name: str | None = None, contact_role: str | None = None,
                    contact_phone: str | None = None, owner: str = "demo") -> int:
    """新建客户（含可选联系人），返回 customer_id。"""
    return services.create_customer(name, owner=owner, industry=industry, scale=scale,
                                    contact_name=contact_name, contact_role=contact_role,
                                    contact_phone=contact_phone)


@mcp.tool()
def log_followup(customer_id: int, content: str, intent: str | None = None,
                 deal_stage: str | None = None, amount: float | None = None,
                 next_action: str | None = None, next_date: str | None = None,
                 owner: str = "demo") -> dict:
    """核心写入工具：写跟进 + 更新意向阶段/预算 + 自动建跟进任务。"""
    return services.log_followup(customer_id, owner=owner, content=content, intent=intent,
                                 deal_stage=deal_stage, amount=amount,
                                 next_action=next_action, next_date=next_date)


@mcp.tool()
def query_customers(owner: str | None = None, stage: str | None = None,
                    min_amount: float | None = None, stagnant_days: int | None = None,
                    keyword: str | None = None) -> list:
    """按条件查客户卡片（阶段/金额/停滞天数/关键词）。"""
    return services.query_customers(owner=owner, stage=stage, min_amount=min_amount,
                                    stagnant_days=stagnant_days, keyword=keyword)


@mcp.tool()
def get_customer_timeline(customer_id: int, owner: str = "demo") -> dict:
    """客户信息 + 完整跟进时间线 + deal（离职交接/新人接手场景）。别人的客户会报错。"""
    return services.get_customer_timeline(customer_id, owner=owner)


@mcp.tool()
def recommend_customers(owner: str | None = None, stage: str | None = None,
                        stagnant_days: int = 7) -> list:
    """推荐候选：停滞 N 天以上 + 高意向阶段（需求确认/方案报价/谈判）。"""
    return services.recommend_customers(owner=owner, stage=stage, stagnant_days=stagnant_days)


def main() -> None:
    db.init_db()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()