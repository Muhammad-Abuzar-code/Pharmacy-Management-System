from backend.services.settings_service import AppSettings, SettingsService


def test_load_returns_defaults_when_file_is_missing(tmp_path):
    settings = SettingsService(tmp_path / "missing.json").load()
    assert settings == AppSettings()
    assert settings.currency_symbol == "Rs "


def test_save_then_load_round_trips(tmp_path):
    service = SettingsService(tmp_path / "settings.json")
    saved = AppSettings("City Pharmacy", "123 Main Street", "+1-555-0100", "info@city.com", "PKR Rs", 15, 45)
    service.save(saved)
    assert service.load() == saved
    assert saved.currency_symbol == "Rs "


def test_load_falls_back_to_defaults_for_corrupt_file(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert SettingsService(path).load() == AppSettings()


def test_load_ignores_files_with_unknown_fields(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"unexpected": 1}', encoding="utf-8")
    assert SettingsService(path).load() == AppSettings()
