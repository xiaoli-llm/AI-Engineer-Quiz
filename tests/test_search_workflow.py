"""Exercise the authenticated list, CSV and edit routes using generated assets."""
import csv
import io
import json
import threading
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from tests.search_catalog import SPECIAL_DESCRIPTION, SPECIAL_TAG, create_catalog

LIST = "/api/assets"
EXPORT = "/api/assets/export.csv"
COLUMNS = ["uuid", "title", "description", "filename", "media_type", "tags", "created_at"]


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    from keepstack import db
    from keepstack.app import app
    from keepstack.config import config

    for key, path in {
        "data_dir": tmp_path, "db_path": tmp_path / "keepstack.db",
        "blob_dir": tmp_path / "blobs", "thumb_dir": tmp_path / "thumbnails",
        "cache_dir": tmp_path / "cache",
    }.items():
        monkeypatch.setattr(config, key, path)
    monkeypatch.setattr(config, "ai_enabled", False)
    monkeypatch.setattr(config, "ocr_enabled", False)
    monkeypatch.setattr(db, "_local", threading.local())
    collection, assets = create_catalog()
    try:
        with TestClient(app) as client:
            login = client.post("/api/auth/login", json={
                "username": config.admin_user, "password": config.admin_password,
            })
            assert login.status_code == 200
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            yield client, collection, assets
    finally:
        db.get_conn().close()


def filters(collection, **overrides):
    return {
        "q": "harbor", "collection_id": collection, "media_type": "image",
        "include_tags": [" APPROVED ", "campaign", "approved"],
        "exclude_tags": ["internal", "embargoed"],
        **overrides,
    }


def list_assets(client, **params):
    response = client.get(LIST, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def export_assets(client, **params):
    response = client.get(EXPORT, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["Content-Type"].startswith("text/csv")
    assert response.headers["Content-Disposition"] == 'attachment; filename="assets.csv"'
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline=""))
    assert reader.fieldnames == COLUMNS
    return list(reader)


def test_combined_filters_and_special_input(catalog):
    client, collection, assets = catalog
    criteria = filters(collection)
    matching = [asset["uuid"] for asset in assets[:13]]
    result = list_assets(client, **criteria)
    assert result["total"] == 13
    assert {item["uuid"] for item in result["items"]} == set(matching)

    # Whitespace disables FTS, a punctuation-only term safely matches nothing,
    # and quoted punctuation around a normal term preserves prefix matching.
    assert list_assets(client, **(criteria | {"q": " \t "}))["total"] == 14
    assert list_assets(client, **(criteria | {"q": "\"*()-:&?"}))["total"] == 0
    assert list_assets(client, **(criteria | {"q": '"harb:"'}))["total"] == 13
    assert list_assets(client, **(criteria | {"collection_id": collection + 100}))["total"] == 0
    conflict = criteria | {"exclude_tags": ["APPROVED"]}
    assert list_assets(client, **conflict)["total"] == 0
    assert export_assets(client, **conflict) == []

    one = list_assets(client, **(criteria | {"include_tags": [SPECIAL_TAG.upper()]}))
    assert [item["uuid"] for item in one["items"]] == matching[:1]
    legacy = list_assets(client, **(criteria | {"tag": "campaign", "include_tags": ["approved"]}))
    assert legacy["total"] == 13


@pytest.mark.parametrize("sort", ["oldest", "newest"])
def test_stable_pages_and_csv_are_consistent(catalog, sort):
    client, collection, assets = catalog
    criteria = filters(collection, sort=sort)
    expected = assets[:13] if sort == "oldest" else [assets[12], *assets[1:12], assets[0]]
    expected_ids = [asset["uuid"] for asset in expected]
    visited = []
    for offset, count in [(0, 5), (5, 5), (10, 3), (15, 0)]:
        result = list_assets(client, **criteria, limit=5, offset=offset)
        assert result["total"] == 13
        assert len(result["items"]) == count
        visited.extend(item["uuid"] for item in result["items"])
    assert visited == expected_ids
    exported = export_assets(client, **criteria, limit=5, offset=10)
    assert [row["uuid"] for row in exported] == expected_ids
    special = next(row for row in exported if row["uuid"] == assets[0]["uuid"])
    assert special["description"] == SPECIAL_DESCRIPTION
    assert special["filename"] == "demo-01.png"
    assert special["media_type"] == "image"
    assert json.loads(special["tags"]) == ["approved", "campaign", SPECIAL_TAG]


def test_pagination_validation_and_export_authentication(catalog):
    client, _, _ = catalog
    for invalid in ({"limit": 0}, {"limit": 201}, {"limit": "abc"},
                    {"offset": -1}, {"offset": 2**63}, {"offset": "abc"}):
        assert client.get(LIST, params=invalid).status_code == 422
    assert client.get(EXPORT, headers={"Authorization": ""}).status_code == 401


def test_metadata_and_tag_edits_refresh_list_and_export(catalog):
    client, collection, assets = catalog
    uuid = assets[0]["uuid"]
    path = f"{LIST}/{uuid}"
    criteria = filters(collection, include_tags=[SPECIAL_TAG])
    assert list_assets(client, **criteria)["total"] == 1

    response = client.patch(path, json={"title": '新图, "Albatross"', "description": "新说明\nCormorant"})
    assert response.status_code == 200
    assert list_assets(client, **criteria)["total"] == 0
    assert export_assets(client, **criteria) == []
    newest = criteria | {"q": "Albatross Cormorant"}
    assert list_assets(client, **newest)["items"][0]["uuid"] == uuid
    row, = export_assets(client, **newest)
    assert row["title"] == '新图, "Albatross"'
    assert row["description"] == "新说明\nCormorant"

    assert client.delete(path + "/tags/" + quote(SPECIAL_TAG, safe="")).status_code == 200
    assert list_assets(client, **newest)["total"] == 0
    assert export_assets(client, **newest) == []
    assert client.post(path + "/tags", json={"name": " FIELDNOTES "}).status_code == 200
    refreshed = filters(collection, q="fieldnotes", include_tags=["fieldnotes"])
    assert list_assets(client, **refreshed)["items"][0]["uuid"] == uuid
    row, = export_assets(client, **refreshed)
    assert json.loads(row["tags"]) == ["approved", "campaign", "fieldnotes"]
