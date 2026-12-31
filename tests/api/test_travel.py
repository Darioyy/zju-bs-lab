from uuid import uuid4

import pytest

from test_attachments import PNG, upload

TRIP = dict(origin="杭州", destination="上海", start_at="2027-01-01T23:55", end_at="2027-01-02T00:05",
            purpose="现场验收", companions="王工", transport="高铁", budget="1200.30")


def create(c, **changes):
    return c.post("/api/requests", json={"type": "travel", "title": "出差", "client_key": str(uuid4()),
                                        "travel": {**TRIP, **changes}})


def action(c, d, name, **extra):
    r = c.post(f"/api/requests/{d['id']}/{name}", json={"version": d["version"], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_travel_flow(client):
    c = client("chenjie")
    r = create(c)
    assert r.status_code == 201, r.text
    path = "/api/requests/" + str(r.json()["id"])
    draft = c.get(path).json()
    assert draft["travel"]["days"] == 2 and draft["travel"]["budget"] == "1200.30"
    edit = {"version": draft["version"], "title": "跨年出差",
            "travel": {**TRIP, "start_at": "2026-12-31T23:55"}}
    assert c.put(path, json={**edit, "expense": {"reason": "x", "items": [
        dict(category="meal", purpose="餐费", amount=2, incurred_on="2026-12-31")]}}).status_code == 422
    assert c.put(path, json=edit).json()["travel"]["days"] == 3
    pending = action(c, upload(c, path).json(), "submit")
    assert [s["approver_name"] for s in pending["steps"]] == ["张伟", "王芳"]
    assert client("wangfang").post(path + "/approve", json={"version": pending["version"]}).status_code == 403
    second = action(client("zhangwei"), pending, "approve")
    done = action(client("wangfang"), second, "approve")
    assert done["status"] == "approved" and len(done["approvals"]) == 2
    assert done["travel"]["destination"] == "上海" and done["travel"]["origin"] == "杭州"
    assert done["attachments"] == pending["attachments"]


@pytest.mark.parametrize("final", ["withdraw", "reject"])
def test_copy_travel(client, db, final):
    c = client("chenjie")
    path = "/api/requests/" + str(create(c, budget=0, end_at=TRIP["start_at"]).json()["id"])
    pending = action(c, upload(c, path).json(), "submit")
    assert pending["travel"]["days"] == 1
    original = action(c if final == "withdraw" else client("zhangwei"), pending, final,
                      **({"comment": "调整"} if final == "reject" else {}))
    copy = action(c, original, "reopen")
    assert copy["source_request_id"] == original["id"] and copy["travel"] == original["travel"]
    assert action(c, original, "reopen")["attachments"] == copy["attachments"]
    fid = copy["attachments"][0]["id"]
    old = original["attachments"][0]["id"]
    assert fid != old
    new = f"/api/requests/{copy['id']}"
    assert c.get(f"{new}/attachments/{fid}/preview").content == PNG
    assert client("zhangwei").get(f"{new}/attachments/{fid}/download").status_code == 403
    assert c.delete(f"{new}?version={copy['version']}").status_code == 204
    assert not db.execute("SELECT id FROM attachments WHERE id=%s", (fid,)).fetchone()
    assert c.get(f"{path}/attachments/{old}/download").content == PNG
    assert c.get(path).json()["status"] == original["status"]


def test_bad_travel(client):
    c = client("chenjie")
    for key, value in [("budget", "-0.01"), ("budget", "0.001"), ("end_at", "2027-01-01T23:54"),
                       ("start_at", "2027-02-30T08:30"), ("start_at", "2027-01-01T08:30Z"),
                       ("start_at", "2027-01-01"), ("destination", " "), ("transport", ""),
                       ("purpose", ""), ("days", 9)]:
        r = create(c, **{key: value})
        assert r.status_code == 422 and ["body", "travel", key] in [e["loc"] for e in r.json()["detail"]]
