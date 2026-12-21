import sqlite3
import zipfile

from jobquest import config
from jobquest.services import backup


def make_db(path, rows: list[str]) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE notes (text TEXT)")
    con.executemany("INSERT INTO notes VALUES (?)", [(r,) for r in rows])
    con.commit()
    return con  # left open, the way the running app holds it


def test_a_backup_holds_every_database_whole_and_skips_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    owner = make_db(tmp_path / "jobquest.db", ["mine"])
    guest = make_db(tmp_path / "people" / "2" / "jobquest.db", ["hers", "also hers"])  # still in the WAL, not the .db file
    (tmp_path / "people" / "2" / "resume").mkdir()
    (tmp_path / "people" / "2" / "resume" / "resume.docx").write_bytes(b"PK not really a docx")
    (tmp_path / "jobquest.log").write_text("noise")
    (tmp_path / "squire-browser").mkdir()
    (tmp_path / "squire-browser" / "Cookies").write_text("Auto-apply's browser, not ours to copy")
    try:
        assert backup.due("2026-12-21")
        made = backup.run("2026-12-21")
        assert not backup.due("2026-12-21")
        with zipfile.ZipFile(made) as archive:
            names = set(archive.namelist())
            assert {"jobquest.db", "people/2/jobquest.db", "people/2/resume/resume.docx"} <= names
            assert not [n for n in names if n.endswith((".log", "-wal", "-shm")) or n.startswith(("squire-browser/", "backups/"))]
            archive.extract("people/2/jobquest.db", tmp_path / "check")
        copy = sqlite3.connect(tmp_path / "check" / "people" / "2" / "jobquest.db")
        assert [r[0] for r in copy.execute("SELECT text FROM notes ORDER BY rowid")] == ["hers", "also hers"]
        copy.close()
    finally:
        owner.close()
        guest.close()


def test_only_the_last_week_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    make_db(tmp_path / "jobquest.db", ["x"]).close()
    for day in range(1, 11):
        backup.run(f"2026-12-{day:02d}")
    kept = sorted(p.name for p in backup.folder().glob("jobquest-*.zip"))
    assert kept == [f"jobquest-2026-12-{d:02d}.zip" for d in range(4, 11)]
    assert backup.status()["kept"] == backup.KEEP
    assert not list(backup.folder().glob(".*"))  # no half-made files left behind


def test_a_database_that_vanished_isnt_recreated_and_the_rest_still_back_up(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    make_db(tmp_path / "jobquest.db", ["mine"]).close()
    gone = tmp_path / "people" / "3" / "jobquest.db"
    gone.parent.mkdir(parents=True)
    copy = tmp_path / "copy.db"
    try:
        backup._copy_database(gone, copy)  # removed a moment ago: read-only opening fails instead of making it again
    except sqlite3.Error:
        pass
    assert not gone.exists()
    with zipfile.ZipFile(backup.run("2026-12-22")) as archive:
        assert "jobquest.db" in archive.namelist()


def test_voices_and_removed_people_stay_out(tmp_path, monkeypatch):
    from jobquest import hosting

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "HOST_MODE", True)
    monkeypatch.setattr(hosting, "account_ids", lambda: [1, 2])
    make_db(tmp_path / "jobquest.db", ["mine"]).close()
    make_db(tmp_path / "people" / "2" / "jobquest.db", ["hers"]).close()
    make_db(tmp_path / "people" / "7" / "jobquest.db", ["removed, left behind"]).close()
    (tmp_path / "voices" / "hub").mkdir(parents=True)
    (tmp_path / "voices" / "hub" / "model.onnx").write_bytes(b"x" * 1000)
    with zipfile.ZipFile(backup.run("2026-12-23")) as archive:
        names = set(archive.namelist())
    assert "people/2/jobquest.db" in names
    assert not [n for n in names if n.startswith(("people/7/", "voices/"))]
