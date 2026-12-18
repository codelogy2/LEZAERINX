"""پیش‌نمایش هندسی واقعی، محاسبه و خطاها از طریق API."""

import math

import ezdxf
import pytest
from fastapi.testclient import TestClient

from golddesign.api.app import app
from helpers import make_dxf, plate_with_hole


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _post(client, url, path, **data):
    with open(path, "rb") as source:
        return client.post(url, files={"file": (path.name, source, "application/dxf")}, data=data)


def test_geometry_returns_real_contours_roles_and_bbox(client, tmp_path):
    path = make_dxf(tmp_path / "plate.dxf", plate_with_hole)
    response = _post(client, "/api/geometry", path)
    assert response.status_code == 200
    g = response.json()
    assert g["geometry_status"] == "ok"
    assert g["width"] == pytest.approx(20) and g["height"] == pytest.approx(20)
    assert g["counts"]["outer"] == 1 and g["counts"]["hole"] == 1 and g["counts"]["island"] == 0
    roles = {c["role"]: c for c in g["contours"]}
    assert roles["outer"]["depth"] == 0 and roles["hole"]["depth"] == 1
    # مختصات واقعی‌اند: رأس‌های مربع بیرونی دقیقاً 0 و 20 هستند.
    xs = [p[0] for p in roles["outer"]["points"]]
    assert min(xs) == 0 and max(xs) == 20
    # دایره با نقاط کافی نمایش داده می‌شود و در شعاع 2 حول (10,10) می‌ماند.
    for x, y in roles["hole"]["points"]:
        assert math.hypot(x - 10, y - 10) == pytest.approx(2, abs=0.01)


def test_geometry_island_depth(client, tmp_path):
    def build(msp):
        msp.add_lwpolyline([(0, 0), (20, 0), (20, 20), (0, 20)], close=True)
        msp.add_lwpolyline([(5, 5), (15, 5), (15, 15), (5, 15)], close=True)
        msp.add_lwpolyline([(8, 8), (12, 8), (12, 12), (8, 12)], close=True)
    g = _post(client, "/api/geometry", make_dxf(tmp_path / "i.dxf", build)).json()
    assert [g["counts"][k] for k in ("outer", "hole", "island")] == [1, 1, 1]


def test_geometry_works_without_unit_but_calculate_requires_it(client, tmp_path):
    path = make_dxf(tmp_path / "nounit.dxf", plate_with_hole, unit=0)
    g = _post(client, "/api/geometry", path).json()
    assert g["unit_known"] is False and g["coordinate_unit"] == "drawing_units"
    assert any("واحد" in w for w in g["warnings"])
    assert _post(client, "/api/calculate", path, thickness_mm="1", material_id="gold_24k").status_code == 400
    ok = _post(client, "/api/calculate", path, thickness_mm="1", material_id="gold_24k", unit_override="mm")
    assert ok.status_code == 200


def test_geometry_shows_rejected_open_paths(client, tmp_path):
    def build(msp):
        msp.add_lwpolyline([(0, 0), (20, 0), (20, 20), (0, 20)], close=True)
        msp.add_line((30, 0), (40, 0))
        msp.add_line((40, 0), (40, 10))   # مسیر باز بدون حلقه
    g = _post(client, "/api/geometry", make_dxf(tmp_path / "open.dxf", build)).json()
    assert g["geometry_status"] == "warning"
    assert len(g["rejected_paths"]) == 2
    assert any("حلقه" in w for w in g["warnings"])


def test_geometry_only_open_paths_is_not_a_crash(client, tmp_path):
    def build(msp):
        msp.add_line((0, 0), (10, 0)); msp.add_line((10, 0), (10, 10))
    g = _post(client, "/api/geometry", make_dxf(tmp_path / "o.dxf", build)).json()
    assert g["geometry_status"] == "no_closed_contour"
    assert _post(client, "/api/calculate", tmp_path / "o.dxf", thickness_mm="1", material_id="gold_24k").status_code == 400


def test_unsupported_entities_are_reported_not_silently_ignored(client, tmp_path):
    def build(msp):
        msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
        msp.add_text("hello")
    doc = ezdxf.new("R2013"); doc.header["$INSUNITS"] = 4
    blk = doc.blocks.new("B"); blk.add_line((0, 0), (5, 5))
    msp = doc.modelspace(); build(msp); msp.add_blockref("B", (50, 50))
    p = tmp_path / "ins.dxf"; doc.saveas(p)
    g = _post(client, "/api/geometry", p).json()
    assert g["ignored_by_type"] == {"INSERT": 1, "TEXT": 1}
    assert any("INSERT" in w for w in g["warnings"])          # هندسهٔ ممکن: هشدار
    assert any("TEXT" in n for n in g["notes"])                # حاشیه‌نویسی: فقط یادداشت


@pytest.mark.parametrize("payload, status", [
    (b"", 400),
    (b"this is not a dxf file", 400),
])
def test_empty_and_corrupt_files_give_clear_errors(client, tmp_path, payload, status):
    p = tmp_path / "bad.dxf"; p.write_bytes(payload)
    for url in ("/api/geometry", "/api/calculate"):
        extra = {"thickness_mm": "1", "material_id": "gold_24k"} if url.endswith("calculate") else {}
        r = _post(client, url, p, **extra)
        assert r.status_code == status and isinstance(r.json()["detail"], str) and r.json()["detail"]


def test_non_dxf_extension_rejected(client, tmp_path):
    p = tmp_path / "x.txt"; p.write_text("hi")
    assert _post(client, "/api/geometry", p).status_code == 400


def test_empty_modelspace_reports_empty_status(client, tmp_path):
    g = _post(client, "/api/geometry", make_dxf(tmp_path / "e.dxf", lambda msp: None)).json()
    assert g["geometry_status"] == "empty"


def test_calculate_values_and_report_fields(client, tmp_path):
    path = make_dxf(tmp_path / "plate.dxf", plate_with_hole)
    r = _post(client, "/api/calculate", path, thickness_mm="2", material_id="gold_24k")
    assert r.status_code == 200
    d = r.json()
    net = 400 - math.pi * 4
    assert d["area_mm2"] == pytest.approx(net, abs=0.01)
    assert d["gross_area_mm2"] == pytest.approx(400)
    assert d["void_area_mm2"] == pytest.approx(math.pi * 4, abs=0.01)
    assert d["volume_cm3"] == pytest.approx(d["area_mm2"] * 2 / 1000)
    assert d["weight_g"] == pytest.approx(d["volume_cm3"] * 19.32)
    assert (d["outer_count"], d["hole_count"], d["island_count"]) == (1, 1, 0)
    assert d["entity_counts"] == {"LWPOLYLINE": 1, "CIRCLE": 1}
    assert d["unit_source"] == "header"
    for key in ("read_ms", "entities_ms", "assemble_ms", "nesting_ms", "density_ms", "weight_ms", "validation_ms"):
        assert d["timings_ms"][key] >= 0
    assert all(c["ok"] for c in d["checks"])


def test_calculate_rejects_bad_inputs(client, tmp_path):
    path = make_dxf(tmp_path / "plate.dxf", plate_with_hole)
    assert _post(client, "/api/calculate", path, thickness_mm="0", material_id="gold_24k").status_code == 400
    assert _post(client, "/api/calculate", path, thickness_mm="-1", material_id="gold_24k").status_code == 400
    assert _post(client, "/api/calculate", path, thickness_mm="1", material_id="nope").status_code == 400


def test_overlapping_contours_raise_warning(client, tmp_path):
    def build(msp):
        msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
        msp.add_lwpolyline([(5, 5), (15, 5), (15, 15), (5, 15)], close=True)
    d = _post(client, "/api/calculate", make_dxf(tmp_path / "ov.dxf", build), thickness_mm="1", material_id="gold_24k").json()
    assert any("هم‌پوشانی" in w for w in d["warnings"])
    assert d["area_mm2"] == pytest.approx(175)   # اجتماع دو مربع


def test_duplicate_contours_counted_once(client, tmp_path):
    def build(msp):
        for _ in range(2):
            msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
    d = _post(client, "/api/calculate", make_dxf(tmp_path / "dup.dxf", build), thickness_mm="1", material_id="gold_24k").json()
    assert d["area_mm2"] == pytest.approx(100)
    assert d["outer_count"] == 1
    assert any("تکراری" in n for n in d["notes"])


def test_sample_file_area_unchanged_from_previous_version(client):
    from pathlib import Path
    sample = Path(__file__).resolve().parents[2] / "samples" / "mahdi2.dxf"
    if not sample.exists():
        pytest.skip("sample missing")
    d = _post(client, "/api/calculate", sample, thickness_mm="1", material_id="gold_18k_yellow").json()
    assert d["area_mm2"] == pytest.approx(496.4091862448792, rel=1e-12)   # مقدار نسخهٔ 2.2


def test_legacy_svg_preview_endpoint_still_works(client, tmp_path):
    r = _post(client, "/api/preview", make_dxf(tmp_path / "plate.dxf", plate_with_hole))
    assert r.status_code == 200 and "<svg" in r.text


def test_calculate_target_weight_returns_required_thickness_and_single_weight_value(client, tmp_path):
    """مسیر وزن هدف باید ضخامت را بر اساس مساحت خالص و چگالی برگرداند."""
    path = make_dxf(tmp_path / "target-plate.dxf", plate_with_hole)
    target = 2.5
    response = _post(
        client,
        "/api/calculate-target",
        path,
        target_weight_g=str(target),
        material_id="gold_24k",
    )

    assert response.status_code == 200
    data = response.json()
    expected_area = 400 - math.pi * 4
    expected_thickness = (target * 1000) / (expected_area * 19.32)

    assert data["success"] is True
    assert data["mode"] == "target_weight"
    assert data["area_mm2"] == pytest.approx(expected_area, abs=0.01)
    assert data["target_weight_g"] == pytest.approx(target)
    assert data["required_thickness_mm"] == pytest.approx(expected_thickness, rel=1e-9)
    assert data["calculated_weight_g"] == pytest.approx(target, rel=1e-9)
    assert all(check["ok"] for check in data["checks"])


def test_calculate_target_weight_rejects_non_positive_target(client, tmp_path):
    path = make_dxf(tmp_path / "target-invalid.dxf", plate_with_hole)
    response = _post(
        client,
        "/api/calculate-target",
        path,
        target_weight_g="0",
        material_id="gold_24k",
    )
    assert response.status_code == 400
    assert "وزن هدف" in response.json()["detail"]
