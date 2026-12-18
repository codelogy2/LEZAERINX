from fastapi.testclient import TestClient
import ezdxf

from golddesign.api.app import app
from golddesign.materials import material_store


def test_preview_endpoint_returns_svg(tmp_path):
    path = tmp_path / "sample.dxf"
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = ezdxf.units.MM
    doc.modelspace().add_lwpolyline(
        [(0, 0), (20, 0), (20, 10), (0, 10)], close=True
    )
    doc.saveas(path)

    with TestClient(app) as client, path.open("rb") as source:
        response = client.post(
            "/api/preview",
            files={"file": ("sample.dxf", source, "application/dxf")},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in response.text


def test_alloy_analysis_is_saved_in_history(tmp_path, monkeypatch):
    monkeypatch.setattr(material_store, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(material_store, "DATABASE_PATH", tmp_path / "materials.db")

    with TestClient(app) as client:
        response = client.post(
            "/api/alloys/analyze",
            json={
                "name": "آزمون آلیاژ",
                "composition": {"gold": 75, "silver": 15, "copper": 10},
            },
        )
        assert response.status_code == 200
        assert response.json()["density_g_cm3"] > 0

        history = client.get("/api/alloys/history")

    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["items"][0]["name"] == "آزمون آلیاژ"


def test_invalid_alloy_composition_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(material_store, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(material_store, "DATABASE_PATH", tmp_path / "materials.db")

    with TestClient(app) as client:
        response = client.post(
            "/api/alloys/analyze",
            json={"composition": {"gold": 60, "silver": 20}},
        )
        history = client.get("/api/alloys/history")

    assert response.status_code == 422
    assert history.json()["count"] == 0
