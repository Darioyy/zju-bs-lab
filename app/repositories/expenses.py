"""报销行、票据和关联申请。合计从明细派生，不维护第二份金额。"""

from psycopg import Connection

from ..schemas import ExpenseIn


def links(conn: Connection, uid: int, target: int | None = None) -> list[dict]:
    """只取已批准的必要摘要，关联不会授予原单附件或审批记录的访问权。"""
    return conn.execute("""
        SELECT r.id, r.type, r.title, coalesce(t.budget, p.budget) AS budget,
               t.origin, t.destination, t.start_at, t.end_at, t.days,
               coalesce(t.purpose, p.reason) AS purpose, p.arrival_date
        FROM requests r
        LEFT JOIN travel_details t ON t.request_id = r.id
        LEFT JOIN purchase_details p ON p.request_id = r.id
        WHERE r.applicant_id = %s AND r.status = 'approved' AND r.type IN ('travel', 'purchase')
          AND (%s::integer IS NULL OR r.id = %s)
        ORDER BY r.finished_at DESC, r.id DESC
    """, (uid, target, target)).fetchall()


def linked(conn: Connection, rid: int, target: int | None) -> dict | None:
    if target is None:
        return None
    uid = conn.execute("SELECT applicant_id FROM requests WHERE id = %s", (rid,)).fetchone()["applicant_id"]
    return next(iter(links(conn, uid, target)), None)


def fingerprints(conn: Connection, rid: int, ids: list[int]) -> dict[int, bytes]:
    return {r["id"]: r["digest"] for r in conn.execute("""
        SELECT id, sha256(content) AS digest FROM attachments
        WHERE request_id = %s AND id = ANY(%s)
    """, (rid, ids))}


def duplicates(conn: Connection, rid: int, owner: int | None) -> list[int]:
    """只提示本单已绑定的文件。申请人不能拿上传接口探测其他人的报销。"""
    return [row["attachment_id"] for row in conn.execute("""
        SELECT t.attachment_id
        FROM expense_receipts t JOIN attachments a ON a.id = t.attachment_id
        WHERE t.request_id = %(rid)s AND EXISTS (
            SELECT 1 FROM attachments b
            JOIN expense_receipts other ON other.attachment_id = b.id AND other.request_id = b.request_id
            JOIN requests r ON r.id = b.request_id
            WHERE b.request_id <> t.request_id AND r.status IN ('pending', 'approved')
              AND (%(owner)s::integer IS NULL OR r.applicant_id = %(owner)s)
              AND sha256(b.content) = sha256(a.content) AND b.content = a.content
        ) ORDER BY t.attachment_id
    """, {"rid": rid, "owner": owner})]


def get(conn: Connection, rid: int) -> dict:
    data = conn.execute("""
        SELECT reason, notes, linked_request_id FROM expense_details WHERE request_id = %s
    """, (rid,)).fetchone()
    data["linked"] = linked(conn, rid, data["linked_request_id"])
    items = conn.execute("""
        SELECT position, category, incurred_on, purpose, amount, no_receipt, exception_reason
        FROM expense_items WHERE request_id = %s ORDER BY position
    """, (rid,)).fetchall()
    groups = {}
    for ticket in conn.execute("""
        SELECT position, attachment_id, number FROM expense_receipts
        WHERE request_id = %s ORDER BY attachment_id
    """, (rid,)):
        groups.setdefault(ticket.pop("position"), []).append(ticket)
    for row in items:
        row["receipts"] = groups.get(row.pop("position"), [])
    data["items"] = items
    data["amount"] = sum(i["amount"] for i in items)
    return data


def save(conn: Connection, rid: int, data: ExpenseIn) -> None:
    conn.execute("DELETE FROM expense_details WHERE request_id = %s", (rid,))
    conn.execute("""
        INSERT INTO expense_details(request_id, reason, notes, linked_request_id)
        VALUES (%s, %s, %s, %s)
    """, (rid, data.reason, data.notes, data.linked_request_id))
    with conn.cursor() as cur:
        cur.executemany("""
            INSERT INTO expense_items(request_id, position, category, incurred_on, purpose,
                                      amount, no_receipt, exception_reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, [(rid, n, i.category, i.incurred_on, i.purpose, i.amount, i.no_receipt, i.exception_reason)
              for n, i in enumerate(data.items, 1)])
        cur.executemany("""
            INSERT INTO expense_receipts(request_id, position, attachment_id, number)
            VALUES (%s, %s, %s, %s)
        """, [(rid, n, t.attachment_id, t.number)
              for n, i in enumerate(data.items, 1) for t in i.receipts])


def copy(conn: Connection, old: int, new: int, file_ids: dict[int, int]) -> None:
    data = get(conn, old)
    del data["amount"], data["linked"]
    for item in data["items"]:
        for ticket in item["receipts"]:
            ticket["attachment_id"] = file_ids[ticket["attachment_id"]]
    save(conn, new, ExpenseIn.model_validate(data))
