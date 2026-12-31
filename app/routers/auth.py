from typing import Annotated

from fastapi import APIRouter, Cookie, Response

from .. import config
from ..deps import SESSION_COOKIE, Conn, CurrentUser
from ..responses import RegistrationDepartment, IdOut, ErrorOut, UserOut, error_docs
from ..schemas import LoginIn, PasswordChangeIn, RegistrationIn
from ..services import auth as service

router = APIRouter(tags=["登录"])


LOCKED = {429: {"model": ErrorOut,
                "description": "同一个用户名连续输错 5 次密码，锁 15 分钟；响应头 Retry-After 是剩余秒数"}}


@router.post("/login", response_model=UserOut, responses={**error_docs(401, 422), **LOCKED})
def login(body: LoginIn, response: Response, conn: Conn):
    """登录成功后，登录状态放在 HttpOnly cookie 里，返回当前用户。

    连续输错 5 次锁 15 分钟，锁定期间不验证密码，直接返回 429。不存在的用户名也照样计数。
    """
    user, token = service.login(conn, body.username, body.password)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=config.SESSION_HOURS * 3600,
        httponly=True,   # JS 读不到，页面被注入脚本也偷不走
        samesite="lax",  # 别的网站发起的 POST 不带这个 cookie，防 CSRF
        secure=config.COOKIE_SECURE,
    )
    return user


@router.post("/logout", status_code=204)
def logout(response: Response, conn: Conn,
           session: Annotated[str | None, Cookie()] = None):
    """退出：删掉服务端的会话和浏览器里的 cookie。"""
    if session:
        service.logout(conn, session)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=UserOut, responses=error_docs(401))
def me(user: CurrentUser):
    """当前登录的用户。"""
    return user


@router.post("/me/password", status_code=204, responses=error_docs(401, 422))
def change_password(body: PasswordChangeIn, user: CurrentUser, conn: Conn,
                    session: Annotated[str | None, Cookie()] = None):
    """改自己的密码。原密码不对返回 422；改完其他地方的登录失效，当前这个保持登录。"""
    service.change_password(conn, user, session, body.old_password, body.new_password)


@router.get("/register/departments", response_model=list[RegistrationDepartment])
def registration_departments(conn: Conn):
    """注册时仅列出部门编号和名称。"""
    return conn.execute("SELECT id, name FROM departments ORDER BY id").fetchall()


@router.post("/register", status_code=201, response_model=IdOut, responses=error_docs(422))
def register(body: RegistrationIn, conn: Conn):
    """申请加入部门，待管理员确认后才可登录。"""
    return service.register(conn, body)
