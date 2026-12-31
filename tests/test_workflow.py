"""状态机和权限规则的测试，不需要数据库。"""

from datetime import datetime, timezone

import pytest

from app.errors import Conflict
from app.workflow import (allowed_actions, approvers, can_approve, can_view,
                          check_status, transition)

NOW = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)

# 部门：研发部，经理 id=2。财务 id=4，管理员 id=1，普通员工 id=5、6
ADMIN = {"id": 1, "role": "admin"}
MANAGER = {"id": 2, "role": "staff"}
FINANCE = {"id": 4, "role": "finance"}
STAFF = {"id": 5, "role": "staff"}
OTHER = {"id": 6, "role": "staff"}


def make_request(**kw):
    req = {"id": 1, "type": "expense", "applicant_id": 5, "manager_id": 2,
           "status": "pending", "round": 1, "total_steps": 2, "current_step": 1}
    req["steps"] = [{"step": 1, "approver_id": 2}]
    if kw.get("type", "expense") == "expense":
        req["steps"].append({"step": 2, "approver_id": 4})
    req.update(kw)
    return req


# 状态机 ----------------------------------------------------------------

def test_submit_starts_from_step_one():
    req = make_request(type="leave", status="draft", round=0, total_steps=None, current_step=None)
    changes = transition(req, "submit", NOW)
    assert changes["status"] == "pending"
    assert changes["round"] == 1
    assert changes["total_steps"] == 1
    assert changes["current_step"] == 1


def test_expense_needs_two_steps():
    req = make_request(status="draft", round=0, total_steps=None, current_step=None)
    assert transition(req, "submit", NOW)["total_steps"] == 2


def test_approve_moves_to_next_step():
    assert transition(make_request(current_step=1), "approve", NOW) == {"current_step": 2}


def test_approve_last_step_finishes():
    changes = transition(make_request(current_step=2), "approve", NOW)
    assert changes == {"status": "approved", "current_step": None, "finished_at": NOW}


def test_resubmit_after_reject_starts_new_round():
    req = make_request(status="draft", round=1, current_step=None)
    changes = transition(req, "submit", NOW)
    assert changes["round"] == 2
    assert changes["current_step"] == 1


@pytest.mark.parametrize("status, action", [
    ("approved", "reject"),
    ("approved", "withdraw"),
    ("draft", "approve"),
    ("rejected", "approve"),
    ("pending", "edit"),
    ("pending", "submit"),
    ("withdrawn", "submit"),
    ("approved", "reopen"),
])
def test_illegal_transitions_are_rejected(status, action):
    with pytest.raises(Conflict):
        check_status(make_request(status=status), action)


# 谁能审批 --------------------------------------------------------------

def test_manager_approves_step_one():
    assert can_approve(MANAGER, make_request(current_step=1))


def test_finance_cannot_approve_step_one():
    assert not can_approve(FINANCE, make_request(current_step=1))


def test_finance_approves_step_two():
    assert can_approve(FINANCE, make_request(current_step=2))


def test_manager_cannot_approve_step_two():
    assert not can_approve(MANAGER, make_request(current_step=2))


def test_cannot_approve_own_request():
    # 经理自己请假，第 1 级的审批人按规则是他自己
    req = make_request(type="leave", applicant_id=2, total_steps=1)
    assert not can_approve(MANAGER, req)
    assert not can_approve(ADMIN, req)


def test_finance_cannot_approve_own_expense():
    assert not can_approve(FINANCE, make_request(applicant_id=4, current_step=2))


def test_nobody_approves_finished_request():
    req = make_request(status="approved", current_step=None)
    assert not can_approve(ADMIN, req)
    assert not can_approve(MANAGER, req)


def test_department_without_manager():
    req = make_request(manager_id=None, steps=[])
    assert not can_approve(MANAGER, req)
    assert not can_approve(STAFF, req)
    assert not can_approve(ADMIN, req)


# 每一级由谁审（详情页的流程条） ------------------------------------------

def test_approvers_by_type():
    assert approvers(make_request()) == ["manager", "finance"]
    assert approvers(make_request(type="leave", total_steps=1)) == ["manager"]


def test_manager_own_request_goes_to_executive():
    req = make_request(type="leave", applicant_id=2, total_steps=1)
    assert approvers(req) == ["executive"]


def test_no_manager_does_not_grant_admin():
    assert approvers(make_request(manager_id=None)) == ["manager", "finance"]


def test_draft_shows_steps_after_submit():
    # 没提交过的草稿还没有 total_steps，按类型算
    req = make_request(status="draft", round=0, total_steps=None, current_step=None)
    assert approvers(req) == ["manager", "finance"]


def test_finished_request_keeps_its_steps():
    for status in ["approved", "rejected", "withdrawn"]:
        assert approvers(make_request(status=status, current_step=None)) == ["manager", "finance"]


def test_unassigned_finance_cannot_approve():
    assert not can_approve({"id": 8, "role": "finance"}, make_request(current_step=2))


def test_no_third_step():
    assert not can_approve(FINANCE, make_request(current_step=3))


# 谁能看 ----------------------------------------------------------------

def test_draft_only_visible_to_applicant():
    req = make_request(status="draft", current_step=None)
    assert can_view(STAFF, req)
    assert not can_view(MANAGER, req)
    assert not can_view(ADMIN, req)


def test_other_staff_cannot_view():
    assert not can_view(OTHER, make_request())


def test_finance_sees_expense_but_not_leave():
    assert can_view(FINANCE, make_request(type="expense"))
    assert not can_view(FINANCE, make_request(type="leave", total_steps=1))


def test_former_approver_can_view():
    # 张伟审过第 1 级以后，部门经理换成了别人
    req = make_request(manager_id=6, current_step=2, approver_ids=[2])
    assert can_view(MANAGER, req)
    assert not can_view(MANAGER, make_request(manager_id=6, current_step=2, steps=[]))


def test_former_approver_cannot_view_draft():
    # 驳回以后申请人改回草稿，草稿仍然只有申请人能看
    req = make_request(status="draft", current_step=None, approver_ids=[2])
    assert not can_view(MANAGER, req)


# 详情页按钮 ------------------------------------------------------------

def test_actions_for_applicant():
    assert allowed_actions(STAFF, make_request(status="draft", current_step=None)) == ["edit", "delete", "submit"]
    assert allowed_actions(STAFF, make_request(status="pending")) == ["withdraw"]
    assert allowed_actions(STAFF, make_request(status="rejected", current_step=None)) == ["reopen"]
    assert allowed_actions(STAFF, make_request(status="approved", current_step=None)) == []


def test_actions_for_approver():
    assert allowed_actions(MANAGER, make_request(current_step=1)) == ["approve", "reject"]
    assert allowed_actions(MANAGER, make_request(current_step=2)) == []
