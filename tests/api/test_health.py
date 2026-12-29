"""健康检查接口。"""

import psycopg


def test_health_ok_without_login(client):
    r = client().get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_health_reports_database_down(client, monkeypatch):
    from app.routers import health

    def broken(*args, **kwargs):
        raise psycopg.OperationalError("数据库停了")

    monkeypatch.setattr(health.pool, "connection", broken)
    r = client().get("/api/health")
    assert r.status_code == 503
    assert r.json() == {"status": "db_unavailable"}
