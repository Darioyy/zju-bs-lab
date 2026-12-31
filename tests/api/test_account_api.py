"""账号安全：用户自己改密码、连续输错密码锁定。"""

PASSWORD = "Demo2026"  # 演示账号的密码


def login(c, username, password):
    return c.post("/api/login", json={"username": username, "password": password})


def fields(r):
    assert r.status_code == 422, r.text
    return {".".join(e["loc"][1:]) for e in r.json()["detail"]}


# 改密码 ----------------------------------------------------------------

def test_change_password(client):
    here, elsewhere = client("chenjie"), client("chenjie")  # 两个浏览器都登录着
    r = here.post("/api/me/password", json={"old_password": PASSWORD, "new_password": "newpass8"})
    assert r.status_code == 204, r.text

    assert here.get("/api/me").status_code == 200       # 当前这个保持登录
    assert elsewhere.get("/api/me").status_code == 401  # 别处的要重新登录
    assert login(client(), "chenjie", PASSWORD).status_code == 401
    assert login(client(), "chenjie", "newpass8").status_code == 200


def test_change_password_wrong_old(client):
    c = client("chenjie")
    r = c.post("/api/me/password", json={"old_password": "wrong", "new_password": "newpass8"})
    assert fields(r) == {"old_password"}
    assert login(client(), "chenjie", PASSWORD).status_code == 200  # 密码没变


def test_change_password_too_short(client):
    c = client("chenjie")
    r = c.post("/api/me/password", json={"old_password": PASSWORD, "new_password": "12345"})
    assert fields(r) == {"new_password"}


def test_change_password_needs_login(client):
    r = client().post("/api/me/password", json={"old_password": PASSWORD, "new_password": "newpass8"})
    assert r.status_code == 401


# 登录锁定 --------------------------------------------------------------

def fail(c, username, times):
    """输错 times 次，返回每次的状态码。"""
    return [login(c, username, "wrong").status_code for _ in range(times)]


def test_lock_after_five_failures(client):
    c = client()
    assert fail(c, "chenjie", 5) == [401, 401, 401, 401, 429]  # 第 5 次就锁上
    r = login(c, "chenjie", PASSWORD)
    assert r.status_code == 429  # 锁定期间密码对了也不让进
    assert r.json()["detail"] == "密码错误次数过多，请 15 分钟后再试"
    assert 0 < int(r.headers["retry-after"]) <= 15 * 60
    assert client("lina").get("/api/me").status_code == 200  # 别的账号不受影响


def test_lock_expires(client, db):
    c = client()
    fail(c, "chenjie", 5)
    # 模拟 15 分钟过去
    db.execute("UPDATE login_failures SET locked_until = now() - interval '1 second'")
    assert login(c, "chenjie", PASSWORD).status_code == 200
    assert db.execute("SELECT count(*) AS n FROM login_failures").fetchone()["n"] == 0


def test_failures_restart_after_lock_expires(client, db):
    c = client()
    fail(c, "chenjie", 5)
    db.execute("UPDATE login_failures SET locked_until = now() - interval '1 second'")
    assert fail(c, "chenjie", 1) == [401]  # 锁过期后从 1 重新数，不会一错就锁
    row = db.execute("SELECT failed_count, locked_until FROM login_failures").fetchone()
    assert row["failed_count"] == 1 and row["locked_until"] is None


def test_remaining_minutes_rounded_up(client, db):
    c = client()
    fail(c, "chenjie", 5)
    db.execute("UPDATE login_failures SET locked_until = now() + interval '61 seconds'")
    assert login(c, "chenjie", PASSWORD).json()["detail"] == "密码错误次数过多，请 2 分钟后再试"


def test_success_resets_count(client):
    c = client()
    assert fail(c, "chenjie", 4) == [401] * 4
    assert login(c, "chenjie", PASSWORD).status_code == 200
    assert fail(c, "chenjie", 4) == [401] * 4  # 重新数，还没到 5 次


def test_unknown_username_is_also_locked(client):
    # 不存在的用户名也一样计数、一样锁，响应上看不出账号存不存在
    assert fail(client(), "nobody", 5) == [401, 401, 401, 401, 429]


def test_admin_reset_password_unlocks(client):
    fail(client(), "chenjie", 5)
    admin = client("admin")
    assert admin.post("/api/admin/users/5/password", json={"password": "newpass8"}).status_code == 204
    assert login(client(), "chenjie", "newpass8").status_code == 200


def test_lock_documented(client):
    spec = client().get("/openapi.json").json()
    assert "429" in spec["paths"]["/api/login"]["post"]["responses"]
