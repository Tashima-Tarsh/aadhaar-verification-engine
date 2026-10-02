from pathlib import Path
import pytest
from scripts.start_local import prepare_environment, write_private


def test_restart_preserves_encryption_keys_and_database(tmp_path):
    first = prepare_environment(tmp_path)
    settings = tmp_path / '.local-data/settings.env'
    original = settings.read_bytes()
    database = tmp_path / '.local-data/verification.sqlite3'
    database.write_bytes(b'persisted-database')
    second = prepare_environment(tmp_path)
    assert first == second
    assert settings.read_bytes() == original
    assert database.read_bytes() == b'persisted-database'
    assert len(first['ENCRYPTION_KEY']) == 64


def test_existing_secret_cannot_be_overwritten(tmp_path):
    path = tmp_path / 'secret'
    write_private(path, 'original')
    with pytest.raises(FileExistsError):
        write_private(path, 'replacement')
    assert path.read_text() == 'original'


def test_corrupt_existing_configuration_is_preserved(tmp_path):
    folder = tmp_path / '.local-data'
    folder.mkdir()
    path = folder / 'settings.env'
    path.write_text('ENVIRONMENT=local\n')
    with pytest.raises(RuntimeError, match='incomplete'):
        prepare_environment(tmp_path)
    assert path.read_text() == 'ENVIRONMENT=local\n'
