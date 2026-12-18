import hashlib
import sqlite3

import pytest

from golddesign.materials import database


def _create_db(path, marker):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE marker (value TEXT NOT NULL)")
        connection.execute("INSERT INTO marker(value) VALUES (?)", (marker,))


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_missing_portable_database_is_migrated_without_changing_legacy(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy" / "materials.db"
    destination_dir = tmp_path / "portable" / "data"
    destination = destination_dir / "materials.db"
    _create_db(legacy, "kept")
    source_hash = _sha256(legacy)

    monkeypatch.setattr(database, "DATABASE_DIR", destination_dir)
    monkeypatch.setattr(database, "DATABASE_PATH", destination)
    monkeypatch.setattr(database, "LEGACY_DATABASE_PATH", legacy)
    monkeypatch.setattr(database, "SEED_DATABASE_PATH", tmp_path / "missing-seed.db")

    result = database.ensure_database()

    assert result["mode"] == "migrated"
    assert result["counts"]["materials"] is None
    assert destination.exists()
    assert _sha256(legacy) == source_hash
    with sqlite3.connect(f"{destination.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute("SELECT value FROM marker").fetchone()[0] == "kept"


def test_existing_portable_database_is_never_overwritten(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.db"
    destination = tmp_path / "portable" / "data" / "materials.db"
    _create_db(legacy, "legacy")
    _create_db(destination, "portable")
    destination_hash = _sha256(destination)

    monkeypatch.setattr(database, "DATABASE_DIR", destination.parent)
    monkeypatch.setattr(database, "DATABASE_PATH", destination)
    monkeypatch.setattr(database, "LEGACY_DATABASE_PATH", legacy)
    monkeypatch.setattr(database, "SEED_DATABASE_PATH", tmp_path / "missing-seed.db")

    result = database.ensure_database()

    assert result["mode"] == "existing"
    assert _sha256(destination) == destination_hash
    with sqlite3.connect(f"{destination.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute("SELECT value FROM marker").fetchone()[0] == "portable"


def test_invalid_legacy_database_fails_without_creating_empty_destination(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy" / "materials.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"not a SQLite database")
    destination_dir = tmp_path / "portable" / "data"
    destination = destination_dir / "materials.db"

    monkeypatch.setattr(database, "DATABASE_DIR", destination_dir)
    monkeypatch.setattr(database, "DATABASE_PATH", destination)
    monkeypatch.setattr(database, "LEGACY_DATABASE_PATH", legacy)
    monkeypatch.setattr(database, "SEED_DATABASE_PATH", tmp_path / "valid-seed.db")
    _create_db(database.SEED_DATABASE_PATH, "seed")

    with pytest.raises(sqlite3.DatabaseError):
        database.ensure_database()
    assert not destination.exists()
