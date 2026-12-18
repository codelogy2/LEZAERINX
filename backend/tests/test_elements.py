"""لیست عناصر، وضعیت انتخاب و اعتبارسنجی ترکیب چندعنصری."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from golddesign.api.app import app
from golddesign.materials import alloys, density, elements


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_density_module_has_no_import_side_effects():
    """کد آزمایشی ته density.py نباید هنگام import چیزی چاپ یا اجرا کند."""
    # در یک پردازش تمیز import می‌کنیم؛ reload کردن dict چگالی را برای بقیهٔ تست‌ها عوض می‌کرد.
    src = Path(__file__).resolve().parents[1] / "src"
    for module in ("golddesign.materials.density", "golddesign.materials.alloys"):
        run = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=src,
                             capture_output=True, text=True, env={"PYTHONPATH": str(src)})
        assert run.returncode == 0, run.stderr
        assert run.stdout == ""


def test_every_defined_element_is_listed(client):
    data = client.get("/api/elements").json()
    listed = {e["id"] for e in data["elements"]}
    assert listed == set(elements.ELEMENTS_DATABASE)
    assert data["count"] == len(elements.ELEMENTS_DATABASE)
    for e in data["elements"]:
        assert e["name_fa"] and e["name_en"] and e["symbol"]


def test_all_default_elements_are_selectable_with_real_density(client):
    for e in client.get("/api/elements").json()["elements"]:
        assert e["selectable"], (e["id"], e["unavailable_reason"])
        assert e["density_g_cm3"] and e["density_g_cm3"] > 0


def test_new_element_appears_automatically_without_ui_changes(client, monkeypatch):
    """عنصر جدید فقط در elements.py + density.py تعریف می‌شود و در API ظاهر و قابل‌استفاده است."""
    monkeypatch.setitem(elements.ELEMENTS_DATABASE, "titanium", {
        "name_fa": "تیتانیوم", "name_en": "Titanium", "symbol": "Ti",
        "category": "base_metal", "alloy_enabled": True,
    })
    # چگالی تیتانیوم از قبل با همین شناسه در density.py ثبت است (بدون نگاشت دستی).
    data = {e["id"]: e for e in client.get("/api/elements").json()["elements"]}
    assert data["titanium"]["selectable"] is True
    assert data["titanium"]["density_g_cm3"] == density.DENSITY_G_CM3["titanium"]
    result = alloys.analyze_alloy({"gold": 90, "titanium": 10})
    assert result["composition_valid"], result["errors"]


def test_element_without_density_is_visible_but_not_selectable_and_never_invented(client, monkeypatch):
    monkeypatch.setitem(elements.ELEMENTS_DATABASE, "unobtainium", {
        "name_fa": "آنابتینیوم", "name_en": "Unobtainium", "symbol": "Uo",
        "category": "base_metal", "alloy_enabled": True,
    })
    item = {e["id"]: e for e in client.get("/api/elements").json()["elements"]}["unobtainium"]
    assert item["selectable"] is False
    assert item["density_g_cm3"] is None
    assert "چگالی" in item["unavailable_reason"]

    response = client.post("/api/alloys/analyze", json={"components": [
        {"element": "gold", "percent": 90}, {"element": "unobtainium", "percent": 10}]})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any("چگالی معتبر" in m for m in detail["errors"])
    assert any(i["element"] == "unobtainium" and i["code"] == "no_density" for i in detail["error_items"])


def test_explicit_density_key_is_supported(monkeypatch):
    monkeypatch.setitem(density.DENSITY_G_CM3, "special_ref", 5.5)
    monkeypatch.setitem(elements.ELEMENTS_DATABASE, "special", {
        "name_fa": "ویژه", "name_en": "Special", "symbol": "Sp",
        "category": "base_metal", "alloy_enabled": True, "density_key": "special_ref",
    })
    assert alloys.get_element_density("special") == 5.5


def test_disabled_element_is_listed_but_rejected(client, monkeypatch):
    monkeypatch.setitem(elements.ELEMENTS_DATABASE, "silver", {**elements.ELEMENTS_DATABASE["silver"], "alloy_enabled": False})
    item = {e["id"]: e for e in client.get("/api/elements").json()["elements"]}["silver"]
    assert item["selectable"] is False and "فعال" in item["unavailable_reason"]
    result = alloys.analyze_alloy({"gold": 75, "silver": 25})
    assert not result["composition_valid"]


def test_multi_element_composition_density_matches_formula(client):
    response = client.post("/api/alloys/analyze", json={"name": "۷۵٪", "components": [
        {"element": "gold", "percent": 75}, {"element": "silver", "percent": 15}, {"element": "copper", "percent": 10}]})
    assert response.status_code == 200
    expected = 1 / (0.75 / 19.32 + 0.15 / 10.49 + 0.10 / 8.96)
    assert response.json()["analysis"]["density"] == pytest.approx(expected, abs=1e-4)


@pytest.mark.parametrize("components, code", [
    ([{"element": "gold", "percent": 60}, {"element": "silver", "percent": 20}], "total"),
    ([{"element": "gold", "percent": 110}], "percentage_range"),
    ([{"element": "gold", "percent": -5}, {"element": "silver", "percent": 105}], "percentage_range"),
    ([{"element": "gold", "percent": 50}, {"element": "nope", "percent": 50}], "unknown_element"),
    ([{"element": "gold", "percent": 50}, {"element": "gold", "percent": 50}], "duplicate"),
])
def test_invalid_compositions_are_rejected_with_clear_errors(client, components, code):
    response = client.post("/api/alloys/analyze", json={"components": components})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["errors"], detail
    assert code in {item["code"] for item in detail["error_items"]}


def test_total_tolerance_accepts_rounding(client):
    ok = client.post("/api/alloys/analyze", json={"components": [
        {"element": "gold", "percent": 33.333}, {"element": "silver", "percent": 33.333}, {"element": "copper", "percent": 33.334}]})
    assert ok.status_code == 200
