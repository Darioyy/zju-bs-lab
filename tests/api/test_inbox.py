"""收件人由冻结节点决定，通知和流转同事务。"""

from test_travel import action

URL = "/api/notifications"


def messages(c, rid):
    r = c.get(URL)
    assert r.status_code == 200, r.text
    return [n for n in r.json()["items"] if n["request_id"] == rid]


def test_step_and_result_notifications(client):
    owner, manager, finance = map(client, ("chenjie", "zhangwei", "wangfang"))
    draft = owner.get("/api/requests/6").json()
    pending = action(owner, draft, "submit")
    assert owner.post("/api/requests/6/submit", json={"version": 1}).status_code == 409
    first, = messages(manager, 6)
    assert first["kind"] == "todo" and first["active"] and not messages(finance, 6)
    second = action(manager, pending, "approve")
    assert not messages(manager, 6)[0]["active"]
    assert not messages(owner, 6)
    next_task, = messages(finance, 6)
    assert next_task["step"] == 2 and next_task["active"]
    action(finance, second, "approve")
    assert finance.post("/api/requests/6/approve", json={"version": second["version"]}).status_code == 409
    result, = messages(owner, 6)
    assert result["kind"] == "approved" and result["title"] == draft["title"]


def test_cancel_reject_and_copy(client):
    owner, manager, finance = map(client, ("chenjie", "zhangwei", "wangfang"))
    cancelled = action(owner, owner.get("/api/requests/2").json(), "withdraw")
    for c in (owner, manager, finance):
        assert messages(c, 2)[0]["kind"] == "withdrawn"
        assert c.get("/api/requests/2").status_code == 200
    assert not any(n["active"] for n in messages(finance, 2))
    assert not finance.get("/api/requests/todo").json()
    assert finance.post("/api/requests/2/approve", json={"version": 3}).status_code == 409
    copy = action(owner, cancelled, "reopen")
    pending = action(owner, copy, "submit")
    action(manager, pending, "reject", comment="补票据")
    assert messages(owner, copy["id"])[0]["kind"] == "rejected"
    assert not messages(finance, copy["id"])


def test_inbox_isolation_and_read(client):
    manager = client("zhangwei")
    first = manager.get(URL + "?size=1").json()
    assert first["total"] == 2 and first["unread"] == 1 and len(first["items"]) == 1
    assert manager.get(URL + "?size=1&page=2").json()["items"][0]["request_id"] == 2
    assert manager.get(URL + "?size=1&page=3").json()["items"] == []
    notice, = messages(manager, 1)
    path = f"{URL}/{notice['id']}/read"
    for c in (client("admin"), client("chenjie"), client("lina")):
        assert not messages(c, 1)
        assert c.post(path).status_code == 404
        assert c.get(URL + "?recipient_id=2").status_code == 422
    assert client().get(URL).status_code == 401
    assert client().post(path).status_code == 401
    assert manager.get(URL + "/count").json() == {"count": 1}
    assert manager.post(path).status_code == 204
    timestamp = messages(manager, 1)[0]["read_at"]
    assert timestamp and manager.post(path).status_code == 204
    assert messages(manager, 1)[0]["read_at"] == timestamp
    assert manager.get(URL + "/count").json() == {"count": 0}
    assert not manager.get(URL + "?unread=true").json()["items"]


def test_notification_failure_rolls_back(client, db):
    manager = client("zhangwei")
    db.execute("ALTER TABLE notifications ADD CONSTRAINT test_block CHECK (request_id <> 1) NOT VALID")
    try:
        assert manager.post("/api/requests/1/approve", json={"version": 2}).status_code == 422
        detail = manager.get("/api/requests/1").json()
        assert detail["status"] == "pending" and not detail["approvals"]
    finally:
        db.execute("ALTER TABLE notifications DROP CONSTRAINT test_block")
