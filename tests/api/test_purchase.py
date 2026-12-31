"""采购金额、比价证据和冻结节点。"""

from uuid import uuid4

import pytest

from test_attachments import PNG, pdf, upload
from test_travel import action

ITEM = dict(name="转接头", spec="USB-C", quantity=3, unit="个", unit_price="0.10")
A = dict(supplier="甲店", quoted_on="2026-12-31", amount="20.00", basis="电话询价")
B = dict(supplier="乙店", quoted_on="2026-12-30", amount="20.50", selected=True, basis="门店价")
WEB = dict(B, online=True, url="https://example.com/item")
ORDER = dict(reason="实验室补货", arrival_date="2027-01-10", budget="21.00", notes="急用",
             items=[ITEM, dict(ITEM, name="延长线", quantity=2, unit_price="10.10")],
             quotes=[A, B], choice_reason="乙店可次日送达")


def create(c, **changes):
    return c.post("/api/requests", json=dict(type="purchase", title="采购耗材",
                  client_key=str(uuid4()), purchase={**ORDER, **changes}))


def draft(c, **changes):
    r = create(c, **changes)
    assert r.status_code == 201, r.text
    return "/api/requests/" + str(r.json()["id"])


def edit(c, path, **changes):
    return c.put(path, json=dict(version=c.get(path).json()["version"], title="采购耗材",
                                 purchase={**ORDER, **changes}))


def blocked(c, path, msg):
    d = c.get(path).json()
    r = c.post(path + "/submit", json={"version": d["version"]})
    assert r.status_code == 422 and msg in r.text, r.text
    assert c.get(path).json() == d


def test_purchase_flow(client, db):
    c = client("chenjie")
    path = draft(c)
    assert edit(c, path, items=[ITEM]).json()["purchase"]["total"] == "0.30"
    d = edit(c, path).json()
    assert d["purchase"]["total"] == "20.50"
    assert [i["subtotal"] for i in d["purchase"]["items"]] == ["0.30", "20.20"]
    pending = action(c, d, "submit")
    assert [s["approver_name"] for s in pending["steps"]] == ["张伟", "王芳", "孙明"]
    assert pending["total_steps"] == 3
    boss = client("sunming")
    assert boss.post(path + "/approve", json={"version": pending["version"]}).status_code == 403
    for user in ("admin", "liuyang"):
        assert client(user).get(path).status_code == 403
    assert edit(c, path).status_code == 409
    db.execute("UPDATE users SET extra_roles = ARRAY['executive'] WHERE id=3")
    second = action(client("zhangwei"), pending, "approve")
    third = action(client("wangfang"), second, "approve")
    assert client("lina").get(path).status_code == 403
    done = action(boss, third, "approve")
    assert done["status"] == "approved" and len(done["approvals"]) == 3
    assert done["purchase"] == d["purchase"]


def test_bad_purchase(client):
    c = client("chenjie")
    for changes in (dict(items=[]), dict(items=[dict(ITEM, quantity=0)]),
                    dict(items=[dict(ITEM, quantity=1.5)]), dict(items=[dict(ITEM, unit_price="0.101")]),
                    dict(items=[dict(ITEM, subtotal="1")]), dict(total=1), dict(budget=-1),
                    dict(quotes=[A, dict(B, url="javascript:alert(1)")]),
                    dict(quotes=[A, dict(B, amount=0)]), dict(arrival_date="2027-02-29")):
        assert create(c, **changes).status_code == 422
    for changes, msg in [
        (dict(budget="20.49"), "预算"), (dict(quotes=[A, dict(B, amount="21.01")]), "预算"),
        (dict(choice_reason=" "), "最低价"), (dict(quotes=[B]), "单一来源"),
        (dict(quotes=[A, dict(B, supplier=" 甲店 ")]), "重复"),
        (dict(quotes=[A, dict(B, basis=" ")]), "依据"),
        (dict(quotes=[A, dict(B, selected=False)]), "拟选"),
        (dict(quotes=[dict(A, selected=True), B]), "拟选"),
        (dict(quotes=[A, dict(B, online=True)]), "链接"),
        (dict(quotes=[A, WEB]), "截图"),
    ]:
        blocked(c, draft(c, **changes), msg)


def test_single_source_manager(client):
    c = client("zhangwei")
    path = draft(c, quotes=[B], single_reason="原厂独家授权")
    pending = action(c, c.get(path).json(), "submit")
    assert pending["total_steps"] == 2
    assert [s["approver"] for s in pending["steps"]] == ["executive", "finance"]
    assert client("sunming").get(path).json()["purchase"]["single_reason"] == "原厂独家授权"


@pytest.mark.parametrize("final", ["withdraw", "reject"])
def test_quote_files(client, final):
    c = client("chenjie")
    path = draft(c)
    other = upload(c, draft(c)).json()["attachments"][0]["id"]
    assert edit(c, path, quotes=[A, dict(WEB, attachment_id=other)]).status_code == 422
    doc = upload(c, path, "报价.pdf", pdf()).json()["attachments"][0]["id"]
    shot = upload(c, path, "截图.png").json()["attachments"][1]["id"]
    assert edit(c, path, quotes=[A, dict(WEB, attachment_id=doc)]).status_code == 200
    blocked(c, path, "截图")
    quotes = [dict(A, basis="", attachment_id=doc), dict(WEB, attachment_id=shot)]
    d = edit(c, path, quotes=quotes).json()
    removed = c.delete(f"{path}/attachments/{shot}?version={d['version']}").json()
    assert removed["purchase"]["quotes"][1]["attachment_id"] is None
    blocked(c, path, "截图")
    shot = upload(c, path, "截图.png").json()["attachments"][1]["id"]
    quotes[1]["attachment_id"] = shot
    pending = action(c, edit(c, path, quotes=quotes).json(), "submit")
    assert client("admin").get(f"{path}/attachments/{shot}/preview").status_code == 403
    if final == "withdraw":
        action(c, pending, final)
    else:
        action(client("zhangwei"), pending, final, comment="请补资料")
    original = c.get(path).json()
    copy = action(c, original, "reopen")
    assert copy["source_request_id"] == original["id"]
    ids = [q["attachment_id"] for q in copy["purchase"]["quotes"]]
    assert ids == [f["id"] for f in copy["attachments"]] and not set(ids) & {shot, doc}
    new = f"/api/requests/{copy['id']}"
    assert c.get(f"{new}/attachments/{ids[1]}/preview").content == PNG
    assert client("sunming").get(new).status_code == 403
    assert c.delete(f"{new}?version={copy['version']}").status_code == 204
    assert c.get(f"{path}/attachments/{shot}/download").content == PNG
    assert c.get(path).json() == original


def test_purchase_no_executive_rolls_back(client, db):
    c = client("chenjie")
    path = draft(c, quotes=[])
    blocked(c, path, "拟选")
    d = edit(c, path).json()
    db.execute("UPDATE users SET role = 'staff' WHERE id=7")
    assert c.post(path + "/submit", json={"version": d["version"]}).status_code == 409
    assert c.get(path).json() == d
    assert not db.execute("SELECT * FROM request_steps WHERE request_id=%s", (d["id"],)).fetchall()
