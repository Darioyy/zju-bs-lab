"""自定义模板发布、部门范围、表单校验和版本快照。"""

from uuid import uuid4

from test_attachments import PNG, upload
from test_travel import action

ADMIN = "/api/admin/templates"
FIELDS = [
    dict(key="doc", label="文件名", kind="text", required=True, limit=10),
    dict(key="seal", label="印章", kind="choice", options=["公章", "合同章"], required=True),
    dict(key="why", label="用途", kind="textarea", required_if=dict(key="seal", equals="合同章")),
    dict(key="cost", label="金额", kind="number"),
    dict(key="day", label="日期", kind="date"),
    dict(key="proof", label="原件", kind="file"),
]
NODES = [dict(name="部门核对", rule="manager"), dict(name="签章", rule="user", user_id=7)]
BASE = dict(name="用章", description="合同用印", department_id=1, fields=FIELDS, nodes=NODES)
VALUES = dict(doc="采购合同", seal="合同章", why="采购", cost="0.10", day="2027-01-02")


def publish(admin, **changes):
    r = admin.post(ADMIN, json={**BASE, **changes})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def create(c, tid, values=VALUES, revision=1):
    return c.post("/api/requests", json=dict(type="custom", client_key=str(uuid4()), title="合同审批",
                  custom=dict(template_id=tid, revision=revision, values=values)))


def draft(c, tid, **changes):
    r = create(c, tid, **changes)
    assert r.status_code == 201, r.text
    return "/api/requests/" + str(r.json()["id"])


def test_publish_rules(client):
    admin = client("admin")
    assert client("chenjie").post(ADMIN, json=BASE).status_code == 403
    for change in [
        dict(fields=FIELDS + [FIELDS[0]]), dict(fields=FIELDS[::-1]),
        dict(fields=FIELDS[:2] + [dict(FIELDS[2], required_if=dict(key="seal", equals="未知"))]),
        dict(fields=[dict(FIELDS[1], options=["公章", " 公章 "])]),
        dict(nodes=NODES[:1]), dict(nodes=NODES * 2), dict(department_id=99),
        dict(nodes=[NODES[0], dict(NODES[1], user_id=1)]),
        dict(nodes=[NODES[0], dict(NODES[1], user_id=999)]),
        dict(nodes=[dict(NODES[0], user_id=2), NODES[1]]),
        dict(nodes=[NODES[0], dict(NODES[1], user_id=2)]),
        dict(nodes=[dict(NODES[0], next=1), NODES[1]]),
    ]:
        r = admin.post(ADMIN, json={**BASE, **change})
        assert r.status_code == 422, (change, r.text)
    assert not admin.get(ADMIN).json()


def test_scope_and_toggle(client):
    admin, c, other = client("admin"), client("chenjie"), client("liuyang")
    tid = publish(admin)
    url = f"{ADMIN}/{tid}/status"
    assert other.get("/api/templates").json() == []
    assert create(other, tid).status_code == 403
    assert c.get("/api/templates").json()[0]["revision"] == 1
    path = draft(c, tid)
    off = dict(version=1, enabled=False)
    assert c.put(url, json=off).status_code == 403
    assert admin.put(url, json=off).status_code == 204
    assert admin.put(url, json=off).status_code == 409
    assert c.get("/api/templates").json() == []
    assert create(c, tid).status_code == 409
    assert c.post(path + "/submit", json={"version": 1}).status_code == 409
    assert admin.put(url, json=dict(version=2, enabled=True)).status_code == 204
    assert action(c, c.get(path).json(), "submit")["total_steps"] == 2
    assert [x["action"] for x in admin.get("/api/admin/audit").json()] == ["启用模板", "停用模板", "发布模板"]


def test_field_checks(client):
    c = client("chenjie")
    tid = publish(client("admin"))
    for change in [dict(cost="NaN"), dict(cost="1.001"), dict(cost="-1"), dict(day="2026-02-29"),
                   dict(doc="字" * 11), dict(doc="一\n二"), dict(seal="未知"), dict(approver="1"),
                   dict(proof=1), dict(doc=3), dict(proof="3")]:
        assert create(c, tid, {**VALUES, **change}).status_code == 422, change
    for values in [{}, dict(doc="合同", seal="合同章")]:
        path = draft(c, tid, values=values)
        assert c.post(path + "/submit", json=dict(version=1)).status_code == 422
        assert c.get(path).json()["status"] == "draft"
    path = draft(c, tid, values=dict(doc="合同", seal="公章"))
    assert action(c, c.get(path).json(), "submit")["status"] == "pending"


def test_instance_uses_original_version(client, db):
    admin, c, manager, final = map(client, ["admin", "chenjie", "zhangwei", "sunming"])
    tid = publish(admin)
    path = draft(c, tid)
    old = draft(c, tid)
    pending = action(c, c.get(path).json(), "submit")
    assert final.post(path + "/approve", json=dict(version=pending["version"])).status_code == 403
    changed = dict(BASE, version=1, name="新版", fields=FIELDS[:2], nodes=NODES[::-1])
    assert admin.put(f"{ADMIN}/{tid}", json=changed).status_code == 204
    assert admin.put(f"{ADMIN}/{tid}", json=changed).status_code == 409
    assert create(c, tid).status_code == 409
    assert c.post(old + "/submit", json=dict(version=1)).status_code == 409
    new = draft(c, tid, values=dict(doc="合同", seal="公章"), revision=2)
    assert action(c, c.get(new).json(), "submit")["steps"][0]["approver_name"] == "孙明"
    assert admin.put(f"{ADMIN}/{tid}/status", json=dict(version=2, enabled=False)).is_success
    db.execute("UPDATE departments SET manager_id=NULL WHERE id=1")
    for outsider in [admin, client("lina")]:
        assert outsider.get(path).status_code == 403
    second = action(manager, pending, "approve")
    assert manager.post(path + "/approve", json=dict(version=pending["version"])).status_code == 403
    approved = action(final, second, "approve")
    assert approved["status"] == "approved"
    assert approved["custom"]["template"]["name"] == "用章"
    assert approved["custom"]["values"] == VALUES
    assert [a["approver_name"] for a in approved["approvals"]] == ["张伟", "孙明"]


def test_custom_files_and_copy(client):
    c, manager = client("chenjie"), client("zhangwei")
    tid = publish(client("admin"), fields=[*FIELDS[:-1], dict(FIELDS[-1], required=True)])
    path = draft(c, tid)
    d = upload(c, path).json()
    fid = d["attachments"][0]["id"]
    assert c.post(path + "/submit", json=dict(version=d["version"])).status_code == 422
    values = dict(VALUES, proof=fid)
    assert create(c, tid, values).status_code == 422
    payload = dict(title="用章", version=d["version"], custom=dict(template_id=tid, revision=1, values=values))
    edited = c.put(path, json=payload).json()
    pending = action(c, edited, "submit")
    file_url = f"{path}/attachments/{fid}/preview"
    assert client("admin").get(file_url).status_code == 403
    assert manager.get(file_url).content == PNG
    rejected = action(manager, pending, "reject", comment="请核对")
    copy = action(c, rejected, "reopen")
    assert copy["source_request_id"] == d["id"]
    assert copy["custom"]["values"]["proof"] == copy["attachments"][0]["id"] != fid
    withdrawn = action(c, action(c, copy, "submit"), "withdraw")
    again = action(c, withdrawn, "reopen")
    url = f"/api/requests/{again['id']}"
    deleted = c.delete(f"{url}/attachments/{again['attachments'][0]['id']}?version={again['version']}").json()
    assert "proof" not in deleted["custom"]["values"]
    assert c.post(url + "/submit", json=dict(version=deleted["version"])).status_code == 422
    assert c.get(file_url).content == PNG


def test_invalid_people_rollback(client, db):
    tid = publish(client("admin"))
    for name in ["zhangwei", "chenjie"]:
        c = client(name)
        path = draft(c, tid)
        if name == "chenjie":
            db.execute("UPDATE users SET is_active=false WHERE id=7")
        assert c.post(path + "/submit", json=dict(version=1)).status_code == 409
        d = c.get(path).json()
        assert d["status"] == "draft" and d["version"] == 1
        assert not db.execute("SELECT * FROM request_steps WHERE request_id=%s", (d["id"],)).fetchall()


def test_long_path_and_revised_copy(client):
    admin, c = client("admin"), client("chenjie")
    nodes = [*NODES, dict(name="核算", rule="user", user_id=4), dict(name="存档", rule="user", user_id=6)]
    tid = publish(admin, nodes=nodes)
    path = draft(c, tid)
    pending = action(c, c.get(path).json(), "submit")
    assert pending["total_steps"] == 4
    second = action(client("zhangwei"), pending, "approve")
    withdrawn = action(c, second, "withdraw")
    changed = dict(BASE, version=1, fields=[FIELDS[0], dict(FIELDS[1], options=["甲", "乙"]),
                                          dict(FIELDS[2], required_if=None, kind="date")])
    assert admin.put(f"{ADMIN}/{tid}", json=changed).status_code == 204
    copied = action(c, withdrawn, "reopen")
    assert copied["custom"]["revision"] == 2
    assert copied["custom"]["values"] == dict(doc="采购合同")
    assert action(c, withdrawn, "reopen")["id"] == copied["id"]
    assert c.get(path).json()["custom"]["values"] == VALUES
    assert c.delete(f"/api/requests/{copied['id']}?version={copied['version']}").status_code == 204
    assert c.get(path).json()["approvals"] == withdrawn["approvals"]


def test_cannot_swap_template_or_copy_disabled(client):
    admin, c = client("admin"), client("chenjie")
    tid = publish(admin)
    other = publish(admin, name="设备")
    path = draft(c, tid)
    assert c.put(path, json=dict(version=1, title="更换",
                 custom=dict(template_id=other, revision=1, values=VALUES))).status_code == 409
    withdrawn = action(c, action(c, c.get(path).json(), "submit"), "withdraw")
    assert admin.put(f"{ADMIN}/{tid}/status", json=dict(version=1, enabled=False)).is_success
    assert c.post(path + "/reopen", json=dict(version=withdrawn["version"])).status_code == 409
    assert c.get(path).json()["status"] == "withdrawn"
