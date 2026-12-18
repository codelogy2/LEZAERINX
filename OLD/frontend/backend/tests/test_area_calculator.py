from pathlib import Path

import ezdxf
import pytest

from golddesign.core.area_calculator import DXFAreaError, calculate_dxf_area


def _new_doc(path: Path):
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = ezdxf.units.MM
    return doc, doc.modelspace()


def test_rectangle_area(tmp_path):
    file = tmp_path / "rectangle.dxf"
    doc, msp = _new_doc(file)
    msp.add_lwpolyline([(0, 0), (20, 0), (20, 10), (0, 10)], close=True)
    doc.saveas(file)
    result = calculate_dxf_area(file)
    assert result.area_mm2 == pytest.approx(200.0, abs=1e-6)


def test_circle_hole_is_subtracted(tmp_path):
    file = tmp_path / "hole.dxf"
    doc, msp = _new_doc(file)
    msp.add_lwpolyline([(0, 0), (20, 0), (20, 20), (0, 20)], close=True)
    msp.add_circle((10, 10), 2)
    doc.saveas(file)
    result = calculate_dxf_area(file, curve_tolerance_mm=0.001)
    assert result.area_mm2 == pytest.approx(400 - 3.141592653589793 * 4, abs=0.02)


def test_island_inside_hole_is_added_back(tmp_path):
    file = tmp_path / "island.dxf"
    doc, msp = _new_doc(file)
    msp.add_lwpolyline([(0, 0), (20, 0), (20, 20), (0, 20)], close=True)
    msp.add_lwpolyline([(5, 5), (15, 5), (15, 15), (5, 15)], close=True)
    msp.add_lwpolyline([(8, 8), (12, 8), (12, 12), (8, 12)], close=True)
    doc.saveas(file)
    result = calculate_dxf_area(file)
    assert result.area_mm2 == pytest.approx(400 - 100 + 16, abs=1e-6)


def test_unitless_requires_override(tmp_path):
    file = tmp_path / "unitless.dxf"
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
    doc.saveas(file)
    with pytest.raises(DXFAreaError, match="واحد فایل DXF مشخص نیست"):
        calculate_dxf_area(file)
    assert calculate_dxf_area(file, unit_override="mm").area_mm2 == pytest.approx(100)


def test_connected_open_lines_are_assembled_into_closed_contour(tmp_path):
    file = tmp_path / "assembled.dxf"
    doc, msp = _new_doc(file)
    # سه ضلع باز که با هم یک مثلث 3-4-5 با مساحت 6 می‌سازند.
    msp.add_line((0, 0), (4, 0))
    msp.add_line((4, 0), (4, 3))
    msp.add_line((4, 3), (0, 0))
    doc.saveas(file)
    result = calculate_dxf_area(file)
    assert result.area_mm2 == pytest.approx(6.0, abs=1e-8)
    assert result.assembled_contours == 1
    assert result.open_entities == 3
    assert result.invalid_entities == 0


def test_open_paths_with_gap_inside_join_tolerance_are_assembled(tmp_path):
    file = tmp_path / "tiny-gap.dxf"
    doc, msp = _new_doc(file)
    msp.add_line((0, 0), (10, 0))
    msp.add_line((10.005, 0), (10, 10))
    msp.add_line((10, 10), (0, 0))
    doc.saveas(file)
    result = calculate_dxf_area(file, join_tolerance_mm=0.01)
    assert result.assembled_contours == 1
    assert result.area_mm2 == pytest.approx(50.0, abs=0.1)


def test_open_branch_is_not_falsely_closed(tmp_path):
    file = tmp_path / "branch.dxf"
    doc, msp = _new_doc(file)
    msp.add_line((0, 0), (10, 0))
    msp.add_line((10, 0), (10, 10))
    msp.add_line((10, 10), (0, 0))
    msp.add_line((10, 0), (15, 0))  # انشعاب؛ نباید به‌زور سطح ساخته شود.
    doc.saveas(file)
    with pytest.raises(DXFAreaError, match="هیچ کانتور بسته"):
        calculate_dxf_area(file)
