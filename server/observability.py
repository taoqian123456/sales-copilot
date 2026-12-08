"""可观测性基础设施：结构化日志 + request_id 贯穿。

目标（FDE 现场最常被问的）：一次对话出问题，能不能用 request_id / thread_id
在日志里把「哪个请求、哪个会话、哪个节点、耗时多少、为什么失败」串起来。

用法：main.py 启动时调 `setup_logging()`；中间件把 request_id 放进 ContextVar，
所有 logger 自动带上；业务日志用 `logger.info("...", extra={"thread_id": ...})`。
"""
import json
import logging
import time
import uuid
from contextvars import ContextVar

from settings import LOG_FORMAT, LOG_LEVEL

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    """给每条日志补上 request_id（没有中间件时是 '-'）。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """一行一个 JSON：方便被 Loki / ELK / CloudWatch 直接采集。"""

    _EXTRA = ("request_id", "thread_id", "owner", "node", "status", "method", "path",
              "duration_ms", "provider", "mode")

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in self._EXTRA:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(level: str = LOG_LEVEL, fmt: str = LOG_FORMAT) -> None:
    """初始化根 logger。LOG_FORMAT=json（默认）或 text（本地调试更顺眼）。"""
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    if fmt == "text":
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-5s [%(request_id)s] %(name)s: %(message)s"
        ))
    else:
        handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))


def new_request_id() -> str:
    return uuid.uuid4().hex[:12]


def now() -> float:
    return time.perf_counter()