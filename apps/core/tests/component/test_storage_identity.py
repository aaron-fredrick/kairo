"""Every service must use the same file storage, and notice when it does not."""

import shutil

import pytest

from kairo_core.__main__ import main
from kairo_core.infra.storage_identity import WrongStorageError
from tests.component.conftest import ADMIN_PASSWORD, join


def test_the_storage_is_recognised_after_a_restart(start):
    first = start().app.state.container.storage_id
    assert first
    assert start().app.state.container.storage_id == first


@pytest.mark.parametrize("problem", ["not mounted", "another server"])
def test_core_refuses_the_wrong_storage(start, tmp_path, problem):
    start()
    marker = tmp_path / "data" / "kairo-storage-id"
    if problem == "not mounted":
        shutil.rmtree(tmp_path / "data")
    else:
        marker.write_text("something else")
    with pytest.raises(WrongStorageError, match=problem):
        start()


def test_core_is_not_ready_while_its_folder_is_gone(client, tmp_path):
    marker = tmp_path / "data" / "kairo-storage-id"
    marker.rename(tmp_path / "elsewhere")
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["storage"] == "failed"
    (tmp_path / "elsewhere").rename(marker)
    assert client.get("/health/ready").status_code == 200


def test_moved_files_can_be_accepted(start, tmp_path, monkeypatch, database_url, capsys):
    guest = join(start())
    upload = guest.upload("a.txt", b"hello")
    assert upload
    (tmp_path / "data" / "kairo-storage-id").unlink()
    for name, value in {
        "JWT_SECRET": "test-secret-that-is-long-enough-to-use",
        "ADMIN_PASSWORD": ADMIN_PASSWORD,
        "DATABASE_URL": database_url,
        "DATA_DIR": str(tmp_path / "data"),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["kairo_core", "accept-storage"])
    assert main() == 0
    assert "now belongs" in capsys.readouterr().out
    start()
