"""ذخیره و بازیابی سوابق تحلیل ترکیب آلیاژها."""

import json
import logging
import sqlite3
from typing import Any

from . import database

get_connection = database.get_connection

logger = logging.getLogger("uvicorn.error")


def init_alloy_history() -> None:
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS alloy_analysis_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL DEFAULT '',
                composition_json TEXT NOT NULL,
                density_g_cm3 REAL NOT NULL,
                risk_level TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def init_material_compositions() -> None:
    """جدول ترکیب مواد «محاسبه‌شده» (ماده‌ای که از یک تحلیل آلیاژ ساخته شده است)."""
    from .material_store import init_database

    init_database()
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS material_compositions (
                material_id TEXT PRIMARY KEY,
                composition_json TEXT NOT NULL,
                source_history_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def save_material_composition(material_id: str, composition: dict[str, float],
                              source_history_id: int | None) -> None:
    init_material_compositions()
    with get_connection() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO material_compositions "
            "(material_id, composition_json, source_history_id) VALUES (?, ?, ?)",
            (material_id, json.dumps(composition, ensure_ascii=False), source_history_id),
        )
    logger.info(
        "SQLite commit succeeded: operation=save_material_composition material_id=%s database=%s",
        material_id,
        database.DATABASE_PATH.resolve(),
    )


def save_calculated_material(material_id: str, name_fa: str, name_en: str, density: float,
                             composition: dict[str, float], source_history_id: int) -> None:
    """Insert the selectable material and its exact composition in one transaction."""
    from .material_store import _validate_material, init_database

    _validate_material(material_id, name_fa, name_en, density)
    init_database()
    init_material_compositions()
    try:
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO materials "
                "(material_id, name_fa, name_en, density_g_cm3, category) "
                "VALUES (?, ?, ?, ?, ?)",
                (material_id, name_fa, name_en, float(density), "calculated_alloy"),
            )
            connection.execute(
                "INSERT INTO material_compositions "
                "(material_id, composition_json, source_history_id) VALUES (?, ?, ?)",
                (material_id, json.dumps(composition, ensure_ascii=False), source_history_id),
            )
    except sqlite3.IntegrityError:
        logger.info(
            "Calculated alloy already has a selectable material: material_id=%s",
            material_id,
        )
        raise
    except sqlite3.Error:
        logger.exception(
            "SQLite transaction failed: operation=save_calculated_material material_id=%s database=%s",
            material_id,
            database.DATABASE_PATH.resolve(),
        )
        raise
    logger.info(
        "SQLite commit succeeded: operation=save_calculated_material material_id=%s source_history_id=%s database=%s",
        material_id,
        source_history_id,
        database.DATABASE_PATH.resolve(),
    )


def get_material_compositions() -> dict[str, dict]:
    """نگاشت material_id -> {composition, source_history_id}."""
    init_material_compositions()
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT material_id, composition_json, source_history_id FROM material_compositions"
        ).fetchall()
    return {
        row["material_id"]: {
            "composition": json.loads(row["composition_json"]),
            "source_history_id": row["source_history_id"],
        }
        for row in rows
    }


def delete_material_composition(material_id: str) -> None:
    init_material_compositions()
    with get_connection() as connection:
        connection.execute("DELETE FROM material_compositions WHERE material_id = ?", (material_id,))


def get_alloy_history_item(history_id: int) -> dict | None:
    init_alloy_history()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, name, composition_json, density_g_cm3, risk_level, result_json, created_at "
            "FROM alloy_analysis_history WHERE id = ?", (history_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["composition"] = json.loads(item.pop("composition_json"))
    item["result"] = json.loads(item.pop("result_json"))
    return item


def save_alloy_analysis(name: str, composition: dict[str, float], result: dict[str, Any]) -> dict:
    try:
        init_alloy_history()
        with get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO alloy_analysis_history
                    (name, composition_json, density_g_cm3, risk_level, result_json)
                VALUES (?, ?, ?, ?, ?)
            """, (
                name.strip(),
                json.dumps(composition, ensure_ascii=False),
                float(result["density"]),
                result["risk_level"],
                json.dumps(result, ensure_ascii=False),
            ))
            row_id = cursor.lastrowid
    except sqlite3.Error:
        logger.exception("SQLite failure in save_alloy_analysis; database=%s", database.DATABASE_PATH.resolve())
        raise
    logger.info(
        "SQLite commit succeeded: operation=save_alloy_analysis history_id=%s database=%s",
        row_id,
        database.DATABASE_PATH.resolve(),
    )
    return {"id": row_id, "name": name.strip(), "composition": composition,
            "density_g_cm3": float(result["density"]), "risk_level": result["risk_level"]}


def get_alloy_history(limit: int | None = None) -> list[dict]:
    """تمام سوابق را برمی‌گرداند؛ در صورت تعیین limit، خروجی محدود می‌شود."""
    init_alloy_history()
    query = """
        SELECT id, name, composition_json, density_g_cm3, risk_level, result_json, created_at
        FROM alloy_analysis_history
        ORDER BY id DESC
    """
    with get_connection() as connection:
        if limit is None:
            rows = connection.execute(query).fetchall()
        else:
            rows = connection.execute(query + " LIMIT ?", (max(1, min(int(limit), 5000)),)).fetchall()
    linked = {
        info["source_history_id"]: material_id
        for material_id, info in get_material_compositions().items()
        if info["source_history_id"] is not None
    }
    items = []
    for row in rows:
        item = dict(row)
        item["composition"] = json.loads(item.pop("composition_json"))
        item["result"] = json.loads(item.pop("result_json"))
        item["material_id"] = linked.get(item["id"])
        items.append(item)
    return items
