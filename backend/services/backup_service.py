import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

import pyodbc

from backend.config.settings import Settings
from backend.database.connection import require_local_server
from backend.services.auth_service import AuthService, Session


def master_connection() -> pyodbc.Connection:
    """Admin connection to the master database, in autocommit mode.

    BACKUP and RESTORE cannot run inside a transaction, and RESTORE cannot
    run while connected to the database being restored.
    """
    conn_str = (
        f"DRIVER={Settings.DB_DRIVER};"
        f"SERVER={Settings.DB_SERVER};"
        "DATABASE=master;"
        "Trusted_Connection=yes;"
    )
    db = pyodbc.connect(conn_str, autocommit=True, timeout=3)
    try:
        require_local_server(db)
        return db
    except Exception:
        db.close()
        raise


def db_name() -> str:
    """Database name, quoted for use inside SQL text."""
    name = Settings.DB_NAME.replace("]", "]]")
    return f"[{name}]"


log = logging.getLogger("medicalstore.backup")
FILE_PREFIX = "MedicalStore_"


def backup_name() -> str:
    """File name like MedicalStore_20260131_235959.bak"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{FILE_PREFIX}{stamp}.bak"


class BackupService:
    """Local SQL Server database backup/restore for the single-store deployment.

    SQL Server writes and reads the file itself, so the path must be on the
    same computer and the SQL Server service account needs write access to that folder.
    Restoring closes every other connection, so the app should log out afterwards.
    Only an admin may back up or restore. Every file is checked with RESTORE VERIFYONLY
    right after it is written and before it is restored.
    """

    def __init__(self, connect: Callable[[], pyodbc.Connection] = master_connection):
        self.connect = connect

    def backup_to_folder(self, session: Session, folder: Path) -> Path:
        """Back up into a new MedicalStore_YYYYMMDD_HHMMSS.bak file inside the folder."""
        AuthService().require_admin(session)
        folder = Path(folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        base = folder / backup_name()
        destination = base
        index = 1
        # Reserve the name before SQL Server's WITH INIT can overwrite another backup.
        while True:
            try:
                destination.touch(exist_ok=False)
                break
            except FileExistsError:
                destination = base.with_name(f"{base.stem}_{index}.bak")
                index += 1
        try:
            return self._write_backup(session, destination)
        except Exception:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                log.warning("Could not remove failed backup %s", destination, exc_info=True)
            raise

    def backup_to_file(self, session: Session, destination: Path) -> Path:
        AuthService().require_admin(session)
        destination = Path(destination).resolve()
        if destination.suffix.lower() != ".bak":
            destination = destination.with_suffix(".bak")
        destination.parent.mkdir(parents=True, exist_ok=True)
        return self._write_backup(session, destination)

    def _write_backup(self, session: Session, destination: Path) -> Path:
        connection = self.connect()
        try:
            cursor = connection.cursor()
            sql = f"BACKUP DATABASE {db_name()} TO DISK = ? WITH INIT"
            cursor.execute(sql, (str(destination),))
            self.finish(cursor)
            self.verify(cursor, destination)
        except Exception:
            log.exception("backup to %s failed", destination)
            raise
        finally:
            connection.close()
        log.info("backup saved to %s by %s", destination, session.user.username)
        return destination

    def restore_from_file(self, session: Session, source: Path) -> None:
        AuthService().require_admin(session)
        source = Path(source).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Backup file not found: {source}")
        connection = self.connect()
        try:
            cursor = connection.cursor()
            self.verify(cursor, source)
            cursor.execute(f"ALTER DATABASE {db_name()} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            try:
                cursor.execute(f"RESTORE DATABASE {db_name()} FROM DISK = ? WITH REPLACE", (str(source),))
                self.finish(cursor)
            finally:
                cursor.execute(f"ALTER DATABASE {db_name()} SET MULTI_USER")
        except Exception:
            log.exception("restore from %s failed", source)
            raise
        finally:
            connection.close()
        log.info("database restored from %s by %s", source, session.user.username)

    def backup_on_exit(self, session: Session, folder: str) -> None:
        """Called when the app closes. It never raises, so a failed backup cannot block closing."""
        if session.user.role != "admin" or not folder:
            return
        try:
            self.backup_to_folder(session, Path(folder))
        except Exception:
            log.error("backup on exit failed")

    def verify(self, cursor: pyodbc.Cursor, path: Path) -> None:
        """Make sure SQL Server can read the backup file. Raises pyodbc.Error if it cannot."""
        cursor.execute("RESTORE VERIFYONLY FROM DISK = ?", (str(path),))
        self.finish(cursor)

    def finish(self, cursor: pyodbc.Cursor) -> None:
        """BACKUP/RESTORE send progress messages as extra result sets. Read them all so the command completes."""
        while cursor.nextset():
            pass
