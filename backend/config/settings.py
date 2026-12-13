"""Configuration shared by the Python application and standalone executable."""

import os
import sys
from pathlib import Path


def _project_settings() -> dict[str, str | None]:
    """Read only the source project's optional .env without changing os.environ."""
    if getattr(sys, "frozen", False):
        return {}

    path = Path(__file__).resolve().parents[2] / ".env"
    try:
        with path.open(encoding="utf-8-sig") as stream:
            from dotenv import dotenv_values

            return dict(dotenv_values(stream=stream))
    except FileNotFoundError:
        return {}
    except ImportError as error:
        raise ValueError("Install python-dotenv from requirements.txt to read .env.") from error
    except UnicodeDecodeError as error:
        raise ValueError("Save the project .env file as UTF-8 and restart the application.") from error
    except OSError as error:
        raise ValueError(f"Cannot read the project .env file: {error}") from error


# Let the startup dialog report configuration errors before opening SQL Server.
_config_error = ""
try:
    _project = _project_settings()
except ValueError as error:
    _project = {}
    _config_error = str(error)


def _setting(name: str, default: str = "") -> str:
    value = os.environ.get(name, _project.get(name))
    return default if value is None else value.strip()


class Settings:
    """Process environment overrides project settings and built-in defaults."""

    APP_MODE = _setting("APP_MODE", "standalone").lower()
    DB_SERVER = _setting("DB_SERVER", r".\SQLEXPRESS")
    DB_NAME = _setting("DB_NAME", "MedicalStoreDB")
    DB_DRIVER = _setting("DB_DRIVER", "{ODBC Driver 17 for SQL Server}")

    REGISTRATION_HOST = _setting("REGISTRATION_HOST")
    REGISTRATION_PORT = _setting("REGISTRATION_PORT", "8443")
    REGISTRATION_CERT = _setting("REGISTRATION_CERT")
    REGISTRATION_KEY = _setting("REGISTRATION_KEY")
    REGISTRATION_CA = _setting("REGISTRATION_CA")

    LOW_STOCK_DEFAULT_THRESHOLD = 10
    NEAR_EXPIRY_DAYS_DEFAULT = 30

    @classmethod
    def is_client(cls) -> bool:
        if _config_error:
            raise ValueError(_config_error)
        if cls.APP_MODE not in ("standalone", "server", "client"):
            raise ValueError("Set APP_MODE to standalone, server or client.")
        for name in ("DB_SERVER", "DB_NAME", "DB_DRIVER"):
            if not getattr(cls, name):
                raise ValueError(f"{name} cannot be blank.")
        return cls.APP_MODE == "client"
