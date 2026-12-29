"""健康检查：容器健康检查、部署后的确认都用它。不用登录。"""

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..db import pool
from ..responses import HealthOut

router = APIRouter(tags=["运维"])


@router.get("/health", response_model=HealthOut,
            responses={503: {"model": HealthOut, "description": "数据库连不上"}})
def health():
    """数据库能查询就返回 200，否则 503。

    不走 deps.Conn：那里借连接最多等 30 秒，数据库挂了健康检查也会跟着卡住；
    这里只等 3 秒。连接池等超时抛的 PoolTimeout 也是 psycopg.Error 的子类。
    """
    try:
        with pool.connection(timeout=3) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
    return {"status": "ok"}
