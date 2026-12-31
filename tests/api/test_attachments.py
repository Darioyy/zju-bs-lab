"""附件与申请共用可见范围和版本号。只用程序生成的样本。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from urllib.parse import quote

import pytest
from PIL import Image
from pypdf import PdfWriter


def picture(fmt):
    out = BytesIO()
    Image.new("RGB", (3, 2), "white").save(out, fmt)
    return out.getvalue()


def pdf():
    out = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(out)
    return out.getvalue()


PNG = picture("PNG")
DRAFT = "/api/requests/6"


def upload(c, path=DRAFT, name="行程.png", data=PNG, version=None):
    if version is None:
        version = c.get(path).json()["version"]
    return c.post(f"{path}/attachments?version={version}", content=data,
                  headers={"X-Filename": quote(name), "Content-Type": "application/octet-stream"})


def test_private_files(client):
    c = client("chenjie")
    for name, data, mime in [("行程.png", PNG, "image/png"), ("a.JPG", picture("JPEG"), "image/jpeg"),
                             ("安排.pdf", pdf(), "application/pdf")]:
        r = upload(c, name=name, data=data)
        assert r.status_code == 201, r.text
        f = r.json()["attachments"][-1]
        assert f["filename"] == name and f["size"] == len(data) and f["media_type"] == mime
        assert f["uploader_name"] == "陈杰" and f["uploaded_at"]
        url = f"{DRAFT}/attachments/{f['id']}"
        for suffix, mode in [("/preview", "inline"), ("/download", "attachment")]:
            res = c.get(url + suffix)
            assert res.content == data and res.headers["content-type"] == mime
            assert res.headers["cache-control"] == "no-store"
            assert res.headers["content-disposition"] == f"{mode}; filename*=UTF-8''{quote(name)}"
            assert client().get(url + suffix).status_code == 401
            assert client("zhangwei").get(url + suffix).status_code == 403
            assert c.get(url.replace("/6/", "/1/") + suffix).status_code == 404
    assert c.post(DRAFT + "/submit", json={"version": r.json()["version"]}).is_success
    assert upload(c).status_code == 409
    assert c.delete(url + "?version=1").status_code == 409
    assert client("zhangwei").get(url + "/preview").content == data
    for name in ["admin", "liuyang", "lina"]:
        other = client(name)
        for suffix in ["/preview", "/download"]:
            assert other.get(url + suffix).status_code == 403


def test_attachment_version_and_delete(client):
    c = client("chenjie")
    before = c.get(DRAFT).json()["version"]
    assert upload(client("liuyang"), version=before).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda u: upload(u, version=before), [c, client("chenjie")]))
    assert sorted(r.status_code for r in results) == [201, 409]
    d = c.get(DRAFT).json()
    assert d["version"] == before + 1 and len(d["attachments"]) == 1
    url = f"{DRAFT}/attachments/{d['attachments'][0]['id']}"
    assert c.post(DRAFT + "/submit", json={"version": before}).status_code == 409
    assert c.delete(f"{url}?version={before}").status_code == 409
    assert client("admin").delete(f"{url}?version={before+1}").status_code == 403
    assert c.delete(f"{url}?version={before+1}").json()["attachments"] == []
    assert c.get(url + "/preview").status_code == 404


def test_invalid_files_and_limits(client, monkeypatch):
    c = client("chenjie")
    version = c.get(DRAFT).json()["version"]
    for name, data in [("../x.png", PNG), ("x.html", PNG), ("x.pdf", PNG), ("x.jpg", b""),
                       ("x.png", PNG[:12]), ("x.pdf", b"%PDF-1.7\n%%EOF"),
                       ("x.jpg", b"x" * (10 * 1024**2 + 1))]:
        assert upload(c, name=name, data=data, version=version).status_code == 422
    from app.services import attachments
    assert c.get(DRAFT).json()["version"] == version
    monkeypatch.setattr(attachments, "MAX_TOTAL", len(PNG))
    assert upload(c).status_code == 201
    assert upload(c).status_code == 422
    monkeypatch.undo()
    for i in range(9):
        assert upload(c, name=f"{i}.png").status_code == 201
    assert upload(c).status_code == 422
    assert len(c.get(DRAFT).json()["attachments"]) == 10
