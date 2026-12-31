from fastapi import APIRouter

from ..deps import AdminUser, Conn
from ..responses import AuditOut, AdminUserOut, DepartmentOut, IdOut, error_docs
from ..schemas import DepartmentEdit, DepartmentIn, PasswordIn, UserCreate, UserEdit
from ..services import admin as service

router = APIRouter(prefix="/admin", tags=["管理"], responses=error_docs(401, 403))


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(conn: Conn, admin: AdminUser):
    """部门列表，带经理姓名和在职人数。"""
    return service.list_departments(conn)


@router.post("/departments", status_code=201, response_model=IdOut, responses=error_docs(422))
def create_department(body: DepartmentIn, conn: Conn, admin: AdminUser):
    """新建部门，部门名不能重复。"""
    return {"id": service.audited(conn, admin, "新建部门", "部门", None,
                                  service.create_department, body.name)}


@router.put("/departments/{department_id}", status_code=204, responses=error_docs(404, 409, 422))
def update_department(department_id: int, body: DepartmentEdit, conn: Conn, admin: AdminUser):
    """改名、指定经理。经理必须是本部门在职的人。"""
    service.audited(conn, admin, "修改部门", "部门", department_id,
                    service.update_department, department_id, body)


@router.get("/users", response_model=list[AdminUserOut])
def list_users(conn: Conn, admin: AdminUser):
    """用户列表，不含密码哈希。"""
    return service.list_users(conn)


@router.post("/users", status_code=201, response_model=IdOut, responses=error_docs(422))
def create_user(body: UserCreate, conn: Conn, admin: AdminUser):
    """新建用户。账号建好后不能改。"""
    return {"id": service.audited(conn, admin, "新建用户", "用户", None,
                                  service.create_user, admin, body)}


@router.put("/users/{user_id}", status_code=204, responses=error_docs(404, 409, 422))
def update_user(user_id: int, body: UserEdit, conn: Conn, admin: AdminUser):
    """改姓名、角色、部门。"""
    service.audited(conn, admin, "修改用户", "用户", user_id,
                    service.update_user, admin, user_id, body)


@router.post("/users/{user_id}/deactivate", status_code=204, responses=error_docs(404, 409))
def deactivate(user_id: int, conn: Conn, admin: AdminUser):
    """停用：不能登录，已登录的地方立即失效。部门经理要先换掉才能停用。"""
    service.audited(conn, admin, "停用用户", "用户", user_id,
                    service.set_active, admin, user_id, False)


@router.post("/users/{user_id}/activate", status_code=204, responses=error_docs(404, 409))
def activate(user_id: int, conn: Conn, admin: AdminUser):
    """启用。"""
    service.audited(conn, admin, "启用用户", "用户", user_id,
                    service.set_active, admin, user_id, True)


@router.post("/users/{user_id}/password", status_code=204, responses=error_docs(404, 409, 422))
def reset_password(user_id: int, body: PasswordIn, conn: Conn, admin: AdminUser):
    """重置密码，这个用户已登录的地方都要重新登录。"""
    service.audited(conn, admin, "重置密码", "用户", user_id,
                    service.reset_password, user_id, body.password)


@router.post("/users/{user_id}/confirm", status_code=204, responses=error_docs(409))
def confirm(user_id: int, conn: Conn, admin: AdminUser):
    """确认申请的部门，按普通员工身份启用。"""
    service.audited(conn, admin, "确认注册", "用户", user_id, service.confirm, user_id)


@router.get("/audit", response_model=list[AuditOut])
def audit(conn: Conn, admin: AdminUser):
    """最近 100 条管理记录。"""
    return service.audit_log(conn)
