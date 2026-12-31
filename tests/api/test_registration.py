"""注册、确认与授权的边界。"""

FORM = dict(username="new_staff", display_name="新员工", email="New@example.org",
            department_id=1, password="Eight888")


def test_register_confirm_and_audit(client):
    c = client()
    assert c.get("/api/register/departments").json()[0].keys() == {"id", "name"}
    for bad in ({"role": "admin"}, {"extra_roles": ["finance"]}, {"is_active": True},
                {"email": "broken"}, {"department_id": 999}, {"password": "1234567"}):
        assert c.post("/api/register", json={**FORM, **bad}).status_code == 422
    result = c.post("/api/register", json=FORM)
    assert result.status_code == 201
    uid = result.json()["id"]
    for change in ({"username": "other", "email": "new@example.org"}, {"email": "other@example.org"}):
        assert c.post("/api/register", json={**FORM, **change}).status_code == 422
    login = dict(username=FORM["username"], password=FORM["password"])
    assert c.post("/api/login", json=login).status_code == 401
    path = f"/api/admin/users/{uid}"
    assert client("chenjie").post(path + "/confirm").status_code == 403
    admin = client("admin")
    assert admin.post(path + "/activate").status_code == 409
    assert admin.post(path + "/confirm").status_code == 204
    assert admin.post(path + "/confirm").status_code == 409
    assert c.post("/api/login", json=login).status_code == 200
    me = c.get("/api/me").json()
    assert (me["email"], me["department_id"], me["role"]) == ("new@example.org", 1, "staff")
    assert c.get("/api/admin/audit").status_code == 403
    assert admin.put(path, json=dict(display_name="新员工", role="finance", department_id=1,
                                     extra_roles=["executive"])).status_code == 204
    assert c.get("/api/me").json()["extra_roles"] == ["executive"]
    assert admin.post(path + "/password", json={"password": "1234567"}).status_code == 422
    assert admin.post(path + "/password", json={"password": "Demo1234"}).status_code == 204
    log = admin.get("/api/admin/audit")
    assert log.status_code == 200 and "Demo1234" not in log.text and "password_hash" not in log.text
    assert [a["action"] for a in log.json()][:3] == ["重置密码", "修改用户", "确认注册"]
    assert "executive" in log.text


def test_admin_has_no_implicit_access(client):
    admin = client("admin")
    assert admin.get("/api/requests/todo").json() == []
    assert admin.get("/api/requests/2").status_code == 403
    assert admin.post("/api/requests/2/approve", json={"version": 3}).status_code == 403


def test_withdraw_copy_preserves_original(client):
    c = client("chenjie")
    path = "/api/requests/1"
    withdrawn = c.post(path + "/withdraw", json={"version": 2}).json()
    body = {"version": withdrawn["version"]}
    copy = c.post(path + "/reopen", json=body).json()
    assert copy["source_request_id"] == 1 and copy["id"] != 1
    assert c.post(path + "/reopen", json=body).json()["id"] == copy["id"]
    assert c.delete(f"/api/requests/{copy['id']}?version={copy['version']}").status_code == 204
    assert c.get(path).json()["status"] == "withdrawn"


def test_manager_change_and_audit_are_atomic(client):
    admin = client("admin")
    url = "/api/admin/departments/1"
    assert admin.put(url, json={"name": "市场部", "manager_id": 5}).status_code == 422
    assert admin.get("/api/admin/audit").json() == []
    assert admin.put(url, json={"name": "研发部", "manager_id": 5}).status_code == 204
    log = admin.get("/api/admin/audit").json()
    assert len(log) == 1 and log[0]["actor"] == "admin"
    changes = log[0]["changes"]
    assert (changes["before"]["manager_id"], changes["after"]["manager_id"]) == (2, 5)
    # 张伟已离任，但还有冻结的待办，不能停用。
    assert admin.post("/api/admin/users/2/deactivate").status_code == 409


def test_reject_copy_cannot_erase_history(client):
    employee = client("liuyang")
    path = "/api/requests/3"
    draft = employee.post(path + "/reopen", json={"version": 3}).json()
    assert employee.delete(f"/api/requests/{draft['id']}?version={draft['version']}").status_code == 204
    assert employee.delete(path + "?version=3").status_code == 409
    original = employee.get(path).json()
    assert original["status"] == "rejected" and original["approvals"][0]["comment"]
    assert client("lina").get(path).json()["approvals"] == original["approvals"]


def test_other_finance_cannot_handle_assigned_request(client):
    admin = client("admin")
    assert admin.put("/api/admin/users/6", json={
        "display_name": "刘洋", "department_id": 2, "role": "finance"
    }).status_code == 204
    other = client("liuyang")
    assert other.get("/api/requests/2").status_code == 403
    assert other.post("/api/requests/2/approve", json={"version": 3}).status_code == 403
    assert other.get("/api/requests/todo/count").json() == {"count": 0}
