"""给每个响应加上缓存和安全相关的响应头。

缓存：
- /api 下的接口：no-store。数据因人而异、随时在变，浏览器和中间的代理都不许存。
- 页面和 js、css：no-cache。可以存，但每次用之前要带上 ETag 问一次服务器，
  文件没变就返回 304、不重发内容。ETag 和 304 由 StaticFiles 自己处理。

安全：
- Content-Security-Policy：脚本、样式、图片、请求都只能来自本站，内联脚本和内联样式不执行。
  就算有人往页面里注入了 <script>，浏览器也不运行，是防 XSS 的第二道防线（第一道是
  common.js 的 el() 只把用户内容当文字插入）。
- frame-ancestors 'none' 和 X-Frame-Options：不许别的网站用 iframe 嵌入本站，防点击劫持。
- X-Content-Type-Options: nosniff：浏览器严格按 Content-Type 处理，不自己猜文件类型。
- Referrer-Policy: same-origin：跳到别的网站时不带本站的地址。

/docs 的页面里有一段内联脚本（启动 Swagger UI），严格的 CSP 会把它挡掉，
所以接口文档的两个路径不加 CSP。Swagger UI 的 js、css 放在本站 static/vendor 下，见 main.py。
"""

from fastapi import FastAPI, Request

DOCS_PATHS = ("/docs", "/openapi.json")

CSP = "; ".join([
    "default-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        headers = response.headers
        is_docs = path.startswith(DOCS_PATHS)

        if path.startswith("/api/"):
            headers["Cache-Control"] = "no-store"
        elif not is_docs:
            headers["Cache-Control"] = "no-cache"

        headers["X-Content-Type-Options"] = "nosniff"
        headers["Referrer-Policy"] = "same-origin"
        if not is_docs:
            headers["Content-Security-Policy"] = CSP
            headers["X-Frame-Options"] = "DENY"
        return response
