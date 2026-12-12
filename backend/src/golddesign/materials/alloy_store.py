"""ذخیره و بازیابی سوابق تحلیل ترکیب آلیاژها."""

import json
from typing import Any

from .material_store import get_connection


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
