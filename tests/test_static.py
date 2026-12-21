from fastapi.testclient import TestClient

from jobquest import config
from jobquest.app import create_app


def test_pages_are_compressed_and_hashed_files_cached(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><script src='/assets/app-abc123.js'></script>" + " " * 2000)
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log('hello');\n" * 500)
    monkeypatch.setattr(config, "STATIC_DIR", tmp_path)
    client = TestClient(create_app(), base_url="http://127.0.0.1")

    page = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert page.headers["content-encoding"] == "gzip"
    assert page.headers["cache-control"] == "no-cache"  # an update's new file names show up at once

    script = client.get("/assets/app-abc123.js", headers={"Accept-Encoding": "gzip"})
    assert script.headers["content-encoding"] == "gzip"
    assert "immutable" in script.headers["cache-control"]
    assert script.text.startswith("console.log")
