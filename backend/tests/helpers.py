"""ساخت فایل‌های DXF آزمایشی."""

from pathlib import Path

import ezdxf


def make_dxf(path: Path, build, unit=ezdxf.units.MM, version="R2013") -> Path:
    doc = ezdxf.new(version)
    doc.header["$INSUNITS"] = unit
    build(doc.modelspace())
    doc.saveas(path)
    return path


def plate_with_hole(msp):
    """ورق 20×20 با یک سوراخ دایره‌ای به شعاع 2."""
    msp.add_lwpolyline([(0, 0), (20, 0), (20, 20), (0, 20)], close=True)
    msp.add_circle((10, 10), 2)
