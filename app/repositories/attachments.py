"""附件读写始终带上申请编号，防止不同申请间串读。"""

from psycopg import Connection


def list_metadata(conn: Connection, rid: int) -> list[dict]:
    return conn.execute("""
        SELECT a.id, a.filename, a.media_type, a.size, a.uploader_id,
               u.display_name AS uploader_name, a.uploaded_at
        FROM attachments a JOIN users u ON a.uploader_id = u.id
        WHERE a.request_id = %s ORDER BY a.id
    """, (rid,)).fetchall()


def get(conn: Connection, rid: int, fid: int) -> dict | None:
    return conn.execute("""
        SELECT filename, media_type, content FROM attachments WHERE request_id = %s AND id = %s
    """, (rid, fid)).fetchone()


def insert(conn: Connection, rid: int, uid: int, name: str, mime: str, content: bytes) -> None:
    conn.execute("""
        INSERT INTO attachments(request_id, uploader_id, filename, media_type, content)
        VALUES (%s, %s, %s, %s, %s)
    """, (rid, uid, name, mime, content))


def delete(conn: Connection, rid: int, fid: int) -> bool:
    return conn.execute("DELETE FROM attachments WHERE request_id = %s AND id = %s",
                        (rid, fid)).rowcount == 1


def copy_files(conn: Connection, old: int, new: int) -> dict[int, int]:
    """逐个取回新编号，避免依赖文件名唯一或序列连续。内容留在数据库内复制。"""
    ids = {}
    for row in conn.execute("SELECT id FROM attachments WHERE request_id = %s ORDER BY id", (old,)):
        copied = conn.execute("""
            INSERT INTO attachments(request_id, filename, media_type, uploader_id, uploaded_at, content)
            SELECT %s, filename, media_type, uploader_id, uploaded_at, content
            FROM attachments WHERE request_id = %s AND id = %s RETURNING id
        """, (new, old, row["id"])).fetchone()
        ids[row["id"]] = copied["id"]
    return ids
