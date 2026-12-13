import os
from hashlib import sha256
from pathlib import Path


def app_data_dir() -> Path:
    """Folder for settings, logs and other app files. It is created if it is missing."""
    base = os.environ.get("APPDATA")
    if base:
        folder = Path(base) / "MedicalStore"
    else:
        folder = Path.home() / ".MedicalStore"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def client_welcome_marker() -> Path:
    """Only controls the client welcome link. It never grants permissions."""
    from backend.config.settings import Settings

    store = f"{Settings.DB_SERVER}/{Settings.DB_NAME}".casefold()
    key = sha256(store.encode()).hexdigest()[:24]
    base = Path(os.environ.get("PROGRAMDATA", str(Path.home())))
    return base / "MedicalStore" / f"client-{key}.done"
