"""保存草稿时允许稍后补票，提交事务内按实际费用行和文件复核。"""

from psycopg import Connection

from ..errors import Invalid
from ..repositories import expenses
from ..schemas import ExpenseIn


def validate(conn: Connection, rid: int, data: ExpenseIn, *, submit: bool = False) -> None:
    errors = {}
    target = data.linked_request_id
    if target and not expenses.linked(conn, rid, target):
        errors["expense.linked_request_id"] = "只能关联本人已通过的差旅或采购申请"

    ids = [t.attachment_id for item in data.items for t in item.receipts]
    hashes = expenses.fingerprints(conn, rid, ids) if ids else {}
    seen, numbers = set(), set()
    for index, item in enumerate(data.items):
        prefix = f"expense.items.{index}."
        if item.no_receipt:
            if item.receipts:
                errors[prefix + "receipts"] = "无票支出不能同时关联票据"
            if submit and not item.exception_reason:
                errors[prefix + "exception_reason"] = "请说明无票原因"
        elif item.exception_reason:
            errors[prefix + "exception_reason"] = "请明确勾选无票支出"
        elif submit and not item.receipts:
            errors[prefix + "receipts"] = "请关联票据，或勾选无票支出并填写原因"
        for ticket in item.receipts:
            digest = hashes.get(ticket.attachment_id)
            number = ticket.number.casefold()
            if digest is None:
                errors[prefix + "receipts"] = "只能使用本单附件"
            elif digest in seen or (number and number in numbers):
                errors[prefix + "receipts"] = "同单不能重复使用票据文件或号码"
            seen.add(digest)
            numbers.add(number)
    if errors:
        raise Invalid(errors)


def validate_submission(conn: Connection, rid: int) -> None:
    data = expenses.get(conn, rid)
    if not data["items"]:
        raise Invalid({"expense.items": "请至少填写一条费用明细"})
    del data["amount"], data["linked"]
    validate(conn, rid, ExpenseIn.model_validate(data), submit=True)
