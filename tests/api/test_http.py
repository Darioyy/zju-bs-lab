"""HTTP 层的约定：响应结构（接口契约）、缓存与安全响应头、接口文档。"""

LIST_FIELDS = {
    "id", "type", "title", "status", "applicant_id", "applicant_name",
    "department_id", "department_name", "manager_id", "round", "total_steps",
    "current_step", "version", "created_at", "updated_at", "submitted_at", "finished_at",
}


# 响应结构 --------------------------------------------------------------

def test_list_returns_only_declared_fields(client):
    rows = client("chenjie").get("/api/requests").json()
    assert rows
    for row in rows:
        assert set(row) == LIST_FIELDS  # 没有 client_key 这类内部字段


def test_detail_fields(client):
    r = client("chenjie").get("/api/requests/2").json()
    assert set(r) == LIST_FIELDS | {
        "leave", "expense", "travel", "purchase", "custom", "attachments", "approvals", "steps", "actions", "source_request_id",
    }
    assert r["attachments"] == [] and r["travel"] is None
    assert r["leave"] is None
    assert r["expense"]["amount"] == "386.50"  # 十进制字符串保留分
    assert set(r["approvals"][0]) == {"round", "step", "decision", "comment", "created_at",
                                      "approver_name", "approver_role"}


def test_leave_days_is_number(client):
    r = client("chenjie").get("/api/requests/1").json()
    assert r["leave"]["days"] == 2
    assert r["expense"] is None


def test_me_has_no_password_hash(client):
    me = client("chenjie").get("/api/me").json()
    assert set(me) == {"id", "username", "display_name", "role", "department_id",
                       "department_name", "extra_roles", "email"}


def test_admin_user_list_fields(client):
    users = client("admin").get("/api/admin/users").json()
    assert set(users[0]) == {"id", "username", "display_name", "role", "department_id",
                             "is_active", "email", "extra_roles", "pending", "created_at", "department_name", "manages"}


# 缓存 ------------------------------------------------------------------

def test_api_is_not_cached(client):
    r = client("chenjie").get("/api/requests")
    assert r.headers["cache-control"] == "no-store"


def test_static_file_revalidates_with_etag(client):
    c = client()
    first = c.get("/js/common.js")
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-cache"
    etag = first.headers["etag"]

    again = c.get("/js/common.js", headers={"If-None-Match": etag})
    assert again.status_code == 304  # 文件没变，不重发内容
    assert again.content == b""


# 安全响应头 ------------------------------------------------------------

def test_security_headers_on_pages_and_api(client):
    c = client()
    for path in ("/login.html", "/api/health"):
        h = c.get(path).headers
        assert "default-src 'self'" in h["content-security-policy"], path
        assert "frame-ancestors 'none'" in h["content-security-policy"], path
        assert h["x-frame-options"] == "DENY", path
        assert h["x-content-type-options"] == "nosniff", path
        assert h["referrer-policy"] == "same-origin", path


def test_docs_page_has_no_csp(client):
    # Swagger UI 的页面里有内联脚本，严格的 CSP 会让 /docs 打不开
    r = client().get("/docs")
    assert r.status_code == 200
    assert "content-security-policy" not in r.headers


def test_pages_have_no_inline_style_or_script(client):
    # CSP 不允许内联样式和脚本，页面里写了就会失效
    c = client()
    for page in ("login", "register", "index", "todo", "form", "detail", "admin", "password"):
        response = c.get(f"/{page}.html")
        assert response.status_code == 200
        html = response.text
        assert "style=" not in html, page
        assert "<script>" not in html, page
        assert " onclick=" not in html, page


# 接口文档 --------------------------------------------------------------

def test_openapi_documents_responses(client):
    spec = client().get("/openapi.json").json()
    detail = spec["paths"]["/api/requests/{request_id}"]["get"]["responses"]
    assert detail["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/RequestDetail")
    assert {"401", "403", "404"} <= set(detail)

    approve = spec["paths"]["/api/requests/{request_id}/approve"]["post"]["responses"]
    assert {"200", "401", "403", "404", "409", "422"} <= set(approve)

    assert "client_key" not in spec["components"]["schemas"]["RequestSummary"]["properties"]
