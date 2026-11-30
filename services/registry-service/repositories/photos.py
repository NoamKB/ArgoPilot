from sqlalchemy import Connection, text

# A second upload for the same plot replaces the stored key and content type.
# ON CONFLICT ... DO UPDATE works the same way on SQLite and PostgreSQL.
UPSERT_PHOTO = """
    INSERT INTO plot_photos (plot_id, key, content_type)
    VALUES (:plot_id, :key, :content_type)
    ON CONFLICT (plot_id) DO UPDATE SET key = excluded.key, content_type = excluded.content_type
"""


def get_photo(conn: Connection, plot_id: str) -> dict | None:
    row = conn.execute(
        text("SELECT plot_id, key, content_type FROM plot_photos WHERE plot_id = :plot_id"),
        {"plot_id": plot_id},
    ).mappings().first()
    return dict(row) if row else None


def save_photo(conn: Connection, plot_id: str, key: str, content_type: str) -> None:
    conn.execute(text(UPSERT_PHOTO), {"plot_id": plot_id, "key": key, "content_type": content_type})
