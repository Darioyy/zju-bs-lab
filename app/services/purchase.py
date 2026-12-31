"""保存草稿即核对文件归属。提交在申请行锁内复核报价、金额与凭据。"""

import unicodedata

from psycopg import Connection

from ..errors import Invalid
from ..repositories import attachments, purchases
from ..schemas import Quote


def check_files(conn: Connection, rid: int, quotes: list[Quote]) -> dict[int, str]:
    files = {f["id"]: f["media_type"] for f in attachments.list_metadata(conn, rid)}
    for i, quote in enumerate(quotes):
        if quote.attachment_id is not None and quote.attachment_id not in files:
            raise Invalid({f"purchase.quotes.{i}.attachment_id": "请选择本单的报价附件"})
    return files


def validate_submission(conn: Connection, rid: int) -> None:
    order = purchases.get(conn, rid)
    quotes = [Quote.model_validate(q) for q in order["quotes"]]
    files = check_files(conn, rid, quotes)
    errors = {}
    if not quotes:
        errors["quotes"] = "请提供两家报价，单一来源也须提供一家报价和说明"
    elif len(quotes) == 1 and not order["single_reason"]:
        errors["single_reason"] = "请补充第二家报价或填写单一来源说明"
    elif len(quotes) > 1 and order["single_reason"]:
        errors["single_reason"] = "多家比价时请移除单一来源说明"

    seen = set()
    for i, quote in enumerate(quotes):
        prefix = f"quotes.{i}."
        key = "".join(unicodedata.normalize("NFKC", quote.supplier).casefold().split())
        if key in seen:
            errors[prefix + "supplier"] = "供应商重复，请提供不同供应商的报价"
        seen.add(key)
        if quote.online or quote.url:
            if not quote.url:
                errors[prefix + "url"] = "网购请填写购买链接"
            if files.get(quote.attachment_id) not in ("image/png", "image/jpeg"):
                errors[prefix + "attachment_id"] = "网购请关联本单的 PNG 或 JPEG 截图"
        elif not quote.basis and not quote.attachment_id:
            errors[prefix + "basis"] = "请填写报价依据或关联报价附件"

    selected = [q for q in quotes if q.selected]
    if len(selected) != 1:
        errors["quotes"] = "请选择且只选一家拟选供应商"
    else:
        price = selected[0].amount
        if price > order["budget"]:
            errors["budget"] = "拟选报价超过预算上限"
        if not order["choice_reason"]:
            errors["choice_reason"] = ("未选最低价，请说明原因" if price > min(q.amount for q in quotes)
                                       else "请填写选择理由")
    if order["total"] > order["budget"]:
        errors["budget"] = "预计采购总额超过预算上限"
    if errors:
        raise Invalid({"purchase." + k: v for k, v in errors.items()})
