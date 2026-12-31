from typing import Annotated

from fastapi import APIRouter, Query

from ..deps import Conn, CurrentUser
from ..errors import NotFound
from ..repositories import notifications, requests
from ..responses import CountOut, Inbox, Updates, error_docs
from ..schemas import InboxQuery

router = APIRouter(prefix="/notifications", tags=["站内通知"], responses=error_docs(401))


@router.get("", response_model=Inbox)
def inbox(conn: Conn, user: CurrentUser, query: Annotated[InboxQuery, Query()]):
    """本人的通知，按时间倒序。active 仅在该待办仍有效时为真。"""
    return notifications.inbox(conn, user["id"], query)


@router.get("/updates", response_model=Updates)
def updates(conn: Conn, user: CurrentUser):
    """打开页面期间同步最近通知和两项计数，带回实际登录身份供页面核对。"""
    return {**notifications.inbox(conn, user["id"], InboxQuery(size=10)),
            "user_id": user["id"], "todo": requests.count_todo(conn, user)}


@router.get("/count", response_model=CountOut)
def count(conn: Conn, user: CurrentUser):
    """本人的未读通知数。"""
    return {"count": notifications.unread_count(conn, user["id"])}


@router.post("/{notice_id}/read", status_code=204, responses=error_docs(404))
def mark_read(notice_id: int, conn: Conn, user: CurrentUser):
    """标记本人通知已读，重复操作保留首次阅读时间。"""
    if not notifications.mark_read(conn, user["id"], notice_id):
        raise NotFound("通知不存在")
