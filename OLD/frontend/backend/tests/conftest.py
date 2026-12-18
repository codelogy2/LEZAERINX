"""تنظیمات مشترک تست‌ها: هر تست با دیتابیس موقت جدا اجرا می‌شود تا داده‌های واقعی کاربر دست نخورد."""

import pytest
import sqlite3

from golddesign.materials import database


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    seed_path = tmp_path / "seed.db"
    with sqlite3.connect(seed_path) as connection:
        connection.execute("CREATE TABLE test_seed (id INTEGER PRIMARY KEY)")
    monkeypatch.setattr(database, "DATABASE_DIR", data_dir)
    monkeypatch.setattr(database, "DATABASE_PATH", data_dir / "materials.db")
    monkeypatch.setattr(database, "LEGACY_DATABASE_PATH", tmp_path / "missing" / "materials.db")
    monkeypatch.setattr(database, "SEED_DATABASE_PATH", seed_path)
    yield data_dir / "materials.db"
