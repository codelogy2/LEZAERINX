"""ساخت برنامه FastAPI و ارائه رابط وب محلی."""

from pathlib import Path
import getpass
import logging
import os
import sqlite3
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from golddesign.api.routes.calculations import router as calculations_router
from golddesign.api.routes.system import router as system_router
from golddesign.api.routes.materials import router as materials_router, alloys_router
from golddesign.materials import database

logger = logging.getLogger("uvicorn.error")

PROJECT_ROOT = Path(__file__).resolve().parents[4]
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="GoldDesign Local API",
    description="API محلی تحلیل DXF و برآورد وزن فلزات",
    version="2.3.0",
)

app.include_router(materials_router)
app.include_router(alloys_router)
app.include_router(calculations_router)
app.include_router(system_router)


@app.exception_handler(sqlite3.Error)
async def sqlite_error_response(request: Request, exc: sqlite3.Error):
    logger.exception(
        "SQLite request failure: method=%s path=%s database=%s",
        request.method,
        request.url.path,
        database.DATABASE_PATH.resolve(),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": f"خطای SQLite ({type(exc).__name__}): {exc}"},
    )


@app.on_event("startup")
def log_runtime_diagnostics():
    """Prepare the persistent store and record the actual process/database paths."""
    username = os.environ.get("USERNAME") or getpass.getuser()
    domain = os.environ.get("USERDOMAIN")
    identity = f"{domain}\\{username}" if domain else username
    try:
        migration = database.ensure_database(validate_existing=True)
    except Exception:
        logger.exception("Database initialization/migration failed; database=%s", database.DATABASE_PATH)
        raise
    database_dir = database.DATABASE_DIR.expanduser().resolve()
    database_path = database.DATABASE_PATH.expanduser().resolve()
    try:
        writable = os.access(database_dir, os.W_OK)
    except OSError:
        logger.exception("Could not inspect database directory access")
        writable = False
    logger.info(
        "Runtime diagnostics: identity=%s pid=%s database_dir=%s database_path=%s "
        "directory_exists=%s directory_write_access_os_access=%s migration_mode=%s migration_counts=%s",
        identity,
        os.getpid(),
        database_dir,
        database_path,
        database_dir.is_dir(),
        writable,
        migration.get("mode"),
        migration.get("counts"),
    )


@app.get("/api/health", tags=["system"])
def health():
    return {
        "status": "ok",
        "application": "GoldDesign",
        "instance_id": os.environ.get("GOLDDESIGN_INSTANCE_ID", ""),
        "pid": os.getpid(),
        "database_path": str(database.DATABASE_PATH.resolve()),
    }




@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


# فایل‌های CSS و JavaScript رابط کاربری
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")
