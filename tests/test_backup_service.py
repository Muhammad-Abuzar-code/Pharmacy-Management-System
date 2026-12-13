import re

import pytest

from backend.services.backup_service import BackupService, backup_name
from fakes import FakeSession


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        self.connection.calls.append((sql, params))
        if self.connection.fail_on and self.connection.fail_on in sql:
            raise RuntimeError("sql failed")

    def nextset(self):
        return False


class FakeMaster:
    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


def make_service(master):
    return BackupService(lambda: master)


def kinds(master):
    return [" ".join(sql.split()[:2]) for sql, _ in master.calls]


def test_backup_name_format():
    assert re.fullmatch(r"MedicalStore_\d{8}_\d{6}\.bak", backup_name())


def test_backup_runs_then_verifies(tmp_path):
    master = FakeMaster()
    path = make_service(master).backup_to_folder(FakeSession("admin"), tmp_path)
    assert path.parent == tmp_path
    assert path.name.startswith("MedicalStore_")
    assert kinds(master) == ["BACKUP DATABASE", "RESTORE VERIFYONLY"]
    assert master.calls[1][1] == (str(path),)
    assert master.closed


def test_same_second_backup_preserves_existing_file(tmp_path, monkeypatch):
    name = "MedicalStore_20261213_120000.bak"
    monkeypatch.setattr("backend.services.backup_service.backup_name", lambda: name)
    existing = tmp_path / name
    existing.write_bytes(b"previous backup")
    master = FakeMaster()
    path = make_service(master).backup_to_folder(FakeSession("admin"), tmp_path)
    assert path != existing
    assert master.calls[0][1] == (str(path),)
    assert existing.read_bytes() == b"previous backup"


def test_relative_backup_folder_is_absolute_for_sql_server(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    master = FakeMaster()
    path = make_service(master).backup_to_folder(FakeSession("admin"), "copies")
    assert path.parent == tmp_path / "copies"
    assert master.calls[0][1] == (str(path),)


def test_backup_adds_bak_extension(tmp_path):
    path = make_service(FakeMaster()).backup_to_file(FakeSession("admin"), tmp_path / "copy")
    assert path.suffix == ".bak"


def test_failed_verify_raises(tmp_path):
    master = FakeMaster(fail_on="VERIFYONLY")
    with pytest.raises(RuntimeError):
        make_service(master).backup_to_file(FakeSession("admin"), tmp_path / "a.bak")
    assert master.closed


def test_cashier_cannot_backup_or_restore(tmp_path):
    master = FakeMaster()
    service = make_service(master)
    file = tmp_path / "a.bak"
    file.write_text("x")
    with pytest.raises(PermissionError):
        service.backup_to_file(FakeSession("cashier"), file)
    with pytest.raises(PermissionError):
        service.restore_from_file(FakeSession("cashier"), file)
    assert master.calls == []


def test_restore_verifies_before_restoring(tmp_path):
    master = FakeMaster()
    file = tmp_path / "a.bak"
    file.write_text("x")
    make_service(master).restore_from_file(FakeSession("admin"), file)
    assert kinds(master) == ["RESTORE VERIFYONLY", "ALTER DATABASE", "RESTORE DATABASE", "ALTER DATABASE"]
    assert "SINGLE_USER" in master.calls[1][0]
    assert "MULTI_USER" in master.calls[3][0]


def test_bad_backup_is_never_restored(tmp_path):
    master = FakeMaster(fail_on="VERIFYONLY")
    file = tmp_path / "a.bak"
    file.write_text("x")
    with pytest.raises(RuntimeError):
        make_service(master).restore_from_file(FakeSession("admin"), file)
    assert len(master.calls) == 1


def test_database_is_reopened_when_restore_fails(tmp_path):
    master = FakeMaster(fail_on="RESTORE DATABASE")
    file = tmp_path / "a.bak"
    file.write_text("x")
    with pytest.raises(RuntimeError):
        make_service(master).restore_from_file(FakeSession("admin"), file)
    assert "MULTI_USER" in master.calls[-1][0]


def test_restore_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        make_service(FakeMaster()).restore_from_file(FakeSession("admin"), tmp_path / "none.bak")


def test_backup_on_exit_never_raises(tmp_path):
    master = FakeMaster(fail_on="BACKUP")
    make_service(master).backup_on_exit(FakeSession("admin"), str(tmp_path))
    assert not list(tmp_path.glob("*.bak"))


def test_backup_on_exit_skips_cashier_and_empty_folder(tmp_path):
    master = FakeMaster()
    service = make_service(master)
    service.backup_on_exit(FakeSession("cashier"), str(tmp_path))
    service.backup_on_exit(FakeSession("admin"), "")
    assert master.calls == []
