
from pathlib import Path
import re
import sqlite3


# مسیر دیتابیس:
# backend/data/materials.db
BACKEND_DIR = Path(__file__).resolve().parents[3]
DATABASE_DIR = BACKEND_DIR / "data"
DATABASE_PATH = DATABASE_DIR / "materials.db"


def get_connection():
    """اتصال به دیتابیس را ایجاد می‌کند."""
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    return connection


def init_database():
    """اگر دیتابیس یا جدول مواد وجود نداشته باشد، آن را ایجاد می‌کند."""

    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS materials (
                material_id TEXT PRIMARY KEY,
                name_fa TEXT NOT NULL,
                name_en TEXT NOT NULL,
                density_g_cm3 REAL NOT NULL,
                category TEXT NOT NULL DEFAULT 'alloy',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CHECK (density_g_cm3 > 0)
            )
        """)


def _validate_material(material_id, name_fa, name_en, density):
    """اعتبارسنجی اطلاعات قبل از ذخیره در دیتابیس."""

    if not isinstance(material_id, str) or not material_id.strip():
        raise ValueError("شناسه ماده معتبر نیست.")

    # شناسه فقط شامل حروف انگلیسی کوچک، عدد و آندرلاین باشد.
    if not re.fullmatch(r"[a-z0-9_]+", material_id):
        raise ValueError(
            "شناسه فقط می‌تواند شامل حروف انگلیسی کوچک، عدد و آندرلاین باشد."
        )

    if not isinstance(name_fa, str) or not name_fa.strip():
        raise ValueError("نام فارسی ماده الزامی است.")

    if not isinstance(name_en, str) or not name_en.strip():
        raise ValueError("نام انگلیسی ماده الزامی است.")

    if isinstance(density, bool) or not isinstance(density, (int, float)):
        raise ValueError("چگالی باید عددی باشد.")

    if density <= 0:
        raise ValueError("چگالی باید بزرگ‌تر از صفر باشد.")


def add_material(
    material_id: str,
    name_fa: str,
    name_en: str,
    density: float,
    category: str = "alloy"
):
    """یک ماده یا آلیاژ جدید به دیتابیس اضافه می‌کند."""

    _validate_material(material_id, name_fa, name_en, density)

    if not isinstance(category, str) or not category.strip():
        raise ValueError("دسته‌بندی ماده معتبر نیست.")

    init_database()

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO materials (
                material_id,
                name_fa,
                name_en,
                density_g_cm3,
                category
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            material_id.strip(),
            name_fa.strip(),
            name_en.strip(),
            float(density),
            category.strip()
        ))


def update_material(
    material_id: str,
    name_fa: str,
    name_en: str,
    density: float,
    category: str = "alloy"
):
    """اطلاعات یک ماده موجود را ویرایش می‌کند."""

    _validate_material(material_id, name_fa, name_en, density)

    if not isinstance(category, str) or not category.strip():
        raise ValueError("دسته‌بندی ماده معتبر نیست.")

    init_database()

    with get_connection() as connection:
        cursor = connection.execute("""
            UPDATE materials
            SET
                name_fa = ?,
                name_en = ?,
                density_g_cm3 = ?,
                category = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE material_id = ?
        """, (
            name_fa.strip(),
            name_en.strip(),
            float(density),
            category.strip(),
            material_id.strip()
        ))

        if cursor.rowcount == 0:
            raise ValueError("ماده موردنظر در دیتابیس پیدا نشد.")


def delete_material(material_id: str):
    """یک ماده را با شناسه آن از دیتابیس حذف می‌کند."""

    if not isinstance(material_id, str) or not material_id.strip():
        raise ValueError("شناسه ماده معتبر نیست.")

    init_database()

    with get_connection() as connection:
        cursor = connection.execute("""
            DELETE FROM materials
            WHERE material_id = ?
        """, (material_id.strip(),))

        if cursor.rowcount == 0:
            raise ValueError("ماده موردنظر در دیتابیس پیدا نشد.")


def get_material(material_id: str):
    """اطلاعات یک ماده را بر اساس شناسه برمی‌گرداند."""

    if not isinstance(material_id, str) or not material_id.strip():
        raise ValueError("شناسه ماده معتبر نیست.")

    init_database()

    with get_connection() as connection:
        row = connection.execute("""
            SELECT *
            FROM materials
            WHERE material_id = ?
        """, (material_id.strip(),)).fetchone()

    return dict(row) if row else None


def get_all_materials():
    """تمام مواد ذخیره‌شده را همراه با مشخصاتشان برمی‌گرداند."""

    init_database()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT *
            FROM materials
            ORDER BY material_id
        """).fetchall()

    return [dict(row) for row in rows]
