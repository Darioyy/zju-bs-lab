"""跨单重复预警只返回本单附件编号，页面提醒只读本人数据。"""

import pytest

from test_attachments import pdf, upload
from test_expense import ITEM, draft, edit
from test_travel import action


def with_file(c, name):
    path = draft(c)
    attachment = upload(c, path, name).json()["attachments"][0]["id"]
    item = dict(ITEM, receipts=[{"attachment_id": attachment}])
    return edit(c, path, items=[item]).json(), attachment


def warnings(c, d):
    return c.get(f"/api/requests/{d['id']}").json()["expense"]["duplicate_attachment_ids"]


@pytest.mark.parametrize("final", ["approve", "reject", "withdraw"])
def test_duplicate_lifecycle(client, final):
    owner, manager, finance = map(client, ("chenjie", "zhangwei", "wangfang"))
    first, a = with_file(owner, "原票.png")
    second, b = with_file(owner, "改名.png")
    assert warnings(owner, second) == []
    sent = action(owner, first, "submit")
    assert warnings(owner, second) == [b]
    assert warnings(owner, sent) == []
    if final == "approve":
        action(finance, action(manager, sent, "approve"), "approve")
        assert warnings(owner, second) == [b]
        again = action(owner, second, "submit")
        assert warnings(finance, again) == [b]
        assert warnings(owner, sent) == [a]
        assert client("admin").get(f"/api/requests/{again['id']}").status_code == 403
    else:
        if final == "withdraw":
            action(owner, sent, "withdraw")
        else:
            action(manager, sent, "reject", comment="退回")
        assert warnings(owner, second) == []


def test_only_bound_same_content_counts(client):
    owner = client("chenjie")
    first, _ = with_file(owner, "同名.png")
    action(owner, first, "submit")
    path = draft(owner)
    upload(owner, path, "同名.png")  # 普通附件不参与比对
    file = upload(owner, path, "另一张.pdf", pdf()).json()["attachments"][-1]
    second = edit(owner, path, items=[dict(ITEM, receipts=[{"attachment_id": file["id"]}])]).json()
    assert warnings(owner, second) == []
    assert "content" not in file and "digest" not in file


def test_no_cross_account_lookup(client):
    owner, other = client("chenjie"), client("liuyang")
    one, _ = with_file(owner, "一.png")
    action(owner, one, "submit")
    two, b = with_file(other, "二.png")
    assert warnings(other, two) == []
    sent = action(other, two, "submit")
    assert warnings(other, sent) == []
    assert warnings(client("wangfang"), sent) == [b]
    assert owner.get(f"/api/requests/{sent['id']}").status_code == 403


def test_alerts_identify_viewer_and_follow_transitions(client):
    owner, manager = client("chenjie"), client("zhangwei")
    path = "/api/notifications/updates"
    assert client().get(path).status_code == 401
    before = manager.get(path).json()
    assert before["user_id"] == manager.get("/api/me").json()["id"]
    sent = action(owner, owner.get("/api/requests/6").json(), "submit")
    new = manager.get(path).json()
    assert new["todo"] == before["todo"] + 1
    assert new["unread"] == before["unread"] + 1
    assert new["items"][0]["request_id"] == 6 and new["items"][0]["active"]
    assert not any(n["request_id"] == 6 for n in owner.get(path).json()["items"])
    action(owner, sent, "withdraw")
    after = manager.get(path).json()
    assert after["todo"] == before["todo"]
    assert after["items"][0]["kind"] == "withdrawn"
    assert not any(n["active"] for n in after["items"] if n["request_id"] == 6)
