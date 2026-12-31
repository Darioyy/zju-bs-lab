"""响应体的格式，也就是接口的输出契约。

路由上写了 response_model，FastAPI 会做两件事：
1. 按这里的字段过滤返回值，没写的字段（例如 client_key、password_hash）不会发给前端；
2. 把结构写进 /docs，看接口文档就知道每个接口返回什么。

请假天数返回 JSON 数字，各类金额返回精确的十进制字符串。日期时间按 ISO 8601 输出。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from .schemas import CustomIn, ExpenseIn, PurchaseIn, PurchaseItem, RequestType, Status, TemplateIn

Role = Literal["staff", "finance", "admin", "executive"]


# 通用 ------------------------------------------------------------------

class FieldError(BaseModel):
    loc: list[str | int]  # 出错的位置，例如 ["body", "leave", "end_date"]
    msg: str


class ErrorOut(BaseModel):
    """所有错误的返回格式：一般错误是一句话；输入错误（422）是字段错误的列表。"""

    detail: str | list[FieldError]


def error_docs(*codes: int) -> dict:
    """路由的 responses 参数用：在 /docs 里列出可能返回的错误码和含义。"""
    text = {
        401: "没有登录，或登录已过期",
        403: "登录了但没有权限",
        404: "不存在",
        409: "状态不允许这个操作，或已被别人改过（带上最新的 version 重试）",
        422: "输入不合法，detail 里逐个列出出错的字段",
    }
    return {code: {"model": ErrorOut, "description": text[code]} for code in codes}


class IdOut(BaseModel):
    id: int


class CountOut(BaseModel):
    count: int


class Notice(BaseModel):
    id: int
    request_id: int
    title: str
    kind: Literal["todo", "approved", "rejected", "withdrawn"]
    step: int
    active: bool
    created_at: datetime
    read_at: datetime | None


class Inbox(BaseModel):
    items: list[Notice]
    total: int
    unread: int


class Updates(Inbox):
    user_id: int
    todo: int


class DepartmentStats(BaseModel):
    name: str
    statuses: dict[Status, int]
    types: dict[RequestType, int]
    amounts: dict[Literal["expense", "purchase", "travel"], str]


class Statistics(BaseModel):
    mine: dict[Status, int]
    todo: int
    department: DepartmentStats | None


class HealthOut(BaseModel):
    status: Literal["ok", "db_unavailable"]


# 登录 ------------------------------------------------------------------

class UserOut(BaseModel):
    """当前登录的用户。"""

    id: int
    username: str
    display_name: str
    role: Role
    email: str | None
    extra_roles: list[str]
    department_name: str | None
    department_id: int | None


# 申请单 ----------------------------------------------------------------

class RequestSummary(BaseModel):
    """列表里的一张单据。"""

    id: int
    type: RequestType
    title: str
    status: Status
    applicant_id: int
    applicant_name: str
    department_id: int
    department_name: str
    manager_id: int | None    # 申请人所在部门的经理，第 1 级审批人
    round: int                # 第几次提交
    total_steps: int | None   # 一共几级，提交时确定
    current_step: int | None  # 审批中时等第几级
    version: int              # 修改类操作要带上，单据被别人改过时返回 409
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    finished_at: datetime | None


class DoneSummary(RequestSummary):
    """我审批过的一张单据，带上我最后一次审批的结论和时间。"""

    my_decision: Literal["approve", "reject"]
    my_decided_at: datetime


class LeaveOut(BaseModel):
    kind: Literal["annual", "sick", "personal"]
    start_date: date
    end_date: date
    days: float
    reason: str


class ExpenseLink(BaseModel):
    id: int
    type: Literal["travel", "purchase"]
    title: str
    budget: Decimal
    origin: str | None
    destination: str | None
    start_at: datetime | None
    end_at: datetime | None
    days: int | None
    purpose: str
    arrival_date: date | None


class ExpenseOut(ExpenseIn):
    amount: Decimal
    linked: ExpenseLink | None
    duplicate_attachment_ids: list[int]


class TravelOut(BaseModel):
    origin: str
    destination: str
    start_at: datetime
    end_at: datetime
    days: int
    purpose: str
    companions: str
    transport: str
    budget: Decimal  # 保留精确的两位小数，以字符串输出


class PurchaseItemOut(PurchaseItem):
    subtotal: Decimal


class PurchaseOut(PurchaseIn):
    items: list[PurchaseItemOut]
    total: Decimal


class ApprovalOut(BaseModel):
    """一条审批记录。"""

    round: int
    step: int
    decision: Literal["approve", "reject"]
    comment: str
    created_at: datetime
    approver_name: str
    approver_role: Role


class StepOut(BaseModel):
    """流程条上的一级：本来该谁审。"""

    step: int
    approver: Literal["manager", "finance", "executive", "user"]
    approver_name: str | None  # 草稿未确定时可为空


Action = Literal["edit", "delete", "submit", "withdraw", "reopen", "approve", "reject"]


class AttachmentOut(BaseModel):
    id: int
    filename: str
    media_type: str
    size: int
    uploader_id: int
    uploader_name: str
    uploaded_at: datetime


class TemplateOut(TemplateIn):
    id: int
    revision: int
    version: int
    enabled: bool


class CustomOut(CustomIn):
    template: TemplateIn


class RequestDetail(RequestSummary):
    """单据详情。按类型返回对应的一份明细。"""

    leave: LeaveOut | None = None
    expense: ExpenseOut | None = None
    travel: TravelOut | None = None
    purchase: PurchaseOut | None = None
    custom: CustomOut | None = None
    attachments: list[AttachmentOut]
    approvals: list[ApprovalOut]  # 所有轮次的审批记录
    source_request_id: int | None
    steps: list[StepOut]
    actions: list[Action]         # 当前用户在这张单上能做的操作，页面据此显示按钮


# 管理 ------------------------------------------------------------------

class DepartmentOut(BaseModel):
    id: int
    name: str
    manager_id: int | None
    manager_name: str | None
    member_count: int  # 在职人数


class RegistrationDepartment(BaseModel):
    id: int
    name: str


class AuditOut(BaseModel):
    actor: str
    action: str
    target: str
    changes: dict
    created_at: datetime


class AdminUserOut(UserOut):
    pending: bool
    is_active: bool
    created_at: datetime
    manages: str | None  # 担任经理的部门名，不是经理为 null
