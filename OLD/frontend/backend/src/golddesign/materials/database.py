"""Central SQLite paths, safe first-run migration, and transaction management."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Iterator

logger = logging.getLogger("uvicorn.error")

APPLICATION_DIR = Path(__file__).resolve().parents[4]
_configured_data_dir = os.environ.get("GOLDDESIGN_DATA_DIR")
DATABASE_DIR = (
    Path(_configured_data_dir).expanduser().resolve()
    if _configured_data_dir
    else (APPLICATION_DIR / "data").resolve()
)
DATABASE_PATH = DATABASE_DIR / "materials.db"

_legacy_data_dir = os.environ.get("GOLDDESIGN_LEGACY_DATA_DIR")
if _legacy_data_dir:
    LEGACY_DATABASE_PATH = Path(_legacy_data_dir).expanduser().resolve() / "materials.db"
else:
    _local_app_data = Path(
        os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    ).expanduser()
    LEGACY_DATABASE_PATH = (_local_app_data / "GoldDesign" / "data" / "materials.db").resolve()

SEED_DATABASE_PATH = (APPLICATION_DIR / "backend" / "data" / "materials.db").resolve()


def _readonly_connection(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)


def _snapshot(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Database file not found: {path}")
    if path.stat().st_size == 0:
        raise sqlite3.DatabaseError(f"Database file is empty: {path}")

    connection = _readonly_connection(path)
    try:
        check = connection.execute("PRAGMA quick_check").fetchone()
        if not check or check[0] != "ok":
            raise sqlite3.DatabaseError(f"Database integrity check failed for {path}: {check}")
        schema = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_schema "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        tables = [row[1] for row in schema if row[0] == "table"]
        counts = {}
        for table in ("materials", "alloy_analysis_history", "material_compositions"):
            if table in tables:
                quoted = '"' + table.replace('"', '""') + '"'
                counts[table] = connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
            else:
                counts[table] = None
    finally:
        connection.close()
    return {"schema": schema, "counts": counts}


def _backup_database(source: Path, destination: Path) -> dict:
    """Copy a consistent SQLite snapshot without changing the source or overwriting a target."""
    source_summary = _snapshot(source)
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".materials-migration-", suffix=".db", dir=DATABASE_DIR
    )
    os.close(descriptor)
    temporary = Path(temporary_name)

    try:
        source_connection = _readonly_connection(source)
        try:
            target_connection = sqlite3.connect(temporary, timeout=10)
            try:
                source_connection.backup(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()

        copied_summary = _snapshot(temporary)
        if copied_summary != source_summary:
            raise sqlite3.DatabaseError(
                f"Database migration verification failed; source={source}, target={temporary}"
            )

        # A same-directory hard link is atomic and fails if another process created the target.
        try:
            os.link(temporary, destination)
        except FileExistsError:
            existing_summary = _snapshot(destination)
            logger.info("Portable database already exists; preserving it at %s", destination)
            return {"mode": "existing", "path": str(destination), **existing_summary}
        except OSError:
            if os.name != "nt":
                raise
            # Windows rename is atomic on the same volume and refuses to replace an existing target.
            try:
                os.rename(temporary, destination)
            except FileExistsError:
                existing_summary = _snapshot(destination)
                logger.info("Portable database already exists; preserving it at %s", destination)
                return {"mode": "existing", "path": str(destination), **existing_summary}

        final_summary = _snapshot(destination)
        if final_summary != source_summary:
            raise sqlite3.DatabaseError(
                f"Final database verification failed after migration to {destination}"
            )
        logger.info(
            "SQLite migration verified: source=%s destination=%s counts=%s",
            source,
            destination,
            final_summary["counts"],
        )
        return {"mode": "migrated", "source": str(source), "path": str(destination), **final_summary}
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            logger.exception("Could not remove temporary migration file %s", temporary)


def ensure_database(validate_existing: bool = True) -> dict:
    """Keep a valid portable database, or safely migrate the legacy/seed database once."""
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    if DATABASE_PATH.exists():
        summary = _snapshot(DATABASE_PATH) if validate_existing else None
        return {"mode": "existing", "path": str(DATABASE_PATH), **(summary or {})}

    for candidate in (LEGACY_DATABASE_PATH, SEED_DATABASE_PATH):
        if candidate.resolve() == DATABASE_PATH.resolve() or not candidate.is_file():
            continue
        return _backup_database(candidate, DATABASE_PATH)

    raise FileNotFoundError(
        "No existing portable database, legacy user database, or packaged seed was found; "
        f"refusing to start with an empty database. Expected destination: {DATABASE_PATH}"
    )


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    ensure_database(validate_existing=False)
    connection = sqlite3.connect(DATABASE_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 15000")
    try:
        yield connection
        connection.commit()
    except Exception:
        try:
            connection.rollback()
        except sqlite3.Error:
            logger.exception("SQLite rollback failed; database=%s", DATABASE_PATH)
        raise
    finally:
        connection.close()
