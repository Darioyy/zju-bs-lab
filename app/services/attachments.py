"""附件只允许申请人随草稿增删，预览和下载跟随申请的读权限。"""

from io import BytesIO
from pathlib import PurePath
from unicodedata import category

from PIL import Image
from psycopg import Connection
from pypdf import PdfReader

from ..errors import Invalid, NotFound
from ..repositories import attachments as repo
from . import requests

MAX_FILE = 10 * 1024**2
MAX_TOTAL = 30 * 1024**2
MAX_COUNT = 10
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


def validate(name: str, content: bytes) -> str:
    if (not 1 <= len(name) <= 180 or name != name.strip() or
            any(c in '/\\:*?"<>|' or category(c).startswith("C") for c in name)):
        raise Invalid({"attachments": "请使用不含路径和特殊字符的文件名，最多 180 字"})
    mime = TYPES.get(PurePath(name).suffix.lower())
    if not mime or not content or len(content) > MAX_FILE:
        raise Invalid({"attachments": "请选择非空的 JPEG、PNG 或 PDF，单个不超过 10 MiB"})
    try:
        if mime == "application/pdf":
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or not len(reader.pages):
                raise ValueError
        else:
            with Image.open(BytesIO(content), formats=["PNG", "JPEG"]) as im:
                if im.get_format_mimetype() != mime or im.width * im.height > 25_000_000:
                    raise ValueError
                im.verify()
            with Image.open(BytesIO(content), formats=["PNG", "JPEG"]) as im:
                im.load()
    except Exception as exc:
        # 两类解析器对损坏文档会抛出不同异常，只在解析边界转换为字段错误。
        raise Invalid({"attachments": "请检查文件格式和扩展名，图片限 2500 万像素，PDF 不可加密"}) from exc
    return mime


def add(conn: Connection, user: dict, rid: int, version: int, name: str, content: bytes) -> dict:
    mime = validate(name, content)
    with conn.transaction():
        requests.touch_draft(conn, user, rid, version)
        files = repo.list_metadata(conn, rid)
        if len(files) >= MAX_COUNT or sum(f["size"] for f in files) + len(content) > MAX_TOTAL:
            raise Invalid({"attachments": "每张申请最多 10 个附件，合计不超过 30 MiB"})
        repo.insert(conn, rid, user["id"], name, mime, content)
        return requests.get_detail(conn, user, rid)


def remove(conn: Connection, user: dict, rid: int, version: int, fid: int) -> dict:
    with conn.transaction():
        requests.touch_draft(conn, user, rid, version)
        if not repo.delete(conn, rid, fid):
            raise NotFound("找不到该附件")
        return requests.get_detail(conn, user, rid)


def read(conn: Connection, user: dict, rid: int, fid: int) -> dict:
    requests.load_visible(conn, user, rid)
    file = repo.get(conn, rid, fid)
    if not file:
        raise NotFound("找不到该附件")
    return file
