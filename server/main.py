"""FastAPI 入口。

- /api/chat /api/confirm：后端侧的对话验证入口（M4 之前不依赖前端）；
- /api/today-tasks /api/scan-stagnant：面板与提醒链路的 REST 端点（docs/04 系统服务）。
- /copilotkit/*：M4 接 CopilotKit 前端时实现（当前返回 501，README 已注明）。
"""
import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# 直接 `python main.py` 或任意 cwd 启动时也能 import（settings.py 有同样兜底）
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import Depends, FastAPI, Header, HTTPException, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402
from langchain_core.messages import HumanMessage  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from crm import db, services  # noqa: E402
from agent.graph import graph, resume  # noqa: E402
from copilotkit_runtime import install_copilotkit_runtime  # noqa: E402
from observability import new_request_id, now, request_id_var, setup_logging  # noqa: E402
from settings import APP_VERSION, CORS_ORIGINS, DEMO_USERS, LLM_MOCK  # noqa: E402

setup_logging()
logger = logging.getLogger("salescopilot.http")


def current_owner(x_demo_token: str | None = Header(default=None)) -> str:
    """最小鉴权：`X-Demo-Token` -> 销售（owner）。

    token 与 owner 的映射来自 `DEMO_USERS`（settings.py，默认 {"demo-token": "demo"}）。
    真实系统应换成登录态/JWT，这里只是把"谁的数据"从写死的 demo 变成可验证的输入。
    """
    owner = DEMO_USERS.get(x_demo_token or "")
    if not owner:
        raise HTTPException(status_code=401, detail="缺少或无效的 X-Demo-Token")
    return owner


def _ensure_thread_owner(thread_id: str, owner: str) -> None:
    """会话归属校验：拿别人的 thread_id 继续聊/确认 -> 403。"""
    values = (graph.get_state({"configurable": {"thread_id": thread_id}}).values or {})
    state_owner = values.get("owner")
    if state_owner and state_owner != owner:
        raise HTTPException(status_code=403, detail="该会话属于其他用户")


class ChatRequest(BaseModel):
    """/api/chat 请求体：注意 FastAPI 里简单类型参数默认是 query 参数，
    要接收 JSON body 必须用 Pydantic 模型（实测踩过的坑，见 README 踩坑记录）。"""
    message: str


class ConfirmRequest(BaseModel):
    """/api/confirm 请求体 = 前端 respond() 的内容。"""
    confirmed: bool
    draft: dict | None = None
    reason: str | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()  # 幂等建表
    yield


app = FastAPI(title="SalesCopilot", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,   # 默认只放行本地前端；不再用 "*"
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """request_id 贯穿：响应头回传 + 日志自动带上 + 记录耗时。

    不 reset ContextVar：ASGI 每个请求在独立上下文里执行，reset 反而会让
    SSE 流式响应（在中间件返回后才继续产出）丢掉 request_id。
    """
    rid = request.headers.get("X-Request-ID") or new_request_id()
    request_id_var.set(rid)
    started = now()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("http_error", extra={
            "method": request.method, "path": request.url.path,
            "status": 500, "duration_ms": round((now() - started) * 1000, 1),
        })
        raise
    response.headers["X-Request-ID"] = rid
    logger.info("http_request", extra={
        "method": request.method, "path": request.url.path,
        "status": response.status_code, "duration_ms": round((now() - started) * 1000, 1),
    })
    return response


@app.get("/health")
def health() -> JSONResponse:
    """健康检查：DB 可达 + 当前模式（mock/real）+ 版本。

    列表/编排器可以直接用它做存活探针：DB 出错返回 503。
    """
    db_ok = True
    try:
        db._fetch_one("SELECT 1 AS ok")
    except Exception:
        logger.exception("health_db_check_failed")
        db_ok = False

    payload = {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "mode": "mock" if LLM_MOCK else "real",
        "version": APP_VERSION,
    }
    return JSONResponse(payload, status_code=200 if db_ok else 503)


# CopilotKit 自托管 remote runtime（GraphQL v1，npm 1.89 契约；见 copilotkit_runtime.py）
install_copilotkit_runtime(app)


# ---------- 面板/提醒（系统服务，绕过 Agent 层；全部按 token 对应的 owner 过滤） ----------

@app.get("/api/today-tasks")
def today_tasks(owner: str = Depends(current_owner)) -> list:
    return services.list_today_tasks(owner)


@app.get("/api/scan-stagnant")
def scan_stagnant(days: int = 7, owner: str = Depends(current_owner)) -> list:
    return services.scan_stagnant(days=days, owner=owner)


@app.get("/api/reminders")
def reminders(owner: str = Depends(current_owner)) -> list:
    """主动提醒：停滞客户 + 到期/逾期任务（演示期按需计算，D17 换定时推送）。"""
    return services.build_reminders(owner)


@app.get("/api/customers/{customer_id}")
def customer_detail(customer_id: int, owner: str = Depends(current_owner)) -> dict:
    """客户详情（时间线）。别人的客户 -> 403，不存在 -> 404。"""
    try:
        timeline = services.get_customer_timeline(customer_id, owner=owner)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if timeline is None:
        raise HTTPException(status_code=404, detail="客户不存在")
    return timeline


# ---------- 对话验证入口（M4 前端接入前的临时通道） ----------

@app.post("/api/chat")
def chat(thread_id: str, req: ChatRequest, owner: str = Depends(current_owner)) -> dict:
    """发一条用户消息进状态机。若走到 confirm 中断，返回 awaiting_confirm。
    之后用 /api/confirm 恢复。thread_id 贯穿一次"拜访记录 -> 确认 -> 入库"的完整会话。

    owner 来自 X-Demo-Token，随消息写进图状态：后续查询/写库/提醒都按它过滤。
    """
    _ensure_thread_owner(thread_id, owner)
    logger.info("chat_request", extra={"thread_id": thread_id, "owner": owner})
    result = graph.invoke(
        {"messages": [HumanMessage(content=req.message)], "owner": owner},
        config={"configurable": {"thread_id": thread_id}},
    )
    if "__interrupt__" in result:  # LangGraph 中断：等人工确认
        interrupts = result["__interrupt__"]
        logger.info("chat_interrupt", extra={"thread_id": thread_id, "owner": owner, "node": "confirm"})
        return {
            "status": "awaiting_confirm",
            "interrupt": interrupts[0].value if interrupts else None,
            "reply": None,
        }
    msgs = result.get("messages") or []
    return {"status": "done", "reply": msgs[-1].content if msgs else "", "interrupt": None}


@app.post("/api/confirm")
def confirm(thread_id: str, req: ConfirmRequest, owner: str = Depends(current_owner)) -> dict:
    """确认/驳回。body 即前端 respond() 的内容：
    {"confirmed": true, "draft": {…}} 或 {"confirmed": false, "reason": "…"}。
    只允许会话所属人确认，避免"拿到 thread_id 就能替别人入库"。
    """
    _ensure_thread_owner(thread_id, owner)
    logger.info("confirm_request", extra={
        "thread_id": thread_id, "owner": owner,
        "status": "confirmed" if req.confirmed else "rejected",
    })
    result = resume(thread_id, req.model_dump(exclude_none=True))
    if "__interrupt__" in result:
        return {"status": "awaiting_confirm", "interrupt": result["__interrupt__"][0].value}
    msgs = result.get("messages") or []
    return {"status": "done", "reply": msgs[-1].content if msgs else ""}


# ---------- 流式对话（M4 前端接入前的接口形状） ----------

def _sse(event: str, data) -> str:
    """SSE 事件帧：event: <名>\ndata: <json>\n\n（data 带中文，需 ensure_ascii=False）"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat-stream")
async def chat_stream(thread_id: str, req: ChatRequest, owner: str = Depends(current_owner)):
    """SSE 流式对话。事件序列：
    - event: node      -> {"node": "<当前节点名>"}（前端可显示"正在抽取…"）
    - event: interrupt -> 确认卡片载荷（与 /api/chat 的 interrupt 同构）
    - event: done      -> {"reply": "最终回复"}（无中断时）
    与 /api/chat 同享 thread_id 与图实例，二选一使用即可。
    """
    _ensure_thread_owner(thread_id, owner)
    config = {"configurable": {"thread_id": thread_id}}
    logger.info("chat_stream_request", extra={"thread_id": thread_id, "owner": owner})

    async def gen():
        async for update in graph.astream(
            {"messages": [HumanMessage(content=req.message)], "owner": owner},
            config=config,
            stream_mode="updates",
        ):
            if not update:
                continue
            if "__interrupt__" in update:   # 新版 LangGraph：中断作为 __interrupt__ 节点出现在流里
                interrupts = update["__interrupt__"]
                logger.info("graph_interrupt", extra={"thread_id": thread_id, "owner": owner})
                if interrupts:
                    yield _sse("interrupt", interrupts[0].value)
                return
            node_name = next(iter(update))
            logger.info("graph_node", extra={"thread_id": thread_id, "node": node_name})
            yield _sse("node", {"node": node_name})
        state = graph.get_state(config)
        msgs = state.values.get("messages") or []
        yield _sse("done", {"reply": msgs[-1].content if msgs else ""})

    return StreamingResponse(gen(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)