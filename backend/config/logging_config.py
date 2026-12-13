import logging
from logging.handlers import RotatingFileHandler

from backend.config.paths import app_data_dir

LOG_NAME = "medicalstore.log"
MAX_BYTES = 1_000_000
BACKUPS = 5
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def start_logging() -> None:
    """Send log lines to a rotating file in the app data folder. Safe to call twice."""
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, RotatingFileHandler):
            return
    handler = RotatingFileHandler(app_data_dir() / LOG_NAME, maxBytes=MAX_BYTES, backupCount=BACKUPS,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter(FORMAT))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
