"""多行报销、凭证归属和关联权限。"""

from uuid import uuid4

import pytest

import test_purchase
import test_travel
from test_attachments import PNG, pdf, upload
from test_travel import action

ITEM = dict(category="transport", incurred_on="2026-12-30", purpose="客户现场", amount="0.10")
FREE = dict(ITEM, no_receipt=True, exception_reason="公交刷卡未开票")
BASE = dict(reason="出差费用", notes="按实际支出", items=[FREE])
LINKS = "/api/requests/expense-links"


def create(c, **changes):
    return c.post("/api/requests", json=dict(client_key=str(uuid4()), type="expense",
                  title="杭州出差", expense={**BASE, **changes}))


def draft(c, **changes):
    response = create(c, **changes)
    assert response.status_code == 201, response.text
    return "/api/requests/" + str(response.json()["id"])


def edit(c, path, **changes):
    return c.put(path, json=dict(title="费用", version=c.get(path).json()["version"],
                                 expense={**BASE, **changes}))


def receipts(c, path):
    upload(c, path)
    d = upload(c, path, "票.pdf", pdf()).json()
    return [dict(attachment_id=f["id"], number=str(i)) for i, f in enumerate(d["attachments"])]


def test_independent_expense(client, db):
    c = client("chenjie")
    path = draft(c)
    tickets = receipts(c, path)
    items = [dict(ITEM, receipts=tickets), dict(FREE, category="lodging", amount="0.20"),
             dict(FREE, category="meal", amount="0.30")]
    assert edit(c, path, items=items).json()["expense"]["amount"] == "0.60"
    assert edit(c, path, items=items[:2]).json()["expense"]["amount"] == "0.30"
    d = edit(c, path, items=items).json()
    # 模拟保存后明细改变，提交必须重新合计。
    db.execute("UPDATE expense_items SET amount=9.99 WHERE request_id=%s AND position=3", (d["id"],))
    pending = action(c, d, "submit")
    assert pending["expense"]["amount"] == "10.29"
    assert pending["expense"]["linked"] is None
    assert [s["approver_name"] for s in pending["steps"]] == ["张伟", "王芳"]
    url = f"{path}/attachments/{tickets[0]['attachment_id']}/download"
    for name in ["liuyang", "admin", "sunming"]:
        other = client(name)
        assert other.get(path).status_code == other.get(url).status_code == 403
    finance = client("wangfang")
    assert finance.post(path + "/approve", json=dict(version=pending["version"])).status_code == 403
    second = action(client("zhangwei"), pending, "approve")
    detail = finance.get(path).json()["expense"]
    assert detail["items"][0]["receipts"] == tickets
    assert detail["items"][1]["exception_reason"] == FREE["exception_reason"]
    assert finance.get(url).content == PNG
    assert action(finance, second, "approve")["status"] == "approved"


def test_invalid_items(client):
    c = client("chenjie")
    for changes in (dict(amount="1"), dict(reason=" "), dict(items=[]), dict(items=[{}])):
        assert create(c, **changes).status_code == 422
    for change in (dict(category="invalid"), dict(incurred_on="2026-02-29"),
                   dict(incurred_on=0), dict(purpose=" "), dict(amount="0.001"),
                   dict(amount=0), dict(amount="-1"), dict(no_receipt="true")):
        assert create(c, items=[dict(ITEM, **change)]).status_code == 422
    for row in (ITEM, dict(ITEM, no_receipt=True, exception_reason="  ")):
        path = draft(c, items=[row])
        test_purchase.blocked(c, path, "票")


def test_receipt_ownership_uniqueness_and_removal(client):
    c = client("chenjie")
    path = draft(c)
    a, b = receipts(c, path)
    foreign = upload(c, draft(c)).json()["attachments"][0]["id"]
    duplicate = upload(c, path, "改名.png").json()["attachments"][-1]["id"]
    for items in ([dict(ITEM, receipts=[a, a])], [dict(ITEM, receipts=[a]), dict(ITEM, receipts=[a])],
                  [dict(ITEM, receipts=[a, dict(b, number=" 0 ")])],
                  [dict(ITEM, receipts=[a, dict(attachment_id=duplicate)])],
                  [dict(ITEM, receipts=[dict(attachment_id=foreign)])], [dict(FREE, receipts=[a])]):
        before = c.get(path).json()
        assert edit(c, path, items=items).status_code == 422
        assert c.get(path).json() == before
    d = edit(c, path, items=[dict(ITEM, receipts=[a])]).json()
    assert c.delete(f"{path}/attachments/{a['attachment_id']}?version={d['version']}").is_success
    test_purchase.blocked(c, path, "票")


@pytest.mark.parametrize("kind", ["travel", "purchase"])
def test_expense_link(client, kind):
    c, other = client("chenjie"), client("liuyang")
    assert c.get(LINKS).json() == []
    rid = (test_travel if kind == "travel" else test_purchase).create(c).json()["id"]
    path = "/api/requests/" + str(rid)
    assert create(c, linked_request_id=rid).status_code == 422
    pending = action(c, c.get(path).json(), "submit")
    assert create(c, linked_request_id=rid).status_code == 422
    assert c.get(LINKS).json() == []
    d = action(client("zhangwei"), pending, "approve")
    d = action(client("wangfang"), d, "approve")
    if kind == "purchase":
        d = action(client("sunming"), d, "approve")
    assert d["status"] == "approved"
    assert other.get(LINKS).json() == []
    assert create(other, linked_request_id=rid).status_code == 422
    assert create(other, linked_request_id=4).status_code == 422  # 本人已批请假
    assert edit(other, draft(other), linked_request_id=rid).status_code == 422
    link, = c.get(LINKS).json()
    assert link["id"] == rid and link["type"] == kind and "attachments" not in link
    assert link["budget"] == d[kind]["budget"]
    if kind == "travel":
        assert link["destination"] == "上海" and link["days"] == 2
    e = draft(c, linked_request_id=rid)
    sent = action(c, c.get(e).json(), "submit")
    assert sent["expense"]["linked"] == link
    second = action(client("zhangwei"), sent, "approve")
    assert action(client("wangfang"), second, "approve")["status"] == "approved"


@pytest.mark.parametrize("final", ["reject", "withdraw"])
def test_copy_expense(client, final):
    c = client("chenjie")
    path = draft(c)
    tickets = receipts(c, path)
    pending = action(c, edit(c, path, items=[dict(ITEM, receipts=tickets), FREE]).json(), "submit")
    old = (action(c, pending, final) if final == "withdraw" else
           action(client("zhangwei"), pending, final, comment="说明用途"))
    original = c.get(path).json()
    new = action(c, old, "reopen")
    ids = [f["id"] for f in new["attachments"]]
    assert [t["attachment_id"] for t in new["expense"]["items"][0]["receipts"]] == ids
    assert not set(ids).intersection(t["attachment_id"] for t in tickets)
    if final == "reject":
        assert action(c, new, "submit")["round"] == 2
    else:
        assert c.delete(f"/api/requests/{new['id']}?version={new['version']}").is_success
    assert c.get(path).json() == original
    assert c.get(f"{path}/attachments/{tickets[0]['attachment_id']}/preview").content == PNG


def test_submit_rechecks_link_and_rolls_back(client, db):
    c = client("chenjie")
    path = draft(c)
    rid = c.get(path).json()["id"]
    # 模拟草稿关联数据失效，提交事务不能留下待办或状态变化。
    db.execute("UPDATE expense_details SET linked_request_id=4 WHERE request_id=%s", (rid,))
    assert c.get(path).json()["expense"]["linked"] is None
    test_purchase.blocked(c, path, "关联")
    assert not db.execute("SELECT * FROM request_steps WHERE request_id=%s", (rid,)).fetchall()
    db.execute("DELETE FROM expense_items WHERE request_id=%s", (rid,))
    r = c.post(path + "/submit", json={"version": 1})
    assert r.status_code == 422 and "明细" in r.text
