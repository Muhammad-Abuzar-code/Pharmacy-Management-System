import json

import pytest

from backend.config.paths import app_data_dir
from backend.services.settings_service import AppSettings, SettingsService


def good():
    return AppSettings("City Pharmacy", currency="PKR", low_stock_threshold=5, expiry_alert_days=30)


def test_valid_settings_round_trip_including_backup_fields(tmp_path):
    service = SettingsService(tmp_path / "s.json")
    saved = good()
    saved.backup_folder = "D:/backups"
    saved.auto_backup_on_exit = True
    service.save(saved)
    loaded = service.load()
    assert loaded.backup_folder == "D:/backups"
    assert loaded.auto_backup_on_exit is True


def test_zero_thresholds_are_allowed(tmp_path):
    settings = good()
    settings.low_stock_threshold = 0
    settings.expiry_alert_days = 0
    SettingsService(tmp_path / "s.json").save(settings)


@pytest.mark.parametrize("field, value", [
    ("pharmacy_name", ""),
    ("pharmacy_name", "   "),
    ("currency", ""),
    ("low_stock_threshold", -1),
    ("expiry_alert_days", -1),
    ("low_stock_threshold", "10"),
    ("low_stock_threshold", True),
    ("expiry_alert_days", False),
    ("pharmacy_name", 123),
    ("backup_folder", None),
    ("auto_backup_on_exit", "false"),
])
def test_invalid_settings_are_refused_and_nothing_is_written(tmp_path, field, value):
    path = tmp_path / "s.json"
    settings = good()
    setattr(settings, field, value)
    with pytest.raises(ValueError):
        SettingsService(path).save(settings)
    assert not path.exists()


def test_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    service = SettingsService(path)
    service.save(good())
    before = path.read_text(encoding="utf-8")

    def broken_replace(source, target):
        raise OSError("disk full")

    monkeypatch.setattr("backend.services.settings_service.os.replace", broken_replace)
    changed = good()
    changed.pharmacy_name = "Other"
    with pytest.raises(OSError):
        service.save(changed)
    assert path.read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("*.tmp"))
    assert json.loads(before)["pharmacy_name"] == "City Pharmacy"


def test_save_leaves_no_temp_file(tmp_path):
    SettingsService(tmp_path / "s.json").save(good())
    assert [p.name for p in tmp_path.iterdir()] == ["s.json"]


def test_app_data_dir_uses_appdata_and_creates_the_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    folder = app_data_dir()
    assert folder == tmp_path / "MedicalStore"
    assert folder.is_dir()


def test_default_settings_file_lives_in_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    service = SettingsService()
    assert service.path == tmp_path / "MedicalStore" / "app_settings.json"


def test_load_ignores_invalid_preferences_but_keeps_valid_values(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"pharmacy_name": "City Pharmacy", "low_stock_threshold": "ten",
                                "expiry_alert_days": -1, "auto_backup_on_exit": "false",
                                "backup_folder": None, "future_option": 1}), encoding="utf-8-sig")
    assert SettingsService(path).load() == AppSettings("City Pharmacy")


@pytest.mark.parametrize("frozen", [True, False])
def test_settings_ignore_unrelated_working_directory(tmp_path, monkeypatch, frozen):
    import runpy
    import sys
    from backend.config import settings

    (tmp_path / ".env").write_text("DB_NAME=Unrelated\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.delenv("DB_NAME", raising=False)
    monkeypatch.setenv("DB_SERVER", "  sample-server  ")
    config = runpy.run_path(settings.__file__)["Settings"]
    assert config.DB_NAME != "Unrelated"
    assert config.DB_SERVER == "sample-server"


@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    import runpy
    import sys
    from pathlib import Path
    from backend.config import settings

    module = tmp_path / "backend" / "config" / "settings.py"
    module.parent.mkdir(parents=True)
    module.write_bytes(Path(settings.__file__).read_bytes())
    for name in ("APP_MODE", "DB_SERVER", "DB_NAME", "DB_DRIVER", "REGISTRATION_CERT"):
        monkeypatch.delenv(name, raising=False)

    def load(frozen=False):
        monkeypatch.setattr(sys, "frozen", frozen, raising=False)
        return runpy.run_path(str(module))["Settings"]

    return load


def test_standalone_defaults_match_executable(isolated_config):
    for config in (isolated_config(), isolated_config(frozen=True)):
        assert config.DB_SERVER == r".\SQLEXPRESS"
        assert config.DB_NAME == "MedicalStoreDB"
        assert config.is_client() is False


def test_dotenv_is_local_to_source_and_respects_overrides(tmp_path, monkeypatch, isolated_config):
    import os

    monkeypatch.setenv("DB_NAME", "Override")
    (tmp_path / ".env").write_text(
        'APP_MODE=CLIENT\nDB_NAME=Sample\nREGISTRATION_CERT="  C:/Store Files/store.pem  "\n',
        encoding="utf-8-sig",
    )
    source = isolated_config()
    assert source.DB_NAME == "Override"
    assert source.is_client()
    assert source.REGISTRATION_CERT == "C:/Store Files/store.pem"
    assert "APP_MODE" not in os.environ
    assert not isolated_config(frozen=True).is_client()


def test_bad_env_encoding_reports_configuration_error(tmp_path, isolated_config):
    (tmp_path / ".env").write_bytes(b"DB_NAME=\xff")
    source = isolated_config()
    with pytest.raises(ValueError, match="UTF-8"):
        source.is_client()
    assert not isolated_config(frozen=True).is_client()


@pytest.mark.parametrize("key", ["DB_SERVER", "DB_NAME", "DB_DRIVER"])
def test_blank_database_settings_fail_before_connecting(monkeypatch, key):
    from backend.config.settings import Settings

    monkeypatch.setattr(Settings, key, "")
    with pytest.raises(ValueError, match=key):
        Settings.is_client()
