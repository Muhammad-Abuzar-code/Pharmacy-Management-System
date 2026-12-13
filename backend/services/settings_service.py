import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Optional

from backend.config.paths import app_data_dir
from backend.config.settings import Settings

FILE_NAME = "app_settings.json"
CURRENCIES = ("PKR",)


@dataclass
class AppSettings:
    pharmacy_name: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    currency: str = "PKR"
    low_stock_threshold: int = Settings.LOW_STOCK_DEFAULT_THRESHOLD
    expiry_alert_days: int = Settings.NEAR_EXPIRY_DAYS_DEFAULT
    backup_folder: str = ""
    auto_backup_on_exit: bool = False

    @property
    def currency_symbol(self) -> str:
        return "Rs "


def _valid_preference(name: str, value: object, default: object) -> bool:
    # JSON booleans are also Python integers, but cannot be alert thresholds.
    if type(value) is not type(default):
        return False
    if type(value) is int:
        return value >= 0
    if name in ("pharmacy_name", "currency"):
        return isinstance(value, str) and bool(value.strip())
    return True


def check_settings(settings: AppSettings) -> None:
    """Raise ValueError if a setting is not allowed."""
    for field in fields(settings):
        if not _valid_preference(field.name, getattr(settings, field.name), field.default):
            label = field.name.replace("_", " ").capitalize()
            if field.name in ("pharmacy_name", "currency"):
                raise ValueError(f"{label} is required.")
            if type(field.default) is int:
                raise ValueError(f"{label} must be a whole number of zero or more.")
            raise ValueError(f"{label} is invalid.")


class SettingsService:
    """Stores store-wide preferences in a local JSON file."""

    def __init__(self, path: Optional[Path] = None):
        if path is None:
            path = app_data_dir() / FILE_NAME
        self.path = path

    def load(self) -> AppSettings:
        """Load saved settings or return defaults."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return AppSettings()
        if not isinstance(data, dict):
            return AppSettings()
        return AppSettings(**{
            field.name: data[field.name] for field in fields(AppSettings)
            if field.name in data and _valid_preference(field.name, data[field.name], field.default)
        })

    def save(self, settings: AppSettings) -> None:
        """Check the settings, then save them. The old file stays safe if the write fails."""
        check_settings(settings)
        text = json.dumps(asdict(settings), indent=2)
        temp = NamedTemporaryFile(mode="w", dir=self.path.parent, encoding="utf-8",
                                  suffix=".tmp", delete=False)
        try:
            with temp:
                temp.write(text)
            os.replace(temp.name, self.path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
