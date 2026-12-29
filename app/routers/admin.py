from fastapi import APIRouter

from ..deps import AdminUser, Conn
from ..responses import AdminUserOut, DepartmentOut, IdOut, error_docs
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
    return {"id": service.create_department(conn, body.name)}


@router.put("/departments/{department_id}", status_code=204, responses=error_docs(404, 422))
def update_department(department_id: int, body: DepartmentEdit, conn: Conn, admin: AdminUser):
    """改名、指定经理。经理必须是本部门在职的人。"""
    service.update_department(conn, department_id, body)


@router.get("/users", response_model=list[AdminUserOut])
def list_users(conn: Conn, admin: AdminUser):
    """用户列表，不含密码哈希。"""
    return service.list_users(conn)


@router.post("/users", status_code=201, response_model=IdOut, responses=error_docs(422))
def create_user(body: UserCreate, conn: Conn, admin: AdminUser):
    """新建用户。账号建好后不能改。"""
    return {"id": service.create_user(conn, admin, body)}


@router.put("/users/{user_id}", status_code=204, responses=error_docs(404, 422))
def update_user(user_id: int, body: UserEdit, conn: Conn, admin: AdminUser):
    """改姓名、角色、部门。"""
    service.update_user(conn, admin, user_id, body)


@router.post("/users/{user_id}/deactivate", status_code=204, responses=error_docs(404, 409))
def deactivate(user_id: int, conn: Conn, admin: AdminUser):
    """停用：不能登录，已登录的地方立即失效。部门经理要先换掉才能停用。"""
    service.set_active(conn, admin, user_id, False)


@router.post("/users/{user_id}/activate", status_code=204, responses=error_docs(404))
def activate(user_id: int, conn: Conn, admin: AdminUser):
    """启用。"""
    service.set_active(conn, admin, user_id, True)


@router.post("/users/{user_id}/password", status_code=204, responses=error_docs(404, 422))
def reset_password(user_id: int, body: PasswordIn, conn: Conn, admin: AdminUser):
    """重置密码，这个用户已登录的地方都要重新登录。"""
    service.reset_password(conn, user_id, body.password)
