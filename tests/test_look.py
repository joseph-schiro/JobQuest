"""New default looks move people over once; looks they picked stay."""

from jobquest import settings


def test_the_old_default_look_moves_to_auto_once_and_picked_looks_stay():
    settings.update({"theme": "tabletop", "ui_version": 0})
    settings.migrate_look()
    assert settings.get("theme") == "auto" and settings.get("ui_version") == 14
    settings.update({"theme": "tabletop"})  # chosen again afterwards: it stays
    settings.migrate_look()
    assert settings.get("theme") == "tabletop"
    settings.update({"theme": "cozy", "ui_version": 0})  # any other pick is left alone
    settings.migrate_look()
    assert settings.get("theme") == "cozy"
    settings.update({"theme": "auto"})


def test_calm_moves_to_the_field_kit_once():
    settings.update({"theme": "calm-night", "ui_version": 8})
    settings.migrate_look()
    assert settings.get("theme") == "field-night" and settings.get("ui_version") == 14
    settings.update({"theme": "calm"})  # picked again later: it stays
    settings.migrate_look()
    assert settings.get("theme") == "calm"
    settings.update({"theme": "calm", "ui_version": 8})
    settings.migrate_look()
    assert settings.get("theme") == "field"
    settings.update({"theme": "auto"})
