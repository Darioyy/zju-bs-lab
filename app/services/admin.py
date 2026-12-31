"""管理部门和用户。调用这里的函数前，路由已经确认当前用户是管理员（deps.AdminUser）。

规则本身在 accounts.py 里，这里负责查出规则要用的数据、抛出对应的错误、写库。
"""

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg import errors as pg_errors

from .. import accounts, security
from ..errors import Conflict, Invalid, NotFound
from ..repositories import departments, login_failures, sessions, users
from ..schemas import DepartmentEdit, UserCreate, UserEdit


# 部门 ------------------------------------------------------------------

def list_departments(conn: Connection) -> list[dict]:
    return departments.list_all(conn)


def create_department(conn: Connection, name: str) -> int:
    """新部门还没有人，经理等调人进来以后再指定。"""
    try:
        return departments.insert(conn, name)
    except pg_errors.UniqueViolation:
        raise Invalid({"name": "已经有同名的部门"}) from None


def update_department(conn: Connection, department_id: int, data: DepartmentEdit) -> None:
    dept = departments.get(conn, department_id)
    if dept is None:
        raise NotFound("部门不存在")
    if data.manager_id is not None:
        error = accounts.manager_error(dept, users.get(conn, data.manager_id))
        if error:
            raise Invalid({"manager_id": error})
    try:
        departments.update(conn, department_id, data.name, data.manager_id)
    except pg_errors.UniqueViolation:
        raise Invalid({"name": "已经有同名的部门"}) from None


# 用户 ------------------------------------------------------------------

def list_users(conn: Connection) -> list[dict]:
    return users.list_all(conn)


def create_user(conn: Connection, admin: dict, data: UserCreate) -> int:
    _check_user(conn, admin, data)
    if users.get_by_username(conn, data.username) is not None:
        raise Invalid({"username": "用户名已存在"})
    try:
        return users.insert(conn, data.username, data.display_name,
                            security.hash_password(data.password),
                            data.role, data.department_id, data.extra_roles)
    except pg_errors.UniqueViolation:
        # 上面查过不存在，两个请求同时建同一个用户名时才会走到这里
        raise Invalid({"username": "用户名已存在"}) from None


def update_user(conn: Connection, admin: dict, user_id: int, data: UserEdit) -> None:
    target = _get_user(conn, user_id)
    _check_user(conn, admin, data, target)
    users.update(conn, user_id, data.display_name, data.role, data.department_id, data.extra_roles)


def set_active(conn: Connection, admin: dict, user_id: int, active: bool) -> None:
    """停用或启用。停用只做标记不删记录，审批记录里还要显示这个人的名字。"""
    target = _get_user(conn, user_id)
    if target["pending"]:
        raise Conflict("请先确认注册")
    if not active:
        error = accounts.deactivate_error(admin, target, departments.managed_by(conn, user_id))
        if error:
            raise Conflict(error)
        if conn.execute("""
            SELECT 1 FROM request_steps s JOIN requests r ON r.id = s.request_id
            WHERE r.status = 'pending' AND s.step >= r.current_step AND s.approver_id = %s
        """, (user_id,)).fetchone():
            raise Conflict("该用户还有未完成的审批节点，暂不能停用")
    with conn.transaction():
        users.set_active(conn, user_id, active)
        if not active:
            sessions.delete_by_user(conn, user_id)


def reset_password(conn: Connection, user_id: int, password: str) -> None:
    """重置后原来登录的地方都要重新登录。输错密码被锁的也一并解锁。"""
    target = _get_user(conn, user_id)
    with conn.transaction():
        users.set_password(conn, user_id, security.hash_password(password))
        sessions.delete_by_user(conn, user_id)
        login_failures.clear(conn, target["username"])


# 内部函数 --------------------------------------------------------------

def _get_user(conn: Connection, user_id: int) -> dict:
    user = users.get(conn, user_id)
    if user is None:
        raise NotFound("用户不存在")
    return user


def _check_user(conn: Connection, admin: dict, data: UserEdit, target: dict | None = None) -> None:
    managed = departments.managed_by(conn, target["id"]) if target else None
    if target and target["pending"]:
        raise Conflict("请先确认注册")
    if data.role in data.extra_roles or len(set(data.extra_roles)) != len(data.extra_roles):
        raise Invalid({"role": "角色不能重复"})
    errors = accounts.user_errors(admin, data.role, data.department_id, target, managed)
    if data.department_id is not None and departments.get(conn, data.department_id) is None:
        errors["department_id"] = "部门不存在"
    if errors:
        raise Invalid(errors)


def confirm(conn: Connection, user_id: int) -> None:
    row = conn.execute("""
        UPDATE users SET pending = false, is_active = true WHERE id = %s AND pending
        RETURNING id
    """, (user_id,)).fetchone()
    if not row:
        raise Conflict("该用户不在待确认列表")


def _snapshot(conn: Connection, kind: str, target_id: int) -> dict:
    # 白名单字段，避免密码、会话等被写入日志。
    if kind == "用户":
        query = """SELECT username, display_name, department_id, role, extra_roles, pending, is_active
                   FROM users WHERE id = %s FOR UPDATE"""
    elif kind == "模板":
        query = """SELECT t.revision, t.enabled, v.name, v.department_id FROM templates t
                   JOIN template_versions v ON (t.id, t.revision) = (v.template_id, v.revision)
                   WHERE t.id = %s FOR UPDATE OF t"""
    else:
        query = "SELECT name, manager_id FROM departments WHERE id = %s FOR UPDATE"
    return conn.execute(query, (target_id,)).fetchone() or {}


def audited(conn: Connection, actor: dict, action: str, kind: str, target_id: int | None,
            operation, *args):
    """与管理变更同一事务写入前后状态。创建时从业务返回值取新编号。"""
    with conn.transaction():
        before = _snapshot(conn, kind, target_id) if target_id else {}
        result = operation(conn, *args)
        object_id = target_id if target_id is not None else result
        after = _snapshot(conn, kind, object_id)
        conn.execute("""
            INSERT INTO admin_audit(actor_id, action, target, changes) VALUES (%s, %s, %s, %s)
        """, (actor["id"], action, f"{kind} #{object_id}", Jsonb({"before": before, "after": after})))
        return result


def audit_log(conn: Connection) -> list[dict]:
    return conn.execute("""
        SELECT u.username AS actor, a.action, a.target, a.changes, a.created_at
        FROM admin_audit a JOIN users u ON u.id = a.actor_id ORDER BY a.id DESC LIMIT 100
    """).fetchall()
