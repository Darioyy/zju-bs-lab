"""真并发：两个线程用两个客户端同时发请求。

test_requests_api.py 里的 test_double_click_approve 是先后发两次，
这里让两个请求在 threading.Barrier 处对齐后同时出发。不管两个请求在数据库里
谁先谁后，结果都必须一样：只有一次成功，数据库里只多一条记录。
"""

import threading
import uuid

EXPENSE = {
    "type": "expense",
    "title": "打车",
    "expense": {"reason": "见客户", "items": [
        {"category": "transport", "amount": "56.50", "incurred_on": "2026-10-02",
         "purpose": "打车", "no_receipt": True, "exception_reason": "司机未提供票据"}]},
}


def run_together(*calls):
    """几个函数在不同线程里同时开始执行，返回各自的结果（顺序和参数一致）。"""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def worker(i, call):
        barrier.wait()
        results[i] = call()

    threads = [threading.Thread(target=worker, args=(i, call)) for i, call in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive(), "请求 30 秒没有返回"
    return results


def test_two_approvers_at_once_only_one_succeeds(client, db):
    """2 号报销单停在第 2 级。财务王芳在两个窗口拿着同一个版本号同时点「通过」。"""
    wangfang, other = client("wangfang"), client("wangfang")
    version = wangfang.get("/api/requests/2").json()["version"]

    def approve(c):
        return lambda: c.post("/api/requests/2/approve", json={"version": version}).status_code

    codes = run_together(approve(wangfang), approve(other))

    assert sorted(codes) == [200, 409]
    n = db.execute(
        "SELECT count(*) AS n FROM approvals WHERE request_id = 2 AND round = 1 AND step = 2"
    ).fetchone()["n"]
    assert n == 1
    r = db.execute("SELECT status, version FROM requests WHERE id = 2").fetchone()
    assert db.execute("SELECT count(*) AS n FROM notifications WHERE request_id=2 AND kind='approved'").fetchone()["n"] == 1
    assert r["status"] == "approved"
    assert r["version"] == version + 1  # 只改了一次


def test_approve_and_withdraw_at_once(client, db):
    """经理点「通过」的同时，申请人点「撤回」：只能有一个生效，单据状态和审批记录对得上。"""
    zhangwei, chenjie = client("zhangwei"), client("chenjie")
    version = chenjie.get("/api/requests/1").json()["version"]

    codes = run_together(
        lambda: zhangwei.post("/api/requests/1/approve", json={"version": version}).status_code,
        lambda: chenjie.post("/api/requests/1/withdraw", json={"version": version}).status_code,
    )

    assert sorted(codes) == [200, 409]
    status = db.execute("SELECT status FROM requests WHERE id = 1").fetchone()["status"]
    n = db.execute("SELECT count(*) AS n FROM approvals WHERE request_id = 1").fetchone()["n"]
    events = db.execute("SELECT kind, recipient_id FROM notifications WHERE request_id=1 AND kind <> 'todo'").fetchall()
    assert {row["kind"] for row in events} == {status}
    assert sorted(row["recipient_id"] for row in events) == ([5] if status == "approved" else [2, 5])
    if codes[0] == 200:
        assert (status, n) == ("approved", 1)
    else:
        assert (status, n) == ("withdrawn", 0)


def test_same_form_submitted_twice_at_once(client, db):
    """网络慢时连点两下「保存」：两个请求带着同一个 client_key 同时到达，只建一张单。"""
    chenjie = client("chenjie")
    body = {**EXPENSE, "client_key": str(uuid.uuid4())}

    def create():
        r = chenjie.post("/api/requests", json=body)
        return r.status_code, r.json()["id"]

    (code1, id1), (code2, id2) = run_together(create, create)

    assert code1 == code2 == 201
    assert id1 == id2
    n = db.execute("SELECT count(*) AS n FROM requests WHERE client_key = %s",
                   (body["client_key"],)).fetchone()["n"]
    assert n == 1
