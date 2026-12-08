"""可观测性：/health 契约、request_id 贯穿、503 降级。"""
from fastapi.testclient import TestClient

import main as main_module
from crm import db


def test_health_reports_db_and_mode():
    with TestClient(main_module.app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["db"] == "ok"
        assert body["mode"] in ("mock", "real")
        assert body["version"]


def test_health_degrades_to_503(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(db, "_fetch_one", boom)
    with TestClient(main_module.app) as client:
        r = client.get("/health")
        assert r.status_code == 503
        assert r.json()["db"] == "error"


def test_request_id_is_echoed_and_generated():
    with TestClient(main_module.app) as client:
        # 不传 -> 服务端生成
        r1 = client.get("/health")
        rid = r1.headers.get("X-Request-ID")
        assert rid and len(rid) == 12

        # 传了 -> 原样回传（便于前端/网关串联日志）
        r2 = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
        assert r2.headers.get("X-Request-ID") == "trace-abc-123"