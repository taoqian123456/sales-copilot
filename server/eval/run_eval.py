"""评估脚本（docs/01 D8 起边做边攒，D13 跑第一轮）。
两段：
- extract：拜访记录 -> 结构化抽取 -> 字段级准确率
- query：自然语言查询 -> 参数化工具参数 -> 参数准确率

口径：期望非空的字段，实际非空且规范化后相等算对；细节随 golden set 扩充收紧。
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # server/

from agent import llm  # noqa: E402
from agent.prompts import load_prompt  # noqa: E402
from agent.nodes import _to_amount  # noqa: E402

_WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 期望里不想严格比对的字段（相对日期依赖"今天"，评估时先跳过，D8 起固定注入日期）
SKIP_KEYS = {"next_date"}


def _load_items() -> list[dict]:
    path = Path(__file__).resolve().parent / "testset.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def extract_one(text: str) -> dict:
    today, weekday = date.today().isoformat(), _WEEKDAYS[date.today().weekday()]
    system = load_prompt("extract").format(today=today, weekday=weekday, extra="")
    return llm.chat_json(system, text)


def _norm(key: str, val):
    """抽取值规范化成可比口径。"""
    if key == "amount":
        return _to_amount(val)
    if key == "next_action":
        # 措辞容忍：去掉无关虚词/语助（期望与实际的"语义骨架"比对）。
        # 只去这组词，不做过度的同义归一 —— 换动词/丢时间约束照样判失败。
        return "".join(ch for ch in str(val) if ch not in "再个这那把了")
    return val


def _field_ok(key: str, exp_val, act_val) -> bool:
    if exp_val is None:
        # 期望 None -> 断言模型"不编造"：没承诺就绝不能给 next_action（反幻觉口径）
        return act_val is None or str(act_val).strip() == ""
    # 期望与实际**两侧**都归一化再比（此前只归一化实际值 -> 同义写法被误杀）
    exp_n = _norm(key, exp_val)
    act = _norm(key, act_val)
    return act is not None and (act == exp_n or str(act) == str(exp_n))


def _param_ok(exp_val, act) -> bool:
    """期望是允许值列表时：单个值 ∈ 列表，或列表的所有元素 ∈ 列表（并集语义）。"""
    if isinstance(exp_val, list):
        if isinstance(act, list):
            return bool(act) and all(a in exp_val for a in act)
        return act in exp_val
    return act == exp_val


def main() -> None:
    items = _load_items()

    # ---------- 抽取段 ----------
    extract_items = [i for i in items if i["type"] == "extract"]
    field_hit = field_total = pass_count = 0
    for item in extract_items:
        got = extract_one(item["text"])
        misses = []
        for key, exp_val in item["expect"].items():
            if key in SKIP_KEYS:
                continue
            field_total += 1
            if _field_ok(key, exp_val, got.get(key)):
                field_hit += 1
            else:
                misses.append(f"{key}: 期望{exp_val!r} 实际{got.get(key)!r}")
        whole_ok = not misses
        pass_count += whole_ok
        print(f"[{'PASS' if whole_ok else 'FAIL'}] {item['text'][:32]}..." +
              ("" if whole_ok else f"  -> {misses}"))
    acc = field_hit / field_total if field_total else 0.0
    print(f"\n抽取字段级准确率: {field_hit}/{field_total} = {acc:.1%}")
    print(f"抽取整条通过: {pass_count}/{len(extract_items)}")

    # ---------- 查询段 ----------
    query_items = [i for i in items if i["type"] == "query"]
    param_hit = param_total = q_pass = 0
    for item in query_items:
        got = llm.chat_json(load_prompt("query"), item["text"])
        misses = []
        for key, exp_val in item["expect_params"].items():
            param_total += 1
            act = got.get(key)
            ok = _param_ok(exp_val, act)
            if ok:
                param_hit += 1
            else:
                misses.append(f"{key}: 期望{exp_val!r} 实际{act!r}")
        whole_ok = not misses
        q_pass += whole_ok
        print(f"[{'PASS' if whole_ok else 'FAIL'}] 查询: {item['text'][:32]}..." +
              ("" if whole_ok else f"  -> {misses}"))
    qacc = param_hit / param_total if param_total else 0.0
    print(f"\n查询参数准确率: {param_hit}/{param_total} = {qacc:.1%}")
    print(f"查询整条通过: {q_pass}/{len(query_items)}")
    print("\n（提示：D8 起把翻车的样本加进 testset.jsonl，这里就是你的迭代闭环）")


if __name__ == "__main__":
    main()