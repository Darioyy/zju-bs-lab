"""程序入口：uvicorn app.main:app --reload"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import handlers, headers
from .db import pool
from .routers import admin, auth, health, requests

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

DESCRIPTION = """
员工在线提交请假、报销申请，部门经理和财务逐级审批。

- 登录状态放在 HttpOnly cookie 里：先调 `POST /api/login`，之后同一个浏览器里的请求都带着它。
- 修改类的操作都要带上读到的 `version`，单据已被别人改过时返回 409。
- 错误统一返回 `{"detail": ...}`：一般错误是一句话；输入错误（422）是字段错误的列表。
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(title="企业审批系统", description=DESCRIPTION, lifespan=lifespan)
handlers.install(app)
headers.install(app)

app.include_router(auth.router, prefix="/api")
app.include_router(requests.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(health.router, prefix="/api")

# 页面和 js、css。放在最后挂载，/api 开头的请求先被上面的路由接走
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
