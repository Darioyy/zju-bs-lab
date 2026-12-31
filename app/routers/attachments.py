from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Header, Request, Response
from starlette.concurrency import run_in_threadpool

from ..deps import Conn, CurrentUser
from ..errors import Invalid
from ..responses import RequestDetail, error_docs
from ..services import attachments as service

router = APIRouter(prefix="/requests/{request_id}/attachments", tags=["附件"],
                   responses=error_docs(401, 403, 404, 409, 422))

BINARY = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}


@router.post("", status_code=201, response_model=RequestDetail,
             openapi_extra={"requestBody": {"required": True, "content": BINARY}})
async def upload(request_id: int, version: int, request: Request, conn: Conn, user: CurrentUser,
                 x_filename: str = Header()):
    """请求体直接传文件，X-Filename 传 UTF-8 百分号编码的文件名。每次成功更新草稿版本。"""
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > service.MAX_FILE:
            raise Invalid({"attachments": "单个文件不能超过 10 MiB"})
        buf.extend(chunk)
    return await run_in_threadpool(service.add, conn, user, request_id, version,
                                   unquote(x_filename), bytes(buf))


@router.delete("/{file_id}", response_model=RequestDetail)
def remove(request_id: int, file_id: int, version: int, conn: Conn, user: CurrentUser):
    """移除草稿附件。"""
    return service.remove(conn, user, request_id, version, file_id)


@router.get("/{file_id}/{mode}", response_class=Response, responses={200: {"content": BINARY}})
def fetch(request_id: int, file_id: int, mode: Literal["preview", "download"],
          conn: Conn, user: CurrentUser):
    """预览或下载申请附件。"""
    file = service.read(conn, user, request_id, file_id)
    disposition = "inline" if mode == "preview" else "attachment"
    return Response(file["content"], media_type=file["media_type"], headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(file['filename'])}",
    })
