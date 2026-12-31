"""程序入口：uvicorn app.main:app --reload"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.staticfiles import StaticFiles

from . import handlers, headers
from .db import pool
from .routers import admin, attachments, auth, health, notifications, requests, statistics, templates

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

DESCRIPTION = """
员工在线提交采购、请假、差旅、报销及自定义申请，按提交时确定的人员逐级审批。

- 登录状态放在 HttpOnly cookie 里：先调 `POST /api/login`，之后同一个浏览器里的请求都带着它。
- 修改类的操作都要带上读到的 `version`，单据已被别人改过时返回 409。
- 错误统一返回 `{"detail": ...}`：一般错误是一句话；输入错误（422）是字段错误的列表。
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()


# 默认的 /docs 从 CDN 加载 Swagger UI，/redoc 也是。服务器在国内，CDN 时常打不开，
# 所以关掉这两个，下面自己挂一个 /docs，用 static/vendor 里的文件
app = FastAPI(title="企业审批系统", description=DESCRIPTION, lifespan=lifespan,
              docs_url=None, redoc_url=None)
handlers.install(app)
headers.install(app)


@app.get("/docs", include_in_schema=False)
def docs():
    """接口文档：每个接口的参数、响应结构和可能的错误码，可以直接在页面上试。"""
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title + " - 接口文档",
        swagger_js_url="/vendor/swagger-ui/swagger-ui-bundle.js",
        swagger_css_url="/vendor/swagger-ui/swagger-ui.css",
        swagger_favicon_url="/vendor/swagger-ui/favicon-32x32.png",
    )


app.include_router(auth.router, prefix="/api")
app.include_router(requests.router, prefix="/api")
app.include_router(attachments.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(templates.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(statistics.router, prefix="/api")
app.include_router(health.router, prefix="/api")

# 页面和 js、css。放在最后挂载，/api 开头的请求先被上面的路由接走
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
