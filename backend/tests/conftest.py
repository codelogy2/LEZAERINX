"""تنظیمات مشترک تست‌ها: هر تست با دیتابیس موقت جدا اجرا می‌شود تا داده‌های واقعی کاربر دست نخورد."""

import pytest

from golddesign.materials import material_store


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(material_store, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(material_store, "DATABASE_PATH", tmp_path / "materials.db")
    yield tmp_path / "materials.db"
