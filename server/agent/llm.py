"""LLM 统一封装：多供应商 + 失败兜底 + 自动识别。

主供应商来自 .env 三个变量（LLM_API_KEY / LLM_BASE_URL / LLM_MODEL）；
兜底供应商来自 LLM_FALLBACK_PROVIDERS（JSON 数组，可选，见 .env.example）。
调用顺序：主 -> 兜底1 -> 兜底2 ...，全部失败才抛错，错误信息带各家失败原因。

另外两个"兜底"：
1. base_url 自动识别：模型名以 qwen/deepseek/glm 开头、而 base_url 还是默认 GLM
   地址时，自动换成对应厂商官方地址（治"百炼 Key + 忘改地址"这种配置错误）。
2. JSON 解析：容忍代码围栏（```json），解析失败重试 1 次（docs/01 D13 的兜底落点）。

节点只调 chat_json / chat_text，不碰 SDK——换模型、加供应商只改 settings/.env。
"""
import json
import logging

from openai import OpenAI

from agent import mock_llm
from settings import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT,
                      LLM_FALLBACK_PROVIDERS, LLM_MOCK, MODEL_BASE_URL_PRESETS,
                      DEFAULT_BASE_URL)

logger = logging.getLogger("salescopilot.llm")

# 每个 base_url 一个 client（连接复用）
_clients: dict[str, OpenAI] = {}


# ---------- 供应商解析 ----------

def _resolve_base_url(base_url: str, model: str) -> str:
    """模型前缀能识别供应商、而 base_url 还是默认值时，自动换对地址。
    显式改过的 base_url 一律尊重，不覆盖。"""
    if base_url != DEFAULT_BASE_URL:
        return base_url
    for prefix, url in MODEL_BASE_URL_PRESETS.items():
        if model.startswith(prefix):
            logger.info("按模型 %s 自动选用 base_url=%s", model, url)
            return url
    return base_url


def _providers() -> list[dict]:
    """主供应商 + 有 Key 的兜底供应商（按顺序尝试）。"""
    providers = [{
        "api_key": LLM_API_KEY,
        "base_url": _resolve_base_url(LLM_BASE_URL, LLM_MODEL),
        "model": LLM_MODEL,
    }]
    providers += [dict(p) for p in LLM_FALLBACK_PROVIDERS if p.get("api_key")]
    return providers


def _client_for(provider: dict) -> OpenAI:
    url = provider["base_url"]
    if url not in _clients:
        _clients[url] = OpenAI(api_key=provider["api_key"], base_url=url, timeout=LLM_TIMEOUT)
    return _clients[url]


def _attempt(provider: dict, system: str, user: str, temperature: float) -> str:
    client = _client_for(provider)
    resp = client.chat.completions.create(
        model=provider["model"],
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return resp.choices[0].message.content or ""


# ---------- 对外接口 ----------

def chat_text(system: str, user: str, temperature: float = 0.5) -> str:
    """按 主 -> 兜底 -> ... 顺序尝试；全部失败抛 RuntimeError（列出各家原因）。

    LLM_MOCK=1 时直接走规则桩（不联网、不需要 Key，见 agent/mock_llm.py）。
    """
    if LLM_MOCK:
        return mock_llm.respond(system, user)

    providers = _providers()
    if not any(p.get("api_key") for p in providers):
        raise RuntimeError(
            "没有可用的 LLM_API_KEY。请复制 server/.env.example 为 server/.env 并填入 Key；"
            "只想看链路演示的话，设置环境变量 LLM_MOCK=1 走离线桩模型。"
        )

    errors: list[str] = []
    for provider in providers:
        if not provider.get("api_key"):
            continue
        try:
            return _attempt(provider, system, user, temperature)
        except Exception as exc:  # 网络/鉴权/限流/5xx 都算，切下一个
            errors.append(f"{provider.get('model')} @ {provider.get('base_url')}: {type(exc).__name__}")
            logger.warning("LLM %s 调用失败，尝试下一个供应商：%s", provider.get("model"), exc)
    raise RuntimeError("所有 LLM 供应商均失败：\n" + "\n".join(errors))


def _parse_json(text: str) -> dict:
    """容忍模型把 JSON 包在 ```json 围栏里的情况。"""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`").strip()
        if t.startswith("json"):
            t = t[4:].strip()
    return json.loads(t)


def chat_json(system: str, user: str, temperature: float = 0.2) -> dict:
    """要求模型返回 JSON 对象；解析失败重试 1 次，再失败向上抛。"""
    text = chat_text(system, user, temperature)
    try:
        return _parse_json(text)
    except json.JSONDecodeError:
        logger.warning("JSON 解析失败，重试一次；原文前 120 字：%r", text[:120])
        text = chat_text(system, user, temperature)   # 重试 1 次
        try:
            return _parse_json(text)
        except json.JSONDecodeError:
            logger.error("JSON 重试仍失败；原文前 200 字：%r", text[:200])
            raise