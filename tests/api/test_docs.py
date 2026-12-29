"""接口文档 /docs：Swagger UI 的文件放在本站，不依赖 CDN。"""

SWAGGER_FILES = ("/vendor/swagger-ui/swagger-ui-bundle.js", "/vendor/swagger-ui/swagger-ui.css")


def test_docs_uses_local_swagger_files(client):
    c = client()
    html = c.get("/docs").text
    assert "cdn.jsdelivr.net" not in html
    for path in SWAGGER_FILES:
        assert path in html
        assert c.get(path).status_code == 200


def test_redoc_is_off(client):
    # /redoc 也要从 CDN 加载，已经关掉
    assert client().get("/redoc").status_code == 404
