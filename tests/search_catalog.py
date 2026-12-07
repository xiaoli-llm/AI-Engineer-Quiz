"""Reproducible assets for API tests and a browser demo in a fresh data directory."""
import io
from uuid import uuid4

from PIL import Image

CLEAN_TAGS = ("approved", "campaign")
SPECIAL_TAG = 'review, "摄影"/外部'
SPECIAL_DESCRIPTION = '港口，第一行, "引用"\n第二行'
OLDER = "2026-01-01T00:00:00Z"
TIED = "2026-01-02T00:00:00Z"
NEWER = "2026-01-03T00:00:00Z"


def create_catalog():
    from keepstack import ingest
    from keepstack.db import get_conn, init_db, transaction

    init_db()
    conn = get_conn()
    if conn.execute("SELECT 1 FROM assets UNION ALL SELECT 1 FROM collections LIMIT 1").fetchone():
        raise ValueError("Choose an empty KEEPSTACK_DATA_DIR for the search demo.")

    with transaction() as conn:
        collection, other = [
            conn.execute(
                "INSERT INTO collections (uuid, name, created_at) VALUES (?, ?, ?)",
                (str(uuid4()), name, TIED),
            ).lastrowid
            for name in ("Harbor Campaign", "Other Collection")
        ]

    def add(title, *, tags=CLEAN_TAGS, date=TIED, group=collection, status="active",
            description="", image=True):
        # Distinct generated blobs prevent ingest from deduplicating the fixtures.
        number = len(assets) + 1
        content = io.BytesIO()
        if image:
            Image.new("RGB", (32, 24), (number, 72, 132)).save(content, format="PNG")
        else:
            content.write(b"Synthetic demo document")
        filename = f"demo-{number:02d}." + ("png" if image else "txt")
        content.seek(0)
        asset = ingest.ingest_stream(content, filename, title=title, run_ai=False)
        asset_id = asset["id"]
        with transaction() as conn:
            conn.execute("UPDATE assets SET description=?, status=?, created_at=? WHERE id=?",
                         (description, status, date, asset_id))
            conn.execute("INSERT INTO collection_assets (collection_id, asset_id) VALUES (?, ?)",
                         (group, asset_id))
            for name in tags:
                conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
                conn.execute(
                    "INSERT INTO asset_tags (asset_id, tag_id) SELECT ?, id FROM tags WHERE name=?",
                    (asset_id, name),
                )
        ingest.reindex_fts(asset_id)
        assets.append(asset)

    assets = []
    add("Harbor photo 01", tags=(*CLEAN_TAGS, SPECIAL_TAG), date=OLDER,
        description=SPECIAL_DESCRIPTION)
    for index in range(2, 13):
        add(f"Harbor photo {index:02d}")
    add("Harbor photo 13", date=NEWER)
    add("Harbor internal", tags=(*CLEAN_TAGS, "internal"))
    add("Harbor embargoed", tags=(*CLEAN_TAGS, "embargoed"))
    add("Harbor preview", tags=("approved", "campaign-preview"))
    add("Harbor another collection", group=other)
    add("Harbor deleted", status="deleted")
    add("Mountain landscape")
    add("Harbor memo", image=False)
    return collection, assets


if __name__ == "__main__":
    try:
        _, assets = create_catalog()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Generated {len(assets)} assets in two collections.")
