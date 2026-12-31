from psycopg import Connection, errors

from .. import config, security
from ..errors import Invalid, TooManyAttempts, Unauthorized
from ..repositories import login_failures, sessions, users
from ..schemas import RegistrationIn

# 用户名不存在时也算一次哈希，让两种失败的耗时差不多，
# 别人就没法靠响应快慢判断某个用户名存不存在
DUMMY_HASH = security.hash_password("dummy")

# 同一个用户名连续输错 MAX_FAILURES 次，锁 LOCK_MINUTES 分钟
MAX_FAILURES = 5
LOCK_MINUTES = 15


def public(user: dict) -> dict:
    """返回给前端的用户信息，不带密码哈希。"""
    return {k: user[k] for k in ("id", "username", "display_name", "role", "department_id",
                                  "department_name", "email", "extra_roles")}


def _locked(seconds: int) -> TooManyAttempts:
    minutes = -(-seconds // 60)  # 向上取整，剩 30 秒也说 1 分钟
    return TooManyAttempts(f"密码错误次数过多，请 {minutes} 分钟后再试", seconds)


def login(conn: Connection, username: str, password: str) -> tuple[dict, str]:
    # 锁定期间不验证密码：就算这次输对了也不让进，不然锁定挡不住一直猜
    seconds = login_failures.locked_seconds(conn, username)
    if seconds:
        raise _locked(seconds)

    user = users.get_by_username(conn, username)
    if user is None:
        security.verify_password(password, DUMMY_HASH)
        ok = False
    else:
        ok = security.verify_password(password, user["password_hash"]) and user["is_active"]
    if not ok:
        if login_failures.record(conn, username, MAX_FAILURES, LOCK_MINUTES):
            raise _locked(LOCK_MINUTES * 60)
        raise Unauthorized("用户名或密码错误")

    token = security.new_token()
    with conn.transaction():
        login_failures.clear(conn, username)
        sessions.delete_expired(conn)
        sessions.create(conn, security.token_hash(token), user["id"], config.SESSION_HOURS)
    return public(user), token


def logout(conn: Connection, token: str) -> None:
    sessions.delete(conn, security.token_hash(token))


def change_password(conn: Connection, user: dict, token: str,
                    old_password: str, new_password: str) -> None:
    """用户自己改密码。改完别处登录的都要重新登录，当前这个浏览器保持登录。"""
    stored = users.get_by_username(conn, user["username"])
    if not security.verify_password(old_password, stored["password_hash"]):
        raise Invalid({"old_password": "原密码不对"})
    with conn.transaction():
        users.set_password(conn, user["id"], security.hash_password(new_password))
        sessions.delete_others(conn, user["id"], security.token_hash(token))


def register(conn: Connection, data: RegistrationIn) -> dict:
    try:
        return conn.execute("""
            INSERT INTO users(username, display_name, email, password_hash, department_id, pending, is_active)
            VALUES (%s, %s, %s, %s, %s, true, false) RETURNING id
        """, (data.username, data.display_name, data.email, security.hash_password(data.password),
              data.department_id)).fetchone()
    except errors.UniqueViolation as exc:
        field = "email" if exc.diag.constraint_name == "users_email_key" else "username"
        raise Invalid({field: "已经注册"}) from None
    except errors.ForeignKeyViolation:
        raise Invalid({"department_id": "部门不存在"}) from None
