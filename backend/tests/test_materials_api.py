"""مواد استاندارد، سفارشی و محاسبه‌شده؛ ذخیره و بازیابی."""

import pytest
from fastapi.testclient import TestClient

from golddesign.api.app import app
from golddesign.materials.density import DENSITY_G_CM3
from helpers import make_dxf, plate_with_hole


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_standard_materials_listing_unchanged_shape(client):
    data = client.get("/api/materials").json()
    assert data["count"] == len(DENSITY_G_CM3) == len(data["materials"])
    first = data["materials"][0]
    for key in ("id", "label", "name_fa", "name_en", "category", "density_g_cm3", "is_custom"):
        assert key in first
    assert all(m["kind"] == "standard" for m in data["materials"])


def test_custom_material_save_restore_and_use_in_calculation(client, tmp_path):
    body = {"material_id": "my_alloy_1", "name_fa": "آلیاژ من", "name_en": "My alloy", "density_g_cm3": 12.5}
    assert client.post("/api/materials", json=body).status_code == 201
    listed = {m["id"]: m for m in client.get("/api/materials").json()["materials"]}
    assert listed["my_alloy_1"]["is_custom"] and listed["my_alloy_1"]["kind"] == "custom"
    assert listed["my_alloy_1"]["density_g_cm3"] == 12.5

    # «بازیابی»: با کلاینت تازه هم ماده در دیتابیس باقی است و در محاسبه به کار می‌رود.
    path = make_dxf(tmp_path / "p.dxf", plate_with_hole)
    with TestClient(app) as fresh, path.open("rb") as f:
        r = fresh.post("/api/calculate", files={"file": ("p.dxf", f, "application/dxf")},
                       data={"thickness_mm": "1", "material_id": "my_alloy_1"})
    assert r.status_code == 200 and r.json()["density_g_cm3"] == 12.5

    # در بانک: چگالی ثبت‌شده، ترکیب «ثبت نشده» و بدون حدس.
    catalog = {m["id"]: m for m in client.get("/api/alloys").json()["materials"]}
    assert catalog["my_alloy_1"]["composition"] is None
    assert catalog["my_alloy_1"]["kind_label"] == "سفارشی"


def test_custom_material_validation(client):
    ok = {"material_id": "x1", "name_fa": "الف", "name_en": "A", "density_g_cm3": 5}
    assert client.post("/api/materials", json={**ok, "density_g_cm3": 0}).status_code == 422
    assert client.post("/api/materials", json={**ok, "density_g_cm3": -2}).status_code == 422
    assert client.post("/api/materials", json={**ok, "material_id": "Bad ID"}).status_code == 422
    assert client.post("/api/materials", json=ok).status_code == 201
    assert client.post("/api/materials", json=ok).status_code == 409                       # تکراری
    assert client.post("/api/materials", json={**ok, "material_id": "gold_24k"}).status_code == 409  # رزرو


def test_custom_material_cannot_shadow_or_delete_reference_material(client):
    assert client.delete("/api/materials/gold_24k").status_code == 403
    assert client.delete("/api/materials/does_not_exist").status_code == 404


def test_delete_custom_material(client):
    client.post("/api/materials", json={"material_id": "tmp1", "name_fa": "م", "name_en": "T", "density_g_cm3": 3})
    assert client.delete("/api/materials/tmp1").status_code == 200
    assert "tmp1" not in {m["id"] for m in client.get("/api/materials").json()["materials"]}


def test_calculated_alloy_flow_history_to_material(client):
    r = client.post("/api/alloys/analyze", json={"name": "نمونه ۱", "components": [
        {"element": "gold", "percent": 75}, {"element": "nickel", "percent": 25}]})
    assert r.status_code == 200
    hid = r.json()["id"]
    history = client.get("/api/alloys/history").json()["items"]
    assert history[0]["material_id"] is None

    saved = client.post(f"/api/alloys/history/{hid}/material")
    assert saved.status_code == 201
    mid = saved.json()["material_id"]
    assert client.post(f"/api/alloys/history/{hid}/material").status_code == 409
    assert client.post("/api/alloys/history/999/material").status_code == 404

    catalog = {m["id"]: m for m in client.get("/api/alloys").json()["materials"]}
    item = catalog[mid]
    assert item["kind"] == "calculated"
    assert item["composition"] == {"gold": 75.0, "nickel": 25.0}      # فقط ترکیب واقعیِ ثبت‌شده
    assert any("نیکل" in w for w in item["warnings"])                  # هشدار واقعی قاعدهٔ نیکل
    assert client.get("/api/alloys/history").json()["items"][0]["material_id"] == mid
    # در فهرست انتخاب ماده هم هست و چگالی نظری دارد.
    mats = {m["id"]: m for m in client.get("/api/materials").json()["materials"]}
    assert mats[mid]["kind"] == "calculated"
    assert mats[mid]["density_g_cm3"] == pytest.approx(round(1 / (0.75 / 19.32 + 0.25 / 8.90), 4), abs=1e-4)


def test_standard_materials_never_get_guessed_composition(client):
    catalog = client.get("/api/alloys").json()["materials"]
    standard = [m for m in catalog if m["kind"] == "standard"]
    assert standard and all(m["composition"] is None for m in standard)
    assert all("ثبت نشده" in m["composition_status"] for m in standard)
    counts = client.get("/api/alloys").json()["counts_by_kind"]
    assert counts["standard"] == len(standard)


def test_server_serves_frontend_files(client):
    for url in ("/", "/assets/js/app.js", "/assets/css/main.css", "/api/health"):
        assert client.get(url).status_code == 200, url
