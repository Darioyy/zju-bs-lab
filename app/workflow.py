"""草稿按当前配置预览。提交后只按冻结的节点授权。"""

from datetime import datetime, timezone

from .errors import Conflict

STATUS_TEXT = {
    "draft": "草稿",
    "pending": "审批中",
    "approved": "已通过",
    "rejected": "已驳回",
    "withdrawn": "已撤回",
}

ACTION_TEXT = {
    "edit": "修改",
    "delete": "删除",
    "submit": "提交",
    "withdraw": "撤回",
    "reopen": "复制申请",
    "approve": "通过",
    "reject": "驳回",
}

# 每个操作只能在这些状态下做，对应 docs/requirements.md 3.1 的状态图
ALLOWED_FROM = {
    "edit": {"draft"},
    "delete": {"draft"},
    "submit": {"draft"},
    "withdraw": {"pending"},
    "reopen": {"rejected", "withdrawn"},
    "approve": {"pending"},
    "reject": {"pending"},
}

APPLICANT_ACTIONS = ("edit", "delete", "submit", "withdraw", "reopen")


def check_status(req: dict, action: str) -> None:
    if req["status"] not in ALLOWED_FROM[action]:
        status = STATUS_TEXT[req["status"]]
        raise Conflict(f"单据当前是“{status}”，不能{ACTION_TEXT[action]}")


def transition(req: dict, action: str, now: datetime | None = None) -> dict:
    """返回这次操作要写回 requests 表的字段。调用前先 check_status。"""
    now = now or datetime.now(timezone.utc)

    if action == "submit":
        return {
            "status": "pending",
            "round": req["round"] + 1,
            "total_steps": len(approvers(req)),
            "current_step": 1,
            "submitted_at": now,
            "finished_at": None,
        }
    if action == "approve":
        if req["current_step"] < req["total_steps"]:
            return {"current_step": req["current_step"] + 1}
        return {"status": "approved", "current_step": None, "finished_at": now}
    if action == "reject":
        return {"status": "rejected", "current_step": None, "finished_at": now}
    if action == "withdraw":
        return {"status": "withdrawn", "current_step": None, "finished_at": now}
    raise ValueError(f"未知操作 {action}")


def is_applicant(user: dict, req: dict) -> bool:
    return user["id"] == req["applicant_id"]


def approvers(req: dict) -> list[str]:
    """草稿的顺序规则。经理本人申请由企业负责人处理。"""
    if req["type"] == "custom":
        return [n["rule"] for n in req["custom"]["template"]["nodes"]]
    first = "executive" if req["manager_id"] == req["applicant_id"] else "manager"
    path = [first]
    if req["type"] != "leave":
        path.append("finance")
    if req["type"] == "purchase" and first != "executive":
        path.append("executive")
    return path


def can_approve(user: dict, req: dict) -> bool:
    return (req["status"] == "pending" and not is_applicant(user, req)
            and any(s["step"] == req["current_step"] and s["approver_id"] == user["id"]
                    for s in req["steps"]))


def can_view(user: dict, req: dict) -> bool:
    if is_applicant(user, req):
        return True
    return req["status"] != "draft" and any(s["approver_id"] == user["id"] for s in req["steps"])


def allowed_actions(user: dict, req: dict) -> list[str]:
    """详情页显示哪些按钮。后端每个操作还会再检查一遍，这里只管显示。"""
    actions = []
    if is_applicant(user, req):
        actions += [a for a in APPLICANT_ACTIONS if req["status"] in ALLOWED_FROM[a]]
    if can_approve(user, req):
        actions += ["approve", "reject"]
    return actions
