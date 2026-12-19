"""ساخت برنامه FastAPI و ارائه رابط وب محلی."""

from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import os
from golddesign.api.routes.calculations import router as calculations_router
from golddesign.api.routes.system import router as system_router
from golddesign.api.routes.materials import router as materials_router, alloys_router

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


@app.get("/api/health", tags=["system"])
def health():
    return {
        "status": "ok",
        "application": "GoldDesign",
        "instance_id": os.getenv("GOLDDESIGN_INSTANCE_ID", "")
    }



@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


# فایل‌های CSS و JavaScript رابط کاربری
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")
