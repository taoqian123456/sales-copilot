"""全局配置：从环境变量 / server/.env 读取。

所有模块都只 import 这里，不要各自 os.getenv——改一处、查一处、讲一处。
"""
import json
import os
import sys
from pathlib import Path

# 把 server/ 目录加进 sys.path。
# 入口文件（mcp_server/server.py、scripts/*.py 等）被直接 python xxx.py 执行时
# sys.path[0] 是脚本所在目录而不是 server/，这里统一兜底一次（幂等）。
SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

# dotenv：server/.env（不需要也能跑，Key 为空时冒烟脚本不受影响）
try:
    from dotenv import load_dotenv
    load_dotenv(SERVER_DIR / ".env")
except ImportError:  # 依赖未装完时模块也要能 import
    pass

# --- LLM 主供应商（OpenAI 兼容协议，GLM / DeepSeek / 百炼可选） ---
DEFAULT_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"   # 改默认地址时同步改这里

LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL)
LLM_MODEL: str = os.getenv("LLM_MODEL", "glm-4-flash")

# --- 离线演示模式 ---
# LLM_MOCK=1 时不调任何模型，改用 agent/mock_llm.py 的规则桩，
# 让没有 Key 的人也能走完「抽取 → 确认卡片 → 写库」。
LLM_MOCK: bool = os.getenv("LLM_MOCK", "").strip().lower() in ("1", "true", "yes", "on")

# --- 多租户 / 最小鉴权 ---
# X-Demo-Token -> owner 的映射。默认只有一个演示 token，保证 UI 开箱可用；
# 想演示多租户：DEMO_USERS={"alice-token":"alice","bob-token":"bob"}
_DEFAULT_USERS = {"demo-token": "demo"}
_users_raw = os.getenv("DEMO_USERS", "").strip()
DEMO_USERS: dict[str, str] = dict(_DEFAULT_USERS)
if _users_raw:
    try:
        _parsed = json.loads(_users_raw)
        if isinstance(_parsed, dict) and _parsed:
            DEMO_USERS = {str(k): str(v) for k, v in _parsed.items()}
    except ValueError:
        pass  # 配坏了就退回默认 token，服务不至于起不来

# --- 可观测性 ---
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json").strip().lower()   # json | text
APP_VERSION: str = os.getenv("APP_VERSION", "0.1.0")

# --- CORS（默认只放行本地前端，不再用 *）---
CORS_ORIGINS: list[str] = [
    o.strip() for o in os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000"
    ).split(",") if o.strip()
]

# --- 多供应商兜底 ---
LLM_TIMEOUT: float = 60.0
try:
    LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))
except ValueError:
    pass

# 兜底供应商列表（JSON），例：
# LLM_FALLBACK_PROVIDERS=[{"api_key":"sk-...","base_url":"https://dashscope.aliyuncs.com/compatible-mode/v1","model":"qwen-plus"}]
_FALLBACK_RAW = os.getenv("LLM_FALLBACK_PROVIDERS", "[]").strip()
LLM_FALLBACK_PROVIDERS: list[dict] = []
if _FALLBACK_RAW:
    try:
        parsed = json.loads(_FALLBACK_RAW)
        if isinstance(parsed, list):
            LLM_FALLBACK_PROVIDERS = [p for p in parsed if isinstance(p, dict)]
    except ValueError:
        pass  # 配坏了就只用主供应商，README 有格式说明

# 模型名前缀 -> 官方 OpenAI 兼容地址（base_url 自动识别用）
MODEL_BASE_URL_PRESETS: dict[str, str] = {
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "deepseek": "https://api.deepseek.com",
    "glm": DEFAULT_BASE_URL,
}

# --- 数据库 ---
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(SERVER_DIR / "data" / "crm.db")))
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)