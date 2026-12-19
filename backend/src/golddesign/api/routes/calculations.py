"""مسیرهای پیش‌نمایش DXF و محاسبه وزن."""

from pathlib import Path
from tempfile import NamedTemporaryFile

import ezdxf
from shapely.geometry import LineString
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from golddesign.core.area_calculator import DXFAreaError, analyze_dxf_geometry
from golddesign.services.calculation import (
    calculate_dxf_weight,
    calculate_dxf_target_weight,
    calculate_dxf_plate_target_dimensions,
)
router = APIRouter(prefix="/api", tags=["calculations"])
MAX_DXF_SIZE = 20 * 1024 * 1024  # سقف فایل در نسخه محلی: ۲۰ مگابایت


def _read_upload(content: bytes, filename: str):
    """فایل موقت DXF را می‌سازد و مسیر آن را برمی‌گرداند."""
    temp = NamedTemporaryFile(suffix=".dxf", delete=False)
    try:
        temp.write(content)
        temp.close()
        return Path(temp.name)
    except Exception:
        temp.close()
        Path(temp.name).unlink(missing_ok=True)
        raise


def _validate_upload(file: UploadFile, content: bytes) -> str:
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".dxf"):
        raise HTTPException(status_code=400, detail="فقط فایل با پسوند DXF پذیرفته می‌شود.")
    if not content:
        raise HTTPException(status_code=400, detail="فایل انتخاب‌شده خالی است.")
    if len(content) > MAX_DXF_SIZE:
        raise HTTPException(status_code=413, detail="حجم فایل از سقف ۲۰ مگابایت بیشتر است.")
    return filename


@router.post("/preview", response_class=Response)
async def preview_dxf(file: UploadFile = File(...)):
    """مسیر قدیمی: DXF را به SVG تبدیل می‌کند (رابط جدید از /api/geometry استفاده می‌کند)."""
    # کتابخانهٔ ترسیم ezdxf فقط برای همین مسیر لازم است و Pillow می‌خواهد؛
    # import تنبلانه می‌کنیم تا بالا آمدن سرور به آن وابسته نباشد.
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, svg

    content = await file.read(MAX_DXF_SIZE + 1)
    temp_path = None
    try:
        filename = _validate_upload(file, content)
        temp_path = _read_upload(content, filename)
        try:
            document = ezdxf.readfile(temp_path)
            drawing_backend = svg.SVGBackend()
            render_config = config.Configuration(
                color_policy=config.ColorPolicy.CUSTOM,
                custom_fg_color="#c8d9e5",
                background_policy=config.BackgroundPolicy.CUSTOM,
                custom_bg_color="#101820",
            )
            Frontend(RenderContext(document), drawing_backend, config=render_config).draw_layout(
                document.modelspace(), finalize=True
            )
            page = layout.Page(297, 210, units=layout.Units.mm)
            svg_text = drawing_backend.get_string(
                page,
                settings=layout.Settings(fit_page=True, output_layers=True),
                xml_declaration=False,
            )
        except (OSError, ezdxf.DXFError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"ساخت پیش‌نمایش DXF ناموفق بود: {exc}") from exc

        return Response(
            content=svg_text,
            media_type="image/svg+xml",
            headers={
                "Content-Disposition": "inline; filename=preview.svg",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )
    finally:
        await file.close()
        if temp_path:
            temp_path.unlink(missing_ok=True)


@router.post("/calculate")
async def calculate(
    file: UploadFile = File(...),
    thickness_mm: float = Form(...),
    material_id: str = Form(...),
    unit_override: str = Form(""),
):
    """دریافت DXF و محاسبه مساحت، حجم و وزن برای ماده انتخاب‌شده."""
    content = await file.read(MAX_DXF_SIZE + 1)
    temp_path = None
    try:
        filename = _validate_upload(file, content)
        temp_path = _read_upload(content, filename)
        result = calculate_dxf_weight(
            file_path=str(temp_path),
            thickness_mm=thickness_mm,
            material_id=material_id,
            unit_override=unit_override.strip() or None,
        )
        result["file_name"] = filename
        result["success"] = True
        return result
    except (ValueError, DXFAreaError) as exc:
        # مرحلهٔ شکست در هدر برمی‌گردد تا گزارش عملیات خطا را در مرحلهٔ درست نشان دهد.
        stage = getattr(exc, "stage", "read")
        raise HTTPException(
            status_code=400, detail=str(exc), headers={"X-GD-Stage": stage}
        ) from exc
    finally:
        await file.close()
        if temp_path:
            temp_path.unlink(missing_ok=True)


# ------------------------- پیش‌نمایش هندسی واقعی -------------------------

# سقف تعداد نقاط ارسالی برای رسم؛ دقت محاسبه به این سقف وابسته نیست.
MAX_PREVIEW_POINTS = 150_000


def _simplify_for_display(points: list[tuple[float, float]], tolerance: float) -> list[list[float]]:
    """فقط برای رسم: نقاط اضافی را با تلورانس کوچک حذف می‌کند و گرد می‌کند."""
    if tolerance > 0 and len(points) > 8:
        line = LineString(points).simplify(tolerance, preserve_topology=False)
        coords = list(line.coords)
        if len(coords) >= 4:
            points = coords
    return [[round(x, 4), round(y, 4)] for x, y in points]


@router.post("/geometry")
async def geometry_dxf(file: UploadFile = File(...), unit_override: str = Form("")):
    """
    هندسهٔ واقعی DXF را برای پیش‌نمایش برمی‌گرداند: کانتورهای بسته با نقش
    (خارجی/حفره/جزیره)، مسیرهای بازِ مونتاژنشده، کادر محیطی و آمار.

    همان موتوری که مساحت را حساب می‌کند، این هندسه را هم تولید می‌کند؛
    بنابراین آنچه رسم می‌شود همان چیزی است که در محاسبه لحاظ می‌شود.
    """
    content = await file.read(MAX_DXF_SIZE + 1)
    temp_path = None
    try:
        filename = _validate_upload(file, content)
        temp_path = _read_upload(content, filename)
        try:
            analysis = analyze_dxf_geometry(
                temp_path, unit_override=unit_override.strip() or None, require_unit=False)
        except DXFAreaError as exc:
            raise HTTPException(
                status_code=400, detail=str(exc),
                headers={"X-GD-Stage": getattr(exc, "stage", "read")}) from exc

        # کادر نمایش شامل مسیرهای ردشده هم هست تا کاربر آن‌ها را از دست ندهد.
        xs, ys = [], []
        for c in analysis.contours:
            xs += [p[0] for p in c.points]; ys += [p[1] for p in c.points]
        for r in analysis.rejected_paths:
            xs += [p[0] for p in r["points"]]; ys += [p[1] for p in r["points"]]
        view_bbox = [min(xs), min(ys), max(xs), max(ys)] if xs else None

        tolerance = 0.0
        if view_bbox:
            diagonal = ((view_bbox[2] - view_bbox[0]) ** 2 + (view_bbox[3] - view_bbox[1]) ** 2) ** 0.5
            tolerance = diagonal * 1e-4
        total_points = sum(len(c.points) for c in analysis.contours) + \
            sum(len(r["points"]) for r in analysis.rejected_paths)
        while total_points > MAX_PREVIEW_POINTS and tolerance < (diagonal if view_bbox else 1) / 10:
            tolerance = max(tolerance * 2, 1e-6)
            total_points = sum(
                len(_simplify_for_display(c.points, tolerance)) for c in analysis.contours)

        contours = [{
            "role": c.role, "depth": c.depth, "source": c.source,
            "area": round(c.area, 6), "handles": c.handles,
            "points": _simplify_for_display(c.points, tolerance),
        } for c in analysis.contours]
        rejected = [{
            "kind": r["kind"], "handle": r["handle"],
            "points": _simplify_for_display(r["points"], tolerance),
        } for r in analysis.rejected_paths]

        width = height = None
        if analysis.bbox:
            width = analysis.bbox[2] - analysis.bbox[0]
            height = analysis.bbox[3] - analysis.bbox[1]

        if not contours and not rejected:
            geometry_status = "empty"
            status_text = "هیچ کانتور قابل‌نمایشی در Model Space پیدا نشد."
        elif not contours:
            geometry_status = "no_closed_contour"
            status_text = "کانتور بسته‌ای پیدا نشد؛ فقط مسیرهای باز نمایش داده می‌شوند."
        elif rejected or analysis.invalid_entities or analysis.warnings:
            geometry_status = "warning"
            status_text = "هندسه خوانده شد؛ هشدار دارد."
        else:
            geometry_status = "ok"
            status_text = "هندسه سالم است."

        return {
            "file_name": filename,
            "geometry_status": geometry_status,
            "status_text": status_text,
            "drawing_unit": analysis.drawing_unit,
            "unit_known": analysis.unit_known,
            "unit_to_mm": analysis.unit_to_mm,
            "coordinate_unit": "mm" if analysis.unit_known else "drawing_units",
            "bbox": analysis.bbox,
            "view_bbox": view_bbox,
            "width": width,
            "height": height,
            "contours": contours,
            "rejected_paths": rejected,
            "counts": {
                "outer": sum(1 for c in analysis.contours if c.role == "outer"),
                "hole": sum(1 for c in analysis.contours if c.role == "hole"),
                "island": sum(1 for c in analysis.contours if c.role == "island"),
                "closed_entities": analysis.closed_entities,
                "assembled_contours": analysis.assembled_contours,
                "open_entities": analysis.open_entities,
                "ignored_entities": analysis.ignored_entities,
                "invalid_entities": analysis.invalid_entities,
                "entities": sum(analysis.entity_counts.values()) + analysis.ignored_entities,
            },
            "entity_counts": analysis.entity_counts,
            "ignored_by_type": analysis.ignored_by_type,
            "warnings": analysis.warnings,
            "notes": analysis.notes,
            "timings_ms": analysis.timings_ms,
            "display_tolerance": tolerance,
        }
    finally:
        await file.close()
        if temp_path:
            temp_path.unlink(missing_ok=True)

@router.post("/calculate-target")
async def calculate_target(
    file: UploadFile = File(...),
    target_weight_g: float = Form(...),
    material_id: str = Form(...),
    unit_override: str = Form(""),
):
    """تحلیل DXF و محاسبه ضخامت لازم برای رسیدن به وزن هدف."""

    content = await file.read(MAX_DXF_SIZE + 1)
    temp_path = None

    try:
        filename = _validate_upload(file, content)
        temp_path = _read_upload(content, filename)

        result = calculate_dxf_target_weight(
            file_path=str(temp_path),
            target_weight_g=target_weight_g,
            material_id=material_id,
            unit_override=unit_override.strip() or None,
        )

        result["file_name"] = filename
        result["success"] = True
        return result

    except (ValueError, DXFAreaError) as exc:
        stage = getattr(exc, "stage", "read")

        raise HTTPException(
            status_code=400,
            detail=str(exc),
            headers={"X-GD-Stage": stage},
        ) from exc

    finally:
        await file.close()

        if temp_path:
            temp_path.unlink(missing_ok=True)



@router.post("/calculate-plate-target")
async def calculate_plate_target(
    file: UploadFile = File(...),
    target_weight_g: float = Form(...),
    thickness_mm: float = Form(...),
    material_id: str = Form(...),
    unit_override: str = Form(""),
):
    """وزن و ضخامت هدف را می‌گیرد، ابعاد متناسب را محاسبه و DXF مقیاس‌شده را برمی‌گرداند."""
    content = await file.read(MAX_DXF_SIZE + 1)
    temp_path = None
    try:
        filename = _validate_upload(file, content)
        temp_path = _read_upload(content, filename)
        result = calculate_dxf_plate_target_dimensions(
            file_path=str(temp_path),
            target_weight_g=target_weight_g,
            thickness_mm=thickness_mm,
            material_id=material_id,
            unit_override=unit_override.strip() or None,
        )
        result["file_name"] = filename
        return result
    except (ValueError, DXFAreaError) as exc:
        stage = getattr(exc, "stage", "read")
        raise HTTPException(
            status_code=400,
            detail=str(exc),
            headers={"X-GD-Stage": stage},
        ) from exc
    finally:
        await file.close()
        if temp_path:
            temp_path.unlink(missing_ok=True)
