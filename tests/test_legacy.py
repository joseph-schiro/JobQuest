import sqlite3

from jobquest import legacy, settings


def _old_install(folder):
    folder.mkdir()
    db = sqlite3.connect(folder / "jobbot.db")
    db.execute("CREATE TABLE profile (id INTEGER PRIMARY KEY, resume_filename TEXT)")
    db.execute("INSERT INTO profile VALUES (1, 'resume.docx')")
    db.commit()
    db.close()
    (folder / "uploads").mkdir()
    (folder / "uploads" / "resume.docx").write_bytes(b"resume")


def test_data_is_copied_from_the_old_name(tmp_path):
    old, new = tmp_path / "JobBot", tmp_path / "JobQuest"
    _old_install(old)
    done = legacy.migrate_data(old, new)
    assert done and "your data" in done[0]
    copied = sqlite3.connect(new / "jobquest.db")
    assert copied.execute("SELECT resume_filename FROM profile").fetchone() == ("resume.docx",)
    copied.close()
    assert (new / "uploads" / "resume.docx").read_bytes() == b"resume"
    assert (old / "jobbot.db").exists()  # the old folder stays as a backup


def test_data_migration_never_overwrites_jobquest_data(tmp_path):
    old, new = tmp_path / "JobBot", tmp_path / "JobQuest"
    _old_install(old)
    new.mkdir()
    (new / "jobquest.db").write_bytes(b"already here")
    assert legacy.migrate_data(old, new) == []
    assert (new / "jobquest.db").read_bytes() == b"already here"


def test_nothing_to_migrate_on_a_fresh_install(tmp_path):
    assert legacy.migrate_data(tmp_path / "JobBot", tmp_path / "JobQuest") == []


def test_saved_keys_move_to_the_new_name(monkeypatch):
    store = {("JobBot", "claude_api_key"): "sk-old"}
    monkeypatch.setattr("keyring.get_password", lambda service, name: store.get((service, name)))
    monkeypatch.setattr("keyring.set_password", lambda service, name, value: store.__setitem__((service, name), value))
    monkeypatch.setattr("keyring.delete_password", lambda service, name: store.pop((service, name)))
    assert legacy.migrate_secrets() == ["moved saved keys: claude_api_key"]
    assert store == {(settings.KEYRING_SERVICE, "claude_api_key"): "sk-old"}
