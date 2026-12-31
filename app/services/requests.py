"""申请单的业务逻辑。

每个修改操作的检查顺序都一样：
1. 单据存在吗（404），当前用户看得到吗（403）
2. 当前状态允许这个操作吗（409）
3. 当前用户有资格做这个操作吗（403）
4. 写库时带上版本号，被别人抢先改过就失败（409）
"""

from psycopg import Connection

from .. import validation, workflow
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..repositories import approvals, attachments, expenses, notifications, purchases
from ..repositories import requests as repo
from ..repositories import templates as template_repo
from ..schemas import RequestBody, RequestCreate, RequestEdit
from . import expense, purchase, templates

DETAIL_NAME = {"leave": "请假", "expense": "报销", "travel": "差旅", "purchase": "采购", "custom": "自定义申请"}


# 查询 ------------------------------------------------------------------

def list_mine(conn: Connection, user: dict, status: str | None) -> list[dict]:
    if status and status not in workflow.STATUS_TEXT:
        raise Invalid({"status": "没有这个状态"})
    return repo.list_by_applicant(conn, user["id"], status)


def expense_links(conn: Connection, user: dict) -> list[dict]:
    return expenses.links(conn, user["id"])


def list_todo(conn: Connection, user: dict) -> list[dict]:
    return repo.list_todo(conn, user)


def count_todo(conn: Connection, user: dict) -> int:
    return repo.count_todo(conn, user)


def list_done(conn: Connection, user: dict) -> list[dict]:
    return repo.list_done(conn, user["id"])


def get_detail(conn: Connection, user: dict, request_id: int) -> dict:
    req = load_visible(conn, user, request_id)
    getter = {"leave": repo.get_leave, "expense": expenses.get, "travel": repo.get_travel,
              "purchase": purchases.get, "custom": template_repo.get}
    req[req["type"]] = getter[req["type"]](conn, request_id)
    req["approvals"] = approvals.list_by_request(conn, request_id)
    req["attachments"] = attachments.list_metadata(conn, request_id)
    if req["status"] == "draft":
        req["steps"] = [{"step": i, "approver": kind, "approver_name": None}
                        for i, kind in enumerate(workflow.approvers(req), 1)]
    req["actions"] = workflow.allowed_actions(user, req)
    del req["client_key"]
    return req


# 申请人的操作 ----------------------------------------------------------

def create(conn: Connection, user: dict, data: RequestCreate) -> int:
    if user["department_id"] is None:
        raise Forbidden("管理员不属于任何部门，不能提交申请")
    _check_body(data.type, data)

    with conn.transaction():
        request_id = repo.insert(conn, user["id"], user["department_id"],
                                 data.type, data.title, data.client_key)
        if request_id is None:
            # 这个 client_key 已经建过单子了（重复提交），直接返回那一张
            return repo.find_by_client_key(conn, user["id"], data.client_key)
        _save_body(conn, request_id, data.type, data)
    return request_id


def update(conn: Connection, user: dict, request_id: int, data: RequestEdit) -> dict:
    req = load_visible(conn, user, request_id)
    workflow.check_status(req, "edit")
    _require_applicant(user, req, "edit")
    _check_body(req["type"], data)

    with conn.transaction():
        _save_fields(conn, req, data.version, {"title": data.title})
        _save_body(conn, request_id, req["type"], data)
    return get_detail(conn, user, request_id)


def touch_draft(conn: Connection, user: dict, request_id: int, version: int) -> None:
    """附件增删在同一事务先更新版本、锁定申请，防止并发提交或超额。"""
    req = load_visible(conn, user, request_id)
    workflow.check_status(req, "edit")
    _require_applicant(user, req, "edit")
    _save_fields(conn, req, version, {})


def delete(conn: Connection, user: dict, request_id: int, version: int) -> None:
    req = load_visible(conn, user, request_id)
    workflow.check_status(req, "delete")
    _require_applicant(user, req, "delete")
    if not repo.delete_draft(conn, request_id, version):
        raise Conflict("单据已被修改，请刷新后再操作")


def change_status(conn: Connection, user: dict, request_id: int,
                  version: int, action: str) -> dict:
    req = load_visible(conn, user, request_id)
    workflow.check_status(req, action)
    _require_applicant(user, req, action)
    with conn.transaction():
        if action == "reopen":
            if version != req["version"]:
                raise Conflict("申请已变化，请刷新")
            if not user["department_id"]:
                raise Forbidden("请先确认所属部门")
            request_id, file_ids = repo.copy_application(conn, req, user["department_id"])
            if req["type"] == "custom" and file_ids is not None:
                templates.copy(conn, req["id"], request_id, user["department_id"], file_ids)
        else:
            if action == "submit":
                _lock_department(conn, req)
                if req["type"] == "custom":
                    req["custom"], req["people"] = templates.prepare(conn, req)
            _save_fields(conn, req, version, workflow.transition(req, action))
            if action == "submit":
                if req["type"] == "purchase":
                    purchase.validate_submission(conn, request_id)
                if req["type"] == "expense":
                    expense.validate_submission(conn, request_id)
                _freeze_steps(conn, req)
            notifications.record(conn, request_id, req["current_step"])
    return get_detail(conn, user, request_id)


def decide(conn: Connection, user: dict, request_id: int,
           version: int, decision: str, comment: str) -> dict:
    """通过或驳回当前这一级。decision 是 "approve" 或 "reject"。"""
    req = load_visible(conn, user, request_id)
    workflow.check_status(req, decision)
    if not workflow.can_approve(user, req):
        if workflow.is_applicant(user, req):
            raise Forbidden("不能审批自己的申请")
        raise Forbidden("你不是这一级的审批人")
    if decision == "reject" and not comment:
        raise Invalid({"comment": "驳回必须填写理由"})

    # 改单据状态和写审批记录要么都成功，要么都不做
    with conn.transaction():
        _save_fields(conn, req, version, workflow.transition(req, decision))
        approvals.insert(conn, request_id, req["round"], req["current_step"],
                         user["id"], decision, comment)
        notifications.record(conn, request_id, req["current_step"])
    return get_detail(conn, user, request_id)


# 内部函数 --------------------------------------------------------------

def load_visible(conn: Connection, user: dict, request_id: int) -> dict:
    req = repo.get(conn, request_id)
    if req is None:
        raise NotFound("单据不存在")
    if not workflow.can_view(user, req):
        raise Forbidden("没有权限查看这张单据")
    return req


def _lock_department(conn: Connection, req: dict) -> None:
    """经理是否为申请人影响路径长度，计数和冻结节点前先锁定同一份配置。"""
    row = conn.execute("""
        SELECT d.manager_id, u.department_id FROM departments d, users u
        WHERE d.id = %s AND u.id = %s FOR SHARE
    """, (req["department_id"], req["applicant_id"])).fetchone()
    if row["department_id"] != req["department_id"]:
        raise Conflict("部门已变更，请在新部门重新申请")
    req["manager_id"] = row["manager_id"]


def _freeze_steps(conn: Connection, req: dict) -> None:
    if req["type"] == "custom":
        detail = req["custom"]
        nodes = detail["template"]["nodes"]
        for i, (node, person) in enumerate(zip(nodes, req["people"], strict=True), 1):
            source = "申请部门负责人" if node["rule"] == "manager" else "指定用户"
            rule = f"模板 #{detail['template_id']} v{detail['revision']} · {node['name']} · {source}"
            repo.store_step(conn, req["id"], i, node["rule"], person, rule)
        return
    rules = {"manager": "申请部门负责人", "executive": "负责人本人申请，转企业负责人",
             "finance": "财务审核"}
    if req["type"] == "purchase" and req["manager_id"] != req["applicant_id"]:
        rules["executive"] = "采购终审"
    for i, kind in enumerate(workflow.approvers(req), 1):
        person = repo.resolve_person(conn, kind, req["applicant_id"], req["manager_id"])
        if not person:
            raise Conflict(f"第 {i} 级缺少可用审批人（{rules[kind]}），请联系管理员")
        rule = f"顺序审批 v1 · {rules[kind]}"
        if kind != "manager":
            rule += " · 在职非本人，按用户编号升序取首人"
        repo.store_step(conn, req["id"], i, kind, person, rule)


def _require_applicant(user: dict, req: dict, action: str) -> None:
    if not workflow.is_applicant(user, req):
        raise Forbidden(f"只有申请人本人可以{workflow.ACTION_TEXT[action]}")


def _save_fields(conn: Connection, req: dict, version: int, changes: dict) -> None:
    """version 是页面上看到的版本号。

    前面的检查都是对着读出来的 req 做的，所以写库用 req 的版本号：
    读出来以后有人改过就更新不到。页面上的版本号只用来判断用户看到的是不是最新的。
    """
    if version != req["version"]:
        raise Conflict("单据已被修改，请刷新后再操作")
    if repo.update_fields(conn, req["id"], req["version"], changes) is None:
        raise Conflict("单据已被修改，请刷新后再操作")


def _check_body(type_: str, data: RequestBody) -> None:
    """单据类型和明细要对得上，再检查跨字段的规则。"""
    detail = getattr(data, type_)
    if detail is None:
        raise Invalid({type_: f"请填写{DETAIL_NAME[type_]}信息"})
    for other in DETAIL_NAME:
        if other != type_ and getattr(data, other) is not None:
            raise Invalid({other: f"{DETAIL_NAME[type_]}单不能带{DETAIL_NAME[other]}信息"})
    if type_ == "travel" and detail.end_at < detail.start_at:
        raise Invalid({"travel.end_at": "结束时间不能早于开始时间"})
    if type_ == "leave":
        errors = validation.leave_errors(detail.start_date, detail.end_date, detail.days)
        if errors:
            raise Invalid({f"leave.{field}": msg for field, msg in errors.items()})


def _save_body(conn: Connection, request_id: int, type_: str, data: RequestBody) -> None:
    if type_ == "custom":
        templates.save(conn, request_id, data.custom)
        return
    if type_ == "purchase":
        purchase.check_files(conn, request_id, data.purchase.quotes)
        purchases.save(conn, request_id, data.purchase)
        return
    if type_ == "expense":
        expense.validate(conn, request_id, data.expense)
        expenses.save(conn, request_id, data.expense)
        return
    saver = {"leave": repo.save_leave, "travel": repo.save_travel}
    saver[type_](conn, request_id, getattr(data, type_))
