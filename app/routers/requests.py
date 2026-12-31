from typing import Annotated

from fastapi import APIRouter, Query, Response

from ..deps import Conn, CurrentUser
from ..repositories import requests as repo
from ..responses import CountOut, DoneSummary, ExpenseLink, IdOut, RequestDetail, RequestSummary, error_docs
from ..schemas import DecisionIn, ListQuery, RequestCreate, RequestEdit, VersionIn
from ..services import requests as service

router = APIRouter(prefix="/requests", tags=["申请单"], responses=error_docs(401))


Filters = Annotated[ListQuery, Query()]


def _page(conn, user, scope, query, response):
    rows, count = repo.list_page(conn, user["id"], scope, query)
    response.headers["X-Total-Count"] = str(count)
    return rows


@router.get("", response_model=list[RequestSummary], responses=error_docs(422))
def list_mine(conn: Conn, user: CurrentUser, query: Filters, response: Response):
    """本人申请，最近更新优先。日期按北京提交日（草稿按创建日），总数见 X-Total-Count。"""
    return _page(conn, user, "mine", query, response)


@router.get("/expense-links", response_model=list[ExpenseLink])
def expense_links(conn: Conn, user: CurrentUser):
    """本人已批准的差旅、采购摘要。"""
    return service.expense_links(conn, user)


@router.get("/todo", response_model=list[RequestSummary])
def list_todo(conn: Conn, user: CurrentUser, query: Filters, response: Response):
    """待我审批，先提交的排在前面。"""
    return _page(conn, user, "todo", query, response)


@router.get("/todo/count", response_model=CountOut)
def count_todo(conn: Conn, user: CurrentUser):
    """待我审批的数量，导航栏用。"""
    return {"count": service.count_todo(conn, user)}


@router.get("/done", response_model=list[DoneSummary])
def list_done(conn: Conn, user: CurrentUser, query: Filters, response: Response):
    """我审批过的单子，每张一行，最近审批的排在前面。"""
    return _page(conn, user, "done", query, response)


@router.post("", status_code=201, response_model=IdOut, responses=error_docs(403, 422))
def create(body: RequestCreate, conn: Conn, user: CurrentUser):
    """新建草稿。同一个 client_key 重复提交，返回第一次建好的那张单。"""
    return {"id": service.create(conn, user, body)}


@router.get("/{request_id}", response_model=RequestDetail, responses=error_docs(403, 404))
def get_detail(request_id: int, conn: Conn, user: CurrentUser):
    """单据详情：内容、审批流程、审批记录，以及当前用户能做的操作。"""
    return service.get_detail(conn, user, request_id)


@router.put("/{request_id}", response_model=RequestDetail,
            responses=error_docs(403, 404, 409, 422))
def update(request_id: int, body: RequestEdit, conn: Conn, user: CurrentUser):
    """修改草稿。"""
    return service.update(conn, user, request_id, body)


@router.delete("/{request_id}", status_code=204, responses=error_docs(403, 404, 409))
def delete(request_id: int, version: int, conn: Conn, user: CurrentUser):
    """删除草稿。"""
    service.delete(conn, user, request_id, version)


# 下面几个操作成功后都返回操作后的详情，页面直接用它刷新
ACTION_ERRORS = error_docs(403, 404, 409, 422)


@router.post("/{request_id}/submit", response_model=RequestDetail, responses=ACTION_ERRORS)
def submit(request_id: int, body: VersionIn, conn: Conn, user: CurrentUser):
    """提交草稿，从第 1 级开始审批。"""
    return service.change_status(conn, user, request_id, body.version, "submit")


@router.post("/{request_id}/withdraw", response_model=RequestDetail, responses=ACTION_ERRORS)
def withdraw(request_id: int, body: VersionIn, conn: Conn, user: CurrentUser):
    """审批完成前撤回。"""
    return service.change_status(conn, user, request_id, body.version, "withdraw")


@router.post("/{request_id}/reopen", response_model=RequestDetail, responses=ACTION_ERRORS)
def reopen(request_id: int, body: VersionIn, conn: Conn, user: CurrentUser):
    """从驳回或撤回的申请复制新草稿，保留原记录。"""
    return service.change_status(conn, user, request_id, body.version, "reopen")


@router.post("/{request_id}/approve", response_model=RequestDetail, responses=ACTION_ERRORS)
def approve(request_id: int, body: DecisionIn, conn: Conn, user: CurrentUser):
    """通过当前这一级；最后一级通过后单据变成已通过。"""
    return service.decide(conn, user, request_id, body.version, "approve", body.comment)


@router.post("/{request_id}/reject", response_model=RequestDetail, responses=ACTION_ERRORS)
def reject(request_id: int, body: DecisionIn, conn: Conn, user: CurrentUser):
    """驳回，必须填写理由。"""
    return service.decide(conn, user, request_id, body.version, "reject", body.comment)
