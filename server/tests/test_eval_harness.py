"""评估脚本自检：桩 LLM 全对时 run_eval 应打出 100% 字段级准确率。
验证的是"testset 解析 + 逐字段比对 + 统计"这条评估管线本身可用；
真实模型进场后，这个测试自然失败——那正是评估开始发挥作用的信号。
"""
import json
from pathlib import Path

from agent import llm as llm_module
import eval.run_eval as run_eval


def test_eval_harness_scores_100(monkeypatch, capsys):
    testset_path = Path(__file__).resolve().parents[1] / "eval" / "testset.jsonl"
    items = [json.loads(line) for line in
             testset_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    answer_by_text = {}
    for i in items:
        if i["type"] == "extract":
            answer_by_text[i["text"]] = i["expect"]
        elif i["type"] == "query":
            answer_by_text[i["text"]] = i["expect_params"]
    assert len(answer_by_text) >= 8, "testset 至少要有 extract + query 样本"

    def fake_chat_json(system, user, temperature=0.2):
        ans = dict(answer_by_text.get(user, {}))
        if isinstance(ans.get("stage"), list):
            ans["stage"] = ans["stage"][0]   # 模型按 prompt 只会返回单个 stage，桩要模拟这一点
        return ans

    monkeypatch.setattr(llm_module, "chat_json", fake_chat_json)
    run_eval.main()
    out = capsys.readouterr().out
    # 抽取字段准确率 + 查询参数准确率 两个 100.0%
    assert out.count("100.0%") >= 2