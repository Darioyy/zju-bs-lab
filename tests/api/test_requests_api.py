"""申请单接口的测试：完整流程，以及 401、403、404、409、422 各类错误。

演示数据见 db/seed.sql：
  1 陈杰 请假 等张伟（第 1 级）      2 陈杰 报销 等财务（第 2 级）
  3 刘洋 报销 被驳回                 4 刘洋 请假 已通过
  5 张伟 请假 等管理员               6 陈杰 报销 草稿
"""

import uuid

LEAVE = {
    "type": "leave",
    "title": "回家",
    "leave": {"kind": "annual", "start_date": "2026-11-02", "end_date": "2026-11-03",
              "days": "2", "reason": "家里有事"},
}
EXPENSE = {
    "type": "expense",
    "title": "打车",
    "expense": {"reason": "见客户", "items": [
        {"category": "transport", "amount": "56.50", "incurred_on": "2026-10-02",
         "purpose": "打车", "no_receipt": True, "exception_reason": "司机未提供票据"}]},
}


def new(c, body):
    """新建一张草稿，返回 id。"""
    r = c.post("/api/requests", json={**body, "client_key": str(uuid.uuid4())})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def detail(c, request_id):
    r = c.get(f"/api/requests/{request_id}")
    assert r.status_code == 200, r.text
    return r.json()


def act(c, request_id, action, **body):
    """对单据做一个操作，版本号取当前最新的。"""
    version = detail(c, request_id)["version"]
    return c.post(f"/api/requests/{request_id}/{action}", json={"version": version, **body})


def fields(r):
    """422 响应里出错的字段，例如 {"leave.end_date", ...}。"""
    assert r.status_code == 422, r.text
    return {".".join(map(str, e["loc"][1:])) for e in r.json()["detail"]}


# 登录 ------------------------------------------------------------------

def test_login_and_me(client):
    c = client("chenjie")
    me = c.get("/api/me").json()
    assert me["display_name"] == "陈杰"
    assert "password_hash" not in me


def test_wrong_password(client):
    r = client().post("/api/login", json={"username": "chenjie", "password": "wrong"})
    assert r.status_code == 401
    r = client().post("/api/login", json={"username": "nobody", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["detail"] == "用户名或密码错误"


def test_not_logged_in(client):
    assert client().get("/api/me").status_code == 401
    assert client().get("/api/requests").status_code == 401


def test_logout(client):
    c = client("chenjie")
    assert c.post("/api/logout").status_code == 204
    assert c.get("/api/me").status_code == 401


def test_login_deletes_everyones_expired_sessions(client, db):
    # 李娜有一个过期的和一个没过期的会话，陈杰登录时过期的那个也要删掉
    db.execute("""
        INSERT INTO sessions (token_hash, user_id, expires_at) VALUES
            (repeat('a', 64), 3, now() - interval '1 hour'),
            (repeat('b', 64), 3, now() + interval '1 hour')
    """)
    client("chenjie")
    rows = db.execute("SELECT token_hash FROM sessions WHERE user_id = 3").fetchall()
    assert [r["token_hash"] for r in rows] == ["b" * 64]


# 完整流程 --------------------------------------------------------------

def test_leave_flow(client):
    chenjie, zhangwei = client("chenjie"), client("zhangwei")
    rid = new(chenjie, LEAVE)
    assert detail(chenjie, rid)["status"] == "draft"

    r = act(chenjie, rid, "submit")
    assert r.status_code == 200
    assert r.json()["status"] == "pending"
    assert rid in [x["id"] for x in zhangwei.get("/api/requests/todo").json()]

    r = act(zhangwei, rid, "approve", comment="好")
    assert r.json()["status"] == "approved"
    assert rid not in [x["id"] for x in zhangwei.get("/api/requests/todo").json()]
    history = detail(chenjie, rid)["approvals"]
    assert [(a["step"], a["decision"], a["approver_name"]) for a in history] == [(1, "approve", "张伟")]


def test_expense_two_steps(client):
    chenjie, zhangwei, wangfang = client("chenjie"), client("zhangwei"), client("wangfang")
    rid = new(chenjie, EXPENSE)
    act(chenjie, rid, "submit")

    # 第 1 级是经理，财务这时还不能审
    assert act(wangfang, rid, "approve").status_code == 403
    r = act(zhangwei, rid, "approve")
    assert r.json()["status"] == "pending"
    assert r.json()["current_step"] == 2

    # 第 2 级是财务，经理不能再审
    assert act(zhangwei, rid, "approve").status_code == 403
    assert rid in [x["id"] for x in wangfang.get("/api/requests/todo").json()]
    r = act(wangfang, rid, "approve")
    assert r.json()["status"] == "approved"
    assert [a["step"] for a in r.json()["approvals"]] == [1, 2]


def test_reject_then_resubmit(client):
    chenjie, zhangwei = client("chenjie"), client("zhangwei")
    rid = new(chenjie, LEAVE)
    act(chenjie, rid, "submit")

    assert fields(act(zhangwei, rid, "reject", comment="  ")) == {"comment"}
    r = act(zhangwei, rid, "reject", comment="时间不合适")
    assert r.json()["status"] == "rejected"

    original = rid
    copy = act(chenjie, rid, "reopen").json()
    rid = copy["id"]
    assert rid != original and copy["source_request_id"] == original and copy["status"] == "draft"
    body = {"title": "回家（改期）", "leave": {**LEAVE["leave"], "start_date": "2026-11-09",
                                             "end_date": "2026-11-10"}}
    version = detail(chenjie, rid)["version"]
    assert chenjie.put(f"/api/requests/{rid}", json={**body, "version": version}).status_code == 200
    r = act(chenjie, rid, "submit")
    assert r.json()["round"] == 2
    assert r.json()["current_step"] == 1

    r = act(zhangwei, rid, "approve")
    assert r.json()["status"] == "approved"
    # 第一轮的驳回记录还在
    assert [(a["round"], a["decision"]) for a in r.json()["approvals"]] == [(2, "approve")]
    old = detail(chenjie, original)
    assert old["status"] == "rejected" and old["approvals"][0]["decision"] == "reject"
    assert old["title"] == LEAVE["title"]


def test_withdraw(client):
    chenjie, zhangwei = client("chenjie"), client("zhangwei")
    assert act(chenjie, 1, "withdraw").json()["status"] == "withdrawn"
    assert 1 not in [x["id"] for x in zhangwei.get("/api/requests/todo").json()]
    assert act(zhangwei, 1, "approve").status_code == 409


def test_edit_and_delete_draft(client):
    chenjie = client("chenjie")
    d = detail(chenjie, 6)
    assert set(d["actions"]) == {"edit", "delete", "submit"}
    body = {"title": "显示器支架", "version": d["version"],
            "expense": {"reason": "工位太矮", "items": [
                {"category": "office", "incurred_on": "2026-10-08", "purpose": "支架", "amount": "99"}]}}
    r = chenjie.put("/api/requests/6", json=body)
    assert r.status_code == 200
    assert float(r.json()["expense"]["amount"]) == 99

    version = r.json()["version"]
    assert chenjie.delete(f"/api/requests/6?version={version}").status_code == 204
    assert chenjie.get("/api/requests/6").status_code == 404


def test_list_mine_sorted_by_updated_at(client):
    # 演示数据里陈杰的单子按创建和按更新排都是 6、1、2；财务批完 2 号，2 号的更新时间最新，排到第一
    chenjie = client("chenjie")
    assert [x["id"] for x in chenjie.get("/api/requests").json()] == [6, 1, 2]
    assert act(client("wangfang"), 2, "approve").status_code == 200
    assert [x["id"] for x in chenjie.get("/api/requests").json()] == [2, 6, 1]


def test_list_mine_filter(client):
    chenjie = client("chenjie")
    assert {x["id"] for x in chenjie.get("/api/requests").json()} == {1, 2, 6}
    assert [x["id"] for x in chenjie.get("/api/requests?status=draft").json()] == [6]
    assert fields(chenjie.get("/api/requests?status=nothing")) == {"status"}


# 待审数量和流程条 ------------------------------------------------------

def test_todo_count(client):
    # 张伟：1 号；王芳：2 号；企业负责人：5 号；管理员无待办；陈杰不是审批人
    for name, n in [("zhangwei", 1), ("wangfang", 1), ("admin", 0), ("sunming", 1), ("chenjie", 0)]:
        c = client(name)
        r = c.get("/api/requests/todo/count")
        assert r.status_code == 200
        assert r.json() == {"count": n}, name
        assert len(c.get("/api/requests/todo").json()) == n, name
    zhangwei = client("zhangwei")
    act(zhangwei, 1, "approve")
    assert zhangwei.get("/api/requests/todo/count").json() == {"count": 0}
    assert client().get("/api/requests/todo/count").status_code == 401


def done_ids(c):
    r = c.get("/api/requests/done")
    assert r.status_code == 200, r.text
    return [row["id"] for row in r.json()]


def test_done_list(client):
    zhangwei = client("zhangwei")
    assert done_ids(zhangwei) == [2]  # 演示数据里张伟审过 2 号的第 1 级
    assert act(zhangwei, 1, "approve").status_code == 200
    rows = zhangwei.get("/api/requests/done").json()
    assert [r["id"] for r in rows] == [1, 2]  # 刚审的排在前面
    assert rows[0]["my_decision"] == "approve"
    assert rows[0]["status"] == "approved"
    assert rows[1]["status"] == "pending"  # 2 号还在等财务
    assert "client_key" not in rows[0]


def test_done_list_reject_and_empty(client):
    rows = client("lina").get("/api/requests/done").json()
    assert [(r["id"], r["my_decision"]) for r in rows] == [(3, "reject"), (4, "approve")]
    assert done_ids(client("liuyang")) == []


def test_done_list_keeps_last_decision(client):
    chenjie, zhangwei = client("chenjie"), client("zhangwei")
    request_id = new(chenjie, EXPENSE)
    assert act(chenjie, request_id, "submit").status_code == 200
    assert act(zhangwei, request_id, "reject", comment="附上发票").status_code == 200
    original_id = request_id
    request_id = act(chenjie, request_id, "reopen").json()["id"]
    assert original_id in done_ids(zhangwei)
    assert act(chenjie, request_id, "submit").status_code == 200
    assert act(zhangwei, request_id, "approve").status_code == 200

    rows = [r for r in zhangwei.get("/api/requests/done").json() if r["id"] == request_id]
    assert len(rows) == 1  # 副本和原单分别留痕
    assert rows[0]["my_decision"] == "approve"


def test_former_approver_can_still_view(client):
    # 张伟审过 2 号的第 1 级；研发部经理换成陈杰以后，张伟不再是审批人，仍然能打开 2 号
    zhangwei = client("zhangwei")
    r = client("admin").put("/api/admin/departments/1", json={"name": "研发部", "manager_id": 5})
    assert r.status_code == 204
    assert zhangwei.get("/api/requests/2").status_code == 200
    assert zhangwei.get("/api/requests/1").status_code == 200  # 1 号已在提交时分配给他


def test_steps_in_detail(client):
    chenjie = client("chenjie")
    two_steps = [{"step": 1, "approver": "manager", "approver_name": "张伟"},
                 {"step": 2, "approver": "finance", "approver_name": "王芳"}]
    assert detail(chenjie, 2)["steps"] == two_steps  # 审批中
    assert [s["approver"] for s in detail(chenjie, 6)["steps"]] == ["manager", "finance"]  # 草稿，按提交后要走的级数
    assert detail(client("liuyang"), 4)["steps"] == [
        {"step": 1, "approver": "manager", "approver_name": "李娜"}]  # 已通过


def test_steps_when_manager_applies(client):
    # 5 号是经理张伟自己的请假，第 1 级是企业负责人
    assert detail(client("zhangwei"), 5)["steps"] == [
        {"step": 1, "approver": "executive", "approver_name": "孙明"}]


def test_steps_keep_manager_after_change(client, db):
    db.execute("UPDATE departments SET manager_id = NULL WHERE id = 1")
    c = client("chenjie")
    assert detail(c, 1)["steps"][0]["approver_name"] == "张伟"
    assert 1 in [x["id"] for x in client("zhangwei").get("/api/requests/todo").json()]
    assert act(c, 6, "submit").status_code == 409
    assert detail(c, 6)["status"] == "draft"
    assert not db.execute("SELECT * FROM request_steps WHERE request_id = 6").fetchall()


def test_new_manager_only_gets_new_requests(client, db):
    c = client("chenjie")
    db.execute("UPDATE departments SET manager_id = 5 WHERE id = 1")
    assert detail(c, 1)["steps"][0]["approver_name"] == "张伟"
    assert act(c, 6, "submit").json()["steps"][0]["approver_name"] == "孙明"
    db.execute("UPDATE users SET display_name = '新姓名', role = 'staff' WHERE id = 4")
    assert detail(c, 6)["steps"][1]["approver_name"] == "王芳"
    assert act(client("sunming"), 6, "approve").status_code == 200
    assert act(client("wangfang"), 6, "approve").status_code == 200


# 输入错误 422 ----------------------------------------------------------

def test_leave_validation(client):
    c = client("chenjie")
    bad = {**LEAVE, "client_key": str(uuid.uuid4()),
           "leave": {**LEAVE["leave"], "start_date": "2026-11-03", "end_date": "2026-11-02"}}
    assert fields(c.post("/api/requests", json=bad)) == {"leave.end_date"}

    bad["leave"] = {**LEAVE["leave"], "days": "3"}  # 两天的跨度请三天
    assert fields(c.post("/api/requests", json=bad)) == {"leave.days"}

    bad["leave"] = {**LEAVE["leave"], "days": "1.3"}
    assert "leave.days" in fields(c.post("/api/requests", json=bad))


def test_expense_validation(client):
    c = client("chenjie")
    for amount in ["0", "-1", "1.234", "100000.01", "abc"]:
        bad = {**EXPENSE, "client_key": str(uuid.uuid4()),
               "expense": {"reason": "见客户", "items": [dict(EXPENSE["expense"]["items"][0], amount=amount)]}}
        assert fields(c.post("/api/requests", json=bad)) == {"expense.items.0.amount"}, amount


def test_body_must_match_type(client):
    c = client("chenjie")
    no_detail = {"type": "leave", "title": "x", "client_key": str(uuid.uuid4())}
    assert fields(c.post("/api/requests", json=no_detail)) == {"leave"}
    both = {**LEAVE, "expense": EXPENSE["expense"], "client_key": str(uuid.uuid4())}
    assert fields(c.post("/api/requests", json=both)) == {"expense"}


def test_blank_title_and_unknown_field(client):
    c = client("chenjie")
    body = {**LEAVE, "title": "   ", "client_key": str(uuid.uuid4())}
    assert fields(c.post("/api/requests", json=body)) == {"title"}
    body = {**LEAVE, "client_key": str(uuid.uuid4()), "status": "approved"}
    assert fields(c.post("/api/requests", json=body)) == {"status"}


# 权限 403 / 404 --------------------------------------------------------

def test_draft_only_visible_to_applicant(client):
    for name in ["zhangwei", "wangfang", "admin", "liuyang"]:
        assert client(name).get("/api/requests/6").status_code == 403, name


def test_other_department_manager_cannot_view(client):
    # 2 号是研发部的报销，市场部经理李娜看不到
    lina = client("lina")
    r = lina.get("/api/requests/2")
    assert r.status_code == 403
    assert "title" not in r.text
    assert act(client("zhangwei"), 2, "approve").status_code == 403  # 第 2 级不归经理


def test_finance_sees_expense_not_leave(client):
    wangfang = client("wangfang")
    assert wangfang.get("/api/requests/2").status_code == 200
    assert wangfang.get("/api/requests/1").status_code == 403


def test_applicant_actions_only_by_applicant(client):
    zhangwei = client("zhangwei")
    version = detail(zhangwei, 1)["version"]
    r = zhangwei.post("/api/requests/1/withdraw", json={"version": version})
    assert r.status_code == 403


def test_cannot_approve_own_request(client):
    # 5 号是经理张伟自己的请假，张伟不能审，由企业负责人审
    zhangwei, sunming = client("zhangwei"), client("sunming")
    assert 5 not in [x["id"] for x in zhangwei.get("/api/requests/todo").json()]
    r = act(zhangwei, 5, "approve")
    assert r.status_code == 403
    assert r.json()["detail"] == "不能审批自己的申请"
    assert 5 in [x["id"] for x in sunming.get("/api/requests/todo").json()]
    assert act(sunming, 5, "approve").json()["status"] == "approved"


def test_admin_without_department_cannot_apply(client):
    r = client("admin").post("/api/requests", json={**LEAVE, "client_key": str(uuid.uuid4())})
    assert r.status_code == 403


def test_not_found(client):
    assert client("chenjie").get("/api/requests/999").status_code == 404


# 状态和重复操作 409 ----------------------------------------------------

def test_wrong_status(client):
    chenjie = client("chenjie")
    assert act(client("liuyang"), 4, "withdraw").status_code == 409  # 已通过的不能撤回
    assert act(client("zhangwei"), 1, "reopen").status_code == 409  # 审批中不能重新编辑
    version = detail(chenjie, 1)["version"]
    body = {"title": "改", "version": version, "leave": LEAVE["leave"]}
    assert chenjie.put("/api/requests/1", json=body).status_code == 409  # 审批中不能修改


def test_duplicate_create_returns_same_request(client):
    c = client("chenjie")
    body = {**LEAVE, "client_key": str(uuid.uuid4())}
    first = c.post("/api/requests", json=body).json()["id"]
    second = c.post("/api/requests", json=body).json()["id"]
    assert first == second
    assert len(c.get("/api/requests?status=draft").json()) == 2  # 原来的 6 号加这一张


def test_concurrent_edit(client):
    # 同一张草稿在两个标签页里打开，先保存的成功，后保存的拿着旧版本号失败
    chenjie = client("chenjie")
    version = detail(chenjie, 6)["version"]
    body = {"title": "支架", "version": version,
            "expense": {"reason": "工位太矮", "items": [
                {"category": "office", "incurred_on": "2026-10-08", "purpose": "支架", "amount": "129"}]}}
    assert chenjie.put("/api/requests/6", json=body).status_code == 200
    r = chenjie.put("/api/requests/6", json={**body, "title": "支架2"})
    assert r.status_code == 409
    assert detail(chenjie, 6)["title"] == "支架"


def test_stale_version(client):
    # 同一指定审批人开两个窗口，后一个窗口仍持有旧版本号
    first, second = client("zhangwei"), client("zhangwei")
    version = detail(second, 1)["version"]
    assert act(first, 1, "approve").status_code == 200
    r = second.post("/api/requests/1/approve", json={"version": version, "comment": ""})
    assert r.status_code == 409
    assert len(detail(second, 1)["approvals"]) == 1


def test_double_click_approve(client):
    # 同一个人拿同一个版本号连发两次
    zhangwei = client("zhangwei")
    version = detail(zhangwei, 1)["version"]
    first = zhangwei.post("/api/requests/1/approve", json={"version": version, "comment": ""})
    second = zhangwei.post("/api/requests/1/approve", json={"version": version, "comment": ""})
    assert first.status_code == 200
    assert second.status_code == 409


def test_html_in_title_is_stored_as_text(client):
    c = client("chenjie")
    rid = new(c, {**LEAVE, "title": "<script>alert(1)</script>"})
    assert detail(c, rid)["title"] == "<script>alert(1)</script>"
