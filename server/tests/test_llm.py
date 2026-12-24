"""多供应商兜底单元测试：不依赖真实 Key、不打真实网络。"""
import pytest

from agent import llm as llm_module


def test_fallback_chain_in_order(monkeypatch):
    """主供应商挂了 -> 依次尝试兜底 -> 返回第一个成功的。

    注意：必须显式关掉 LLM_MOCK。CI 里 LLM_MOCK=1 会让 chat_text 直接走桩、
    根本不进入供应商循环 —— 这条测试会变成"测了个空气"。
    """
    monkeypatch.setattr(llm_module, "LLM_MOCK", False)
    calls: list[str] = []

    def fake_attempt(provider, system, user, temperature):
        calls.append(provider["model"])
        if provider["model"] == "bad-a":
            raise TimeoutError("timeout")
        if provider["model"] == "bad-b":
            raise ConnectionError("conn")
        return provider["model"] + "-ok"

    monkeypatch.setattr(llm_module, "_attempt", fake_attempt)
    monkeypatch.setattr(llm_module, "_providers", lambda: [
        {"model": "bad-a", "base_url": "u1", "api_key": "k1"},
        {"model": "bad-b", "base_url": "u2", "api_key": "k2"},
        {"model": "good-c", "base_url": "u3", "api_key": "k3"},
    ])
    assert llm_module.chat_text("sys", "user") == "good-c-ok"
    assert calls == ["bad-a", "bad-b", "good-c"]


def test_all_fail_raises_with_reasons(monkeypatch):
    monkeypatch.setattr(llm_module, "LLM_MOCK", False)   # 同理：mock 模式会短路掉整个降级链

    def fake_attempt(provider, system, user, temperature):
        raise ValueError("boom")

    monkeypatch.setattr(llm_module, "_attempt", fake_attempt)
    monkeypatch.setattr(llm_module, "_providers", lambda: [
        {"model": "m1", "base_url": "u1", "api_key": "k1"},
        {"model": "m2", "base_url": "u2", "api_key": "k2"},
    ])
    with pytest.raises(RuntimeError) as exc:
        llm_module.chat_text("sys", "user")
    assert "m1" in str(exc.value) and "m2" in str(exc.value)


def test_json_retry_once_then_ok(monkeypatch):
    """第一次非法 JSON -> 重试一次 -> 成功。"""
    responses = iter(["not json at all", '{"ok": 1}'])
    monkeypatch.setattr(llm_module, "chat_text", lambda s, u, t=0.5: next(responses))
    assert llm_module.chat_json("sys", "user") == {"ok": 1}


def test_parse_json_accepts_code_fence():
    assert llm_module._parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm_module._parse_json('{"a": 1}') == {"a": 1}


def test_auto_base_url_for_qwen_prefix():
    """模型 qwen-* 而 base_url 没改（还是 GLM 默认）-> 自动换成百炼地址。"""
    url = llm_module._resolve_base_url("https://open.bigmodel.cn/api/paas/v4", "qwen-plus")
    assert "dashscope" in url
    # 显式配置过的地址不覆盖
    assert llm_module._resolve_base_url("https://custom.example/v1", "qwen-plus") == "https://custom.example/v1"
    # glm 模型 + 默认地址 -> 原样
    assert llm_module._resolve_base_url("https://open.bigmodel.cn/api/paas/v4", "glm-4-flash") == \
        "https://open.bigmodel.cn/api/paas/v4"