from typing import Annotated

from fastapi import APIRouter, Query

from ..deps import Conn, CurrentUser
from ..repositories import statistics
from ..responses import Statistics, error_docs
from ..schemas import DateRange

router = APIRouter(tags=["统计"], responses=error_docs(401, 422))


@router.get("/statistics", response_model=Statistics)
def summary(conn: Conn, user: CurrentUser, dates: Annotated[DateRange, Query()]):
    """按北京提交日汇总本人申请、当前待办和所负责部门。草稿只计个人，按创建日。"""
    return statistics.summary(conn, user, dates)
