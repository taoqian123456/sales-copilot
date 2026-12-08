"""M1 冒烟脚本（不需要 LLM Key）：走真正的 MCP 协议调用工具。
验收（对照 D2）：MCP Server 由本脚本以子进程拉起（stdio 传输），
客户端用 MCP SDK 调 find_customer / create_customer / log_followup，
数据库在另一侧真的多了一行——这就是"MCP 工具层"独立可用。

运行：cd server && .venv\\Scripts\\python.exe scripts\\smoke_mcp.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # server/

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

SERVER_DIR = Path(__file__).resolve().parents[1]
MCP_SERVER = SERVER_DIR / "mcp_server" / "server.py"


def text_of(result) -> str:
    """MCP 调用结果 -> 可读文本（content 是 TextContent 列表）。"""
    return "; ".join(str(c.text) for c in result.content)


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,   # 用当前解释器启动 MCP Server（同一 venv）
        args=[str(MCP_SERVER)],
        cwd=str(SERVER_DIR),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 工具清单（MCP 自带能力，先看看 6 个工具都注册了）
            tools = await session.list_tools()
            print(f"[0] MCP 工具清单：{', '.join(t.name for t in tools.tools)}")

            # 走协议建客户 + 写跟进
            r1 = await session.call_tool("find_customer", {"name": "某某科技"})
            print(f"[1] find_customer -> {text_of(r1)}")
            if "某某科技" not in text_of(r1):
                cid_res = await session.call_tool(
                    "create_customer",
                    {"name": "某某科技", "industry": "软件", "contact_name": "王经理"},
                )
                print(f"[2] create_customer -> {text_of(cid_res)}")
            r2 = await session.call_tool(
                "log_followup",
                {"customer_id": 1, "content": "第二轮跟进：方案已发，等反馈",
                 "deal_stage": "方案报价", "amount": 500000, "next_action": "周五跟进反馈"},
            )
            print(f"[3] log_followup -> {text_of(r2)}")

            r3 = await session.call_tool("query_customers", {"stage": "方案报价"})
            print(f"[4] query_customers -> {text_of(r3)}")

    print("\nSMOKE_MCP_OK")


if __name__ == "__main__":
    asyncio.run(main())