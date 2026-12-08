"""最小 HITL spike（docs/01 D4晚项）：不依赖真实 LLM 的整图验证。

做法：把 agent.llm.chat_json / chat_text 替换成脚本内的桩（stub），
驱动 LangGraph 状态机把 5 条路径全部走完：
  t1 新客户完整录入：router -> extract -> check -> confirm(interrupt) -> resume -> 写库+建任务
  t2 缺字段追问：extract -> clarify(提问) -> 用户回答 -> merge -> confirm -> 写库
  t3 驳回重抽：确认卡片驳回 x2 -> extract 重抽 -> 第三次确认 -> 写库
  t4 多次驳回放弃：驳回 x3 -> abort（不写库）
  t5 查询推荐：query -> query_agent -> recommend -> 话术回复

桩验证的是"状态机/中断/恢复/工具层"的装配对不对；
真实模型只影响字段抽取质量（那是 eval/run_eval.py 的职责，M3 打磨）。

运行：cd server && .venv\\Scripts\\python.exe scripts\\test_graph_hitl.py
"""
import os
import sys
from pathlib import Path

# --- 用独立临时库，绝不污染演示库 ---
_TEST_DB = Path(__file__).resolve().parents[1] / "data" / "hitl_test.db"
if _TEST_DB.exists():
    _TEST_DB.unlink()
os.environ["DATABASE_PATH"] = str(_TEST_DB)   # 必须在 import settings 之前设置

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # server/

from langchain_core.messages import HumanMessage  # noqa: E402

from crm import db, services  # noqa: E402
from agent import llm  # noqa: E402
from agent.graph import graph, resume  # noqa: E402

db.init_db()  # 独立临时库同样要建表

# ---------------- 桩：按 Prompt 特征返回预设结果 ----------------
# STUB 是可变字典：每个场景先改它再发消息，模拟"模型这次抽出了什么"。
STUB = {
    "customer_name": "某某科技", "contact_name": "王经理", "contact_role": "采购",
    "industry": "软件", "scale": None, "needs": None, "intent": "对方案感兴趣",
    "deal_stage": "方案报价", "amount": 500000, "next_action": "周五前给报价", "next_date": None,
}


def fake_chat_json(system: str, user: str, temperature: float = 0.2) -> dict:
    if "意图分类器" in system:                      # router.md（桩的启发式，真实模型更强）
        if "哪些" in user or "推荐" in user:
            return {"intent": "query"}
        if any(k in user for k in ("见", "聊", "拜访", "电话", "想了解", "沟通", "谈了")):
            return {"intent": "log_record"}
        return {"intent": "chat"}
    if "结构化抽取器" in system:                    # extract.md
        return dict(STUB)
    if "草稿" in system:                            # merge.md：桩固定补"意向阶段"
        return {"deal_stage": "需求确认"}
    if "查询参数转换器" in system:                  # query.md
        return {"stage": "方案报价"}
    if "销售教练" in system:                        # recommend.md
        return {"recommendations": [
            {"customer_id": 1, "name": "某某科技", "reason": "方案报价阶段待跟进",
             "script": "王经理您好，报价单已发您，方便约个时间过一遍吗？"},
        ]}
    return {}


def fake_chat_text(system: str, user: str, temperature: float = 0.5) -> str:
    if "销售助理" in system:                        # clarify.md
        return "好的，请问对方现在处在哪个阶段：初步了解、确认需求，还是在比价？"
    return "收到。"


llm.chat_json = fake_chat_json
llm.chat_text = fake_chat_text

# ---------------- 小工具 + 断言 ----------------
PASS = FAIL = 0


def check(cond: bool, label: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {label}")
    else:
        FAIL += 1
        print(f"  [FAIL] {label}")


def send(thread_id: str, message: str) -> dict:
    return graph.invoke({"messages": [HumanMessage(content=message)]},
                        config={"configurable": {"thread_id": thread_id}})


def last_text(result: dict) -> str:
    msgs = result.get("messages") or []
    return msgs[-1].content if msgs else ""


def interrupt_value(result: dict) -> dict:
    return result["__interrupt__"][0].value


# ---------------- t1 新客户完整录入 ----------------
print("== t1: 新客户完整录入 ==")
r = send("t1", "今天见了某某科技的王经理，预算50万左右，对方案感兴趣")
iv = interrupt_value(r)
check(iv["type"] == "confirm_customer_draft", "confirm 中断携带卡片类型")
check(iv["is_new"] is True, "is_new=True（新客户）")
r2 = resume("t1", {"confirmed": True})          # 注意：不用重发 draft，checkpoint 里有
check("已记录" in last_text(r2), "确认后回执包含'已记录'")
check(services.find_customer("某某科技"), "客户已写入")

# ---------------- t2 缺字段追问 ----------------
print("== t2: 缺字段 -> 追问 -> 合并 -> 确认 ==")
STUB.update(customer_name="蓝海数据", contact_name="张工",
            deal_stage=None, next_action=None)   # 模型没抽出阶段 -> 应触发追问
r = send("t2", "见了蓝海数据的张工聊了下")
check("__interrupt__" not in r and "阶段" in last_text(r), "clarify 先提问而不是直接出卡片")
r = send("t2", "他们现在应该是在确认需求阶段")
iv = interrupt_value(r)
check(iv["draft"]["deal_stage"] == "需求确认", "merge 只补了缺失字段(阶段)")
r2 = resume("t2", {"confirmed": True})
check("已记录" in last_text(r2) and services.find_customer("蓝海数据"), "追问-合并-写库闭环")

# ---------------- t3 驳回 -> 重抽 -> 再确认 ----------------
print("== t3: 驳回重抽（2 次后成功）==")
STUB.update(customer_name="云杉科技", contact_name="李总",
            deal_stage="方案报价", next_action="下周拜访")
r = send("t3", "今天见了云杉科技的李总，报价方案他们想再看下")
check("__interrupt__" in r, "第一次确认卡片")
r = resume("t3", {"confirmed": False, "reason": "客户名少写了'有限公司'"})
iv = interrupt_value(r)
check(iv["type"] == "confirm_customer_draft", "驳回后重抽再次出卡片")
r = resume("t3", {"confirmed": False, "reason": "再核对一下预算"})
iv = interrupt_value(r)
check(iv["type"] == "confirm_customer_draft", "第二次驳回后重抽再次出卡片")
r = resume("t3", {"confirmed": True})
check("已记录" in last_text(r), "第三次确认后写库")
check(services.find_customer("云杉科技"), "云杉科技已入库")

# ---------------- t4 多次驳回 -> 放弃 ----------------
print("== t4: 驳回 x3 -> 放弃（不写库）==")
STUB.update(customer_name="磐石制造", contact_name="赵老师", deal_stage="需求确认")
r = send("t4", "磐石制造的赵老师想了解下培训方案")
for i in range(3):
    r = resume("t4", {"confirmed": False, "reason": f"测试驳回#{i+1}"})
check("放弃" in last_text(r), "三次驳回后走 abort")
check(not services.find_customer("磐石制造"), "abort 未写库")

# ---------------- t5 查询 -> 推荐 ----------------
print("== t5: 查询推荐 ==")
r = send("t5", "最近有哪些高意向客户没跟进？")
check("为你找到" in last_text(r) and "建议：" in last_text(r), "推荐列表 + 跟进建议回复")

# ---------------- 收尾统计 ----------------
all_customers = services.query_customers()
check(len(all_customers) == 3, f"客户总数 = 3（实际 {len(all_customers)}）")

print(f"\n== 结果: {PASS} PASS / {FAIL} FAIL ==")
sys.exit(0 if FAIL == 0 else 1)