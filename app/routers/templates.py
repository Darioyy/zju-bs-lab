from fastapi import APIRouter

from ..deps import AdminUser, Conn, CurrentUser
from ..repositories import templates as repo
from ..responses import IdOut, TemplateOut, error_docs
from ..schemas import TemplateEdit, TemplateIn, TemplateStatus
from ..services import admin, templates

router = APIRouter(tags=["流程模板"], responses=error_docs(401, 403))


@router.get("/templates", response_model=list[TemplateOut])
def available(conn: Conn, user: CurrentUser):
    """当前部门可发起的流程。"""
    return repo.list_current(conn, user["department_id"] or 0)


@router.get("/admin/templates", response_model=list[TemplateOut])
def list_templates(conn: Conn, actor: AdminUser):
    return repo.list_current(conn)


@router.post("/admin/templates", response_model=IdOut, status_code=201, responses=error_docs(422))
def publish(body: TemplateIn, conn: Conn, actor: AdminUser):
    return {"id": admin.audited(conn, actor, "发布模板", "模板", None, templates.publish, body)}


@router.put("/admin/templates/{tid}", status_code=204, responses=error_docs(404, 409, 422))
def revise(tid: int, body: TemplateEdit, conn: Conn, actor: AdminUser):
    """发布新版本，不改变启停状态。"""
    admin.audited(conn, actor, "模板改版", "模板", tid, templates.publish, body, tid)


@router.put("/admin/templates/{tid}/status", status_code=204, responses=error_docs(404, 409, 422))
def toggle(tid: int, body: TemplateStatus, conn: Conn, actor: AdminUser):
    action = "启用模板" if body.enabled else "停用模板"
    admin.audited(conn, actor, action, "模板", tid, templates.toggle, tid, body)
