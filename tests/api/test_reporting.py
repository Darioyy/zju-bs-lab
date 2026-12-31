"""筛选、统计口径与部门边界。"""

import test_expense
from test_purchase import draft as purchase
from test_templates import draft as custom, publish
from test_travel import action, create as travel


def test_query_pages(client, db):
    owner, manager = client("chenjie"), client("zhangwei")
    path = "/api/requests"
    for page, expected in enumerate(([6, 1], [2], []), 1):
        r = owner.get(path, params=dict(page=page, size=2))
        assert r.headers["X-Total-Count"] == "3"
        assert [x["id"] for x in r.json()] == expected
    for c, suffix, key, kind, day, rid in [
        (owner, "", "支架", "expense", "09", 6),
        (manager, "/todo", "陈杰", "leave", "08", 1),
        (manager, "/done", "#2", "expense", "06", 2),
    ]:
        date = "2026-10-" + day
        params = dict(type=kind, q=key, start=date, end=date, status="draft" if rid == 6 else "pending")
        r = c.get(path + suffix, params=params)
        assert [x["id"] for x in r.json()] == [rid]
        for change in (dict(q="%"), dict(q="_"), dict(type="custom"), dict(status="approved"),
                       dict(end="2027-01-01", start="2027-01-01"), dict(page=2)):
            assert c.get(path + suffix, params={**params, **change}).json() == []
    db.execute("UPDATE requests SET submitted_at='2026-10-08 16:00+00' WHERE id=1")
    assert not manager.get(path + "/todo?end=2026-10-08").json()
    assert manager.get(path + "/todo?start=2026-10-09").json()[0]["id"] == 1
    assert manager.get(path + "/todo/count").json()["count"] == 1


def test_query_errors(client):
    c = client("chenjie")
    for query in ("size=101", "page=0", "type=no", "start=2026-02-30", "applicant_id=6",
                  "start=2026-10-08&end=2026-10-07", "q=%00"):
        assert c.get("/api/requests?" + query).status_code == 422
    assert c.get("/api/statistics?start=2026-11-01&end=2026-10-01").status_code == 422


def test_statistics_access(client, db):
    path = "/api/statistics"
    assert client().get(path).status_code == 401
    for name in ("chenjie", "admin", "sunming"):
        c = client(name)
        assert c.get(path).json()["department"] is None
        assert c.get(path + "?department_id=1").status_code == 422
    manager = client("zhangwei")
    s = manager.get(path).json()
    assert s["todo"] == 1 and s["mine"] == {"pending": 1}
    assert s["department"]["statuses"] == {"pending": 3}
    assert s["department"]["types"] == {"expense": 1, "leave": 2}
    assert client("chenjie").get(path).json()["mine"] == {"draft": 1, "pending": 2}
    db.execute("UPDATE departments SET manager_id=5 WHERE id=1")
    assert manager.get(path).json()["department"] is None
    assert client("chenjie").get(path).json()["department"]["name"] == "研发部"


def test_approved_amounts(client):
    owner, manager, finance, boss = map(client, ("chenjie", "zhangwei", "wangfang", "sunming"))
    path = "/api/statistics"
    tid = publish(client("admin"))
    for url, reviewers in [
        (purchase(owner), [manager, finance, boss]),
        ("/api/requests/" + str(travel(owner).json()["id"]), [manager, finance]),
        (custom(owner, tid), [manager, boss]),
    ]:
        item = action(owner, owner.get(url).json(), "submit")
        for reviewer in reviewers:
            item = action(reviewer, item, "approve")
    action(finance, finance.get("/api/requests/2").json(), "approve")
    dept = manager.get(path).json()["department"]
    assert dept["amounts"] == {"expense": "386.50", "purchase": "20.50", "travel": "1200.30"}
    assert dept["types"]["custom"] == 1
    assert dept["statuses"] == {"pending": 2, "approved": 4}
    day = manager.get(path + "?start=2026-10-06&end=2026-10-06").json()["department"]
    assert day["amounts"] == {"expense": "386.50", "purchase": "0.00", "travel": "0.00"}
    other = client("lina").get(path).json()["department"]
    assert other["statuses"] == {"approved": 1, "rejected": 1}
    assert other["amounts"]["expense"] == "0.00"


def test_multiple_receipts_count_once_and_withdrawn_excluded(client):
    owner, manager = client("chenjie"), client("zhangwei")
    path = test_expense.draft(owner)
    tickets = test_expense.receipts(owner, path)
    items = [dict(test_expense.ITEM, receipts=tickets), dict(test_expense.FREE, amount="0.20")]
    draft = test_expense.edit(owner, path, items=items).json()
    first = action(owner, draft, "submit")
    second = action(manager, first, "approve")
    action(client("wangfang"), second, "approve")
    action(owner, owner.get("/api/requests/2").json(), "withdraw")
    dept = manager.get("/api/statistics").json()["department"]
    assert dept["amounts"]["expense"] == "0.30"
    assert dept["statuses"]["withdrawn"] == 1
    empty = manager.get("/api/statistics?end=2000-01-01").json()
    assert empty["department"]["types"] == {} and empty["todo"] == 0 and empty["mine"] == {}
