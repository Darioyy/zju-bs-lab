"""采购表头、明细与报价都随所属申请读写，草稿整单替换。"""

from psycopg import Connection

from ..schemas import PurchaseIn


def get(conn: Connection, rid: int) -> dict:
    order = conn.execute("""
        SELECT reason, arrival_date, budget, notes, choice_reason, single_reason
        FROM purchase_details WHERE request_id = %s
    """, (rid,)).fetchone()
    order["items"] = conn.execute("""
        SELECT name, spec, quantity, unit, unit_price, subtotal
        FROM purchase_items WHERE request_id = %s ORDER BY position
    """, (rid,)).fetchall()
    order["total"] = sum(i["subtotal"] for i in order["items"])
    order["quotes"] = conn.execute("""
        SELECT supplier, quoted_on, amount, basis, selected, online, url, attachment_id
        FROM purchase_quotes WHERE request_id = %s ORDER BY position
    """, (rid,)).fetchall()
    return order


def save(conn: Connection, rid: int, order: PurchaseIn) -> None:
    conn.execute("DELETE FROM purchase_details WHERE request_id = %s", (rid,))
    conn.execute("""
        INSERT INTO purchase_details(request_id, reason, arrival_date, budget, notes,
                                     choice_reason, single_reason)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (rid, order.reason, order.arrival_date, order.budget, order.notes,
          order.choice_reason, order.single_reason))
    with conn.cursor() as cur:
        cur.executemany("""
            INSERT INTO purchase_items(request_id, position, name, spec, quantity, unit, unit_price)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, [(rid, n, i.name, i.spec, i.quantity, i.unit, i.unit_price)
              for n, i in enumerate(order.items, 1)])
        cur.executemany("""
            INSERT INTO purchase_quotes(request_id, position, supplier, quoted_on, amount,
                                        basis, selected, online, url, attachment_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, [(rid, n, q.supplier, q.quoted_on, q.amount, q.basis, q.selected, q.online,
               q.url, q.attachment_id) for n, q in enumerate(order.quotes, 1)])


def copy(conn: Connection, old: int, new: int, file_ids: dict[int, int]) -> None:
    data = get(conn, old)
    del data["total"]
    for item in data["items"]:
        del item["subtotal"]
    for quote in data["quotes"]:
        if quote["attachment_id"] is not None:
            quote["attachment_id"] = file_ids[quote["attachment_id"]]
    save(conn, new, PurchaseIn.model_validate(data))
