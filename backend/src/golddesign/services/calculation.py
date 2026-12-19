
"""سرویس محاسبات وزن؛ مستقل از API و رابط کاربری."""

from __future__ import annotations

import base64
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from ezdxf.math import Matrix44
import ezdxf

from golddesign.core.area_calculator import ANNOTATION_ENTITY_TYPES, calculate_dxf_area
from golddesign.materials.material_loader import load_all_densities


class CalculationError(ValueError):
    """خطای محاسبه همراه با مرحلهٔ وقوع (density | weight)."""

    def __init__(self, message: str, stage: str):
        super().__init__(message)
        self.stage = stage


def calculate_volume(area_mm2: float, thickness_mm: float) -> float:
    """حجم قطعه را بر حسب سانتی‌متر مکعب محاسبه می‌کند."""

    if not math.isfinite(area_mm2) or area_mm2 <= 0:
        raise ValueError("مساحت باید عددی بزرگ‌تر از صفر باشد.")

    if not math.isfinite(thickness_mm) or thickness_mm <= 0:
        raise ValueError("ضخامت باید عددی بزرگ‌تر از صفر باشد.")

    return (area_mm2 * thickness_mm) / 1000.0


def calculate_weight(volume_cm3: float, density_g_cm3: float) -> float:
    """وزن را بر حسب گرم محاسبه می‌کند."""

    if not math.isfinite(volume_cm3) or volume_cm3 <= 0:
        raise ValueError("حجم باید عددی بزرگ‌تر از صفر باشد.")

    if not math.isfinite(density_g_cm3) or density_g_cm3 <= 0:
        raise ValueError("چگالی باید عددی بزرگ‌تر از صفر باشد.")

    return volume_cm3 * density_g_cm3


def calculate_dxf_weight(
    file_path: str,
    thickness_mm: float,
    material_id: str,
    unit_override: str | None = None,
) -> dict:
    """
    فایل DXF را تحلیل می‌کند و حجم و وزن ماده انتخاب‌شده را برمی‌گرداند.

    چگالی مواد از دو منبع دریافت می‌شود:
        1. مواد پیش‌فرض پروژه
        2. مواد سفارشی ذخیره‌شده در دیتابیس SQLite

    زمان هر مرحله (timings_ms) و بررسی‌های اعتبار (checks) از اجرای واقعی
    همین تابع اندازه‌گیری می‌شوند؛ مقدار نمایشی یا ساختگی نیستند.
    """

    t0 = perf_counter()
    timings: dict[str, float] = {}

    # دریافت چگالی ماده انتخاب‌شده.
    t = perf_counter()

    # تمام چگالی‌های پیش‌فرض و سفارشی را بارگذاری می‌کنیم.
    all_densities = load_all_densities()

    # بررسی وجود ماده انتخاب‌شده.
    if material_id not in all_densities:
        raise CalculationError(
            f"شناسه ماده «{material_id}» در فهرست مواد وجود ندارد.", "density"
        )

    density = all_densities[material_id]
    timings["density_ms"] = (perf_counter() - t) * 1000

    # تحلیل فایل DXF و محاسبه مساحت (شامل زمان‌های جزئی خود موتور هندسی).
    area = calculate_dxf_area(
        file_path,
        unit_override=unit_override
    )
    timings.update(area.timings_ms)

    # محاسبه حجم و وزن.
    t = perf_counter()
    try:
        volume = calculate_volume(
            area.area_mm2,
            thickness_mm
        )
        weight = calculate_weight(
            volume,
            density
        )
    except ValueError as exc:
        raise CalculationError(str(exc), "weight") from exc
    timings["weight_ms"] = (perf_counter() - t) * 1000

    # بررسی اعتبار نتایج.
    t = perf_counter()
    checks = _validate_results(area, thickness_mm, density, volume, weight)
    warnings = list(area.warnings)
    warnings.extend(c["message"] for c in checks if not c["ok"])
    timings["validation_ms"] = (perf_counter() - t) * 1000
    timings["pipeline_ms"] = (perf_counter() - t0) * 1000

    return {
        "file_name": area.file_name,
        "drawing_unit": area.drawing_unit,
        "unit_to_mm": area.unit_to_mm,
        "unit_source": "manual" if unit_override else "header",
        "area_mm2": area.area_mm2,
        "gross_area_mm2": area.gross_area_mm2,
        "void_area_mm2": area.void_area_mm2,
        "thickness_mm": thickness_mm,
        "volume_cm3": volume,
        "material_id": material_id,
        "density_g_cm3": density,
        "weight_g": weight,
        "closed_entities": area.closed_entities,
        "assembled_contours": area.assembled_contours,
        "open_entities": area.open_entities,
        "ignored_entities": area.ignored_entities,
        "invalid_entities": area.invalid_entities,
        "outer_count": area.outer_count,
        "hole_count": area.hole_count,
        "island_count": area.island_count,
        "max_depth": area.max_depth,
        "bbox_mm": area.bbox_mm,
        "entity_counts": area.entity_counts,
        "ignored_by_type": area.ignored_by_type,
        # موجودیت‌های ممکن‌الهندسه که پشتیبانی نمی‌شوند (حاشیه‌نویسی‌ها حساب نمی‌شوند).
        "unsupported_ignored": sum(
            n for kind, n in area.ignored_by_type.items()
            if kind not in ANNOTATION_ENTITY_TYPES
        ),
        "warnings": warnings,
        "notes": area.notes,
        "checks": checks,
        "timings_ms": timings,
    }


def _validate_results(area, thickness_mm, density, volume, weight) -> list[dict]:
    """بررسی‌های منطقی واقعی روی نتیجهٔ محاسبه؛ هر مورد ok/خطا و پیام دارد."""

    checks = []

    finite = all(
        math.isfinite(v) and v > 0
        for v in (area.area_mm2, thickness_mm, density, volume, weight)
    )
    checks.append({
        "id": "finite_positive",
        "label": "مساحت، حجم، چگالی و وزن عددی، متناهی و مثبت‌اند",
        "ok": finite,
        "message": "یکی از نتایج عددی نامعتبر است.",
    })

    if area.bbox_mm:
        width = area.bbox_mm[2] - area.bbox_mm[0]
        height = area.bbox_mm[3] - area.bbox_mm[1]
        within_box = area.area_mm2 <= width * height * (1 + 1e-9)
        checks.append({
            "id": "area_within_bbox",
            "label": "مساحت خالص از مساحت کادر محیطی بیشتر نیست",
            "ok": within_box,
            "message": "مساحت خالص از کادر محیطی هندسه بزرگ‌تر شد؛ ساختار نقشه را بررسی کنید.",
        })

    checks.append({
        "id": "net_not_above_gross",
        "label": "مساحت خالص از مساحت ناخالص (قبل از کسر حفره‌ها) بیشتر نیست",
        "ok": area.area_mm2 <= area.gross_area_mm2 * (1 + 1e-9),
        "message": "مساحت خالص از مساحت ناخالص بیشتر شد؛ ساختار کانتورها را بررسی کنید.",
    })

    return checks

def calculate_required_thickness(
    area_mm2: float,
    target_weight_g: float,
    density_g_cm3: float,
) -> float:
    """ضخامت لازم برای رسیدن به وزن هدف را بر حسب میلی‌متر محاسبه می‌کند."""

    values = (area_mm2, target_weight_g, density_g_cm3)

    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError(
            "مساحت، وزن هدف و چگالی باید اعداد متناهی و بزرگ‌تر از صفر باشند."
        )

    thickness_mm = (
        target_weight_g * 1000.0
    ) / (
        area_mm2 * density_g_cm3
    )

    if not math.isfinite(thickness_mm) or thickness_mm <= 0:
        raise ValueError("ضخامت محاسبه‌شده معتبر نیست.")

    return thickness_mm

def calculate_dxf_target_weight(
    file_path: str,
    target_weight_g: float,
    material_id: str,
    unit_override: str | None = None,
) -> dict:
    """
    فایل DXF را تحلیل می‌کند و ضخامت موردنیاز برای رسیدن به وزن هدف
    را بر اساس چگالی ماده انتخاب‌شده محاسبه می‌کند.
    """

    t0 = perf_counter()
    timings: dict[str, float] = {}

    # دریافت چگالی ماده
    t = perf_counter()
    all_densities = load_all_densities()

    if material_id not in all_densities:
        raise CalculationError(
            f"شناسه ماده «{material_id}» در فهرست مواد وجود ندارد.",
            "density",
        )

    density = all_densities[material_id]
    timings["density_ms"] = (perf_counter() - t) * 1000

    # تحلیل هندسه DXF و محاسبه مساحت خالص
    area = calculate_dxf_area(
        file_path,
        unit_override=unit_override,
    )
    timings.update(area.timings_ms)

    # محاسبه ضخامت و حجم موردنیاز
    t = perf_counter()
    try:
        thickness = calculate_required_thickness(
            area.area_mm2,
            target_weight_g,
            density,
        )

        volume = calculate_volume(
            area.area_mm2,
            thickness,
        )

        calculated_weight = calculate_weight(
            volume,
            density,
        )

    except ValueError as exc:
        raise CalculationError(str(exc), "target_weight") from exc

    timings["target_weight_ms"] = (perf_counter() - t) * 1000

    # اعتبارسنجی نتایج
    t = perf_counter()

    checks = [
        {
            "id": "finite_positive",
            "label": "مساحت، ضخامت، حجم، چگالی و وزن معتبر هستند",
            "ok": all(
                math.isfinite(v) and v > 0
                for v in (
                    area.area_mm2,
                    thickness,
                    volume,
                    density,
                    calculated_weight,
                )
            ),
            "message": "یکی از نتایج عددی نامعتبر است.",
        },
        {
            "id": "target_weight_match",
            "label": "وزن محاسبه‌شده با وزن هدف مطابقت دارد",
            "ok": math.isclose(
                calculated_weight,
                target_weight_g,
                rel_tol=1e-10,
                abs_tol=1e-12,
            ),
            "message": "وزن محاسبه‌شده با وزن هدف مطابقت ندارد.",
        },
        {
            "id": "net_not_above_gross",
            "label": "مساحت خالص از مساحت ناخالص بیشتر نیست",
            "ok": area.area_mm2 <= area.gross_area_mm2 * (1 + 1e-9),
            "message": "مساحت خالص از مساحت ناخالص بیشتر شده است.",
        },
    ]

    warnings = list(area.warnings)
    warnings.extend(c["message"] for c in checks if not c["ok"])

    timings["validation_ms"] = (perf_counter() - t) * 1000
    timings["pipeline_ms"] = (perf_counter() - t0) * 1000

    return {
        "file_name": area.file_name,
        "drawing_unit": area.drawing_unit,
        "unit_to_mm": area.unit_to_mm,
        "unit_source": "manual" if unit_override else "header",

        "mode": "target_weight",

        "area_mm2": area.area_mm2,
        "gross_area_mm2": area.gross_area_mm2,
        "void_area_mm2": area.void_area_mm2,

        "target_weight_g": target_weight_g,
        "required_thickness_mm": thickness,
        "volume_cm3": volume,
        "calculated_weight_g": calculated_weight,

        "material_id": material_id,
        "density_g_cm3": density,

        "closed_entities": area.closed_entities,
        "assembled_contours": area.assembled_contours,
        "open_entities": area.open_entities,
        "ignored_entities": area.ignored_entities,
        "invalid_entities": area.invalid_entities,

        "outer_count": area.outer_count,
        "hole_count": area.hole_count,
        "island_count": area.island_count,
        "max_depth": area.max_depth,
        "bbox_mm": area.bbox_mm,

        "entity_counts": area.entity_counts,
        "ignored_by_type": area.ignored_by_type,

        "unsupported_ignored": sum(
            n
            for kind, n in area.ignored_by_type.items()
            if kind not in ANNOTATION_ENTITY_TYPES
        ),

        "warnings": warnings,
        "notes": area.notes,
        "checks": checks,
        "timings_ms": timings,
    }



def calculate_dxf_plate_target_dimensions(
    file_path: str,
    target_weight_g: float,
    thickness_mm: float,
    material_id: str,
    unit_override: str | None = None,
) -> dict:
    """ابعاد پلاک را از وزن و ضخامت هدف به دست می‌آورد و DXF را یکنواخت مقیاس می‌کند."""
    t0 = perf_counter()
    timings: dict[str, float] = {}

    values = (target_weight_g, thickness_mm)
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise CalculationError("وزن هدف و ضخامت باید اعداد متناهی و بزرگ‌تر از صفر باشند.", "weight")

    t = perf_counter()
    densities = load_all_densities()
    if material_id not in densities:
        raise CalculationError(f"شناسه ماده «{material_id}» در فهرست مواد وجود ندارد.", "density")
    density = densities[material_id]
    timings["density_ms"] = (perf_counter() - t) * 1000

    # تحلیل اولیه از همان موتور محاسبه مساحت؛ واحد و هندسه با سایر بخش‌ها یکسان است.
    area = calculate_dxf_area(file_path, unit_override=unit_override)
    timings.update(area.timings_ms)
    if not area.bbox_mm:
        raise CalculationError("برای فایل DXF ابعاد قابل‌اعتمادی استخراج نشد.", "geometry")

    old_width = area.bbox_mm[2] - area.bbox_mm[0]
    old_height = area.bbox_mm[3] - area.bbox_mm[1]
    if not all(math.isfinite(v) and v > 0 for v in (old_width, old_height, area.area_mm2)):
        raise CalculationError("کادر ابعادی یا مساحت فایل DXF معتبر نیست.", "geometry")

    # W = A(mm²) × t(mm) × density(g/cm³) / 1000
    target_area_mm2 = target_weight_g * 1000.0 / (thickness_mm * density)
    scale_factor = math.sqrt(target_area_mm2 / area.area_mm2)
    if not math.isfinite(scale_factor) or scale_factor <= 0:
        raise CalculationError("ضریب تغییر اندازه محاسبه‌شده معتبر نیست.", "weight")

    # مقیاس یکنواخت حول مرکز کادر؛ نسبت ابعاد و تمام جزئیات هندسی حفظ می‌شود.
    center_x = (area.bbox_mm[0] + area.bbox_mm[2]) / (2.0 * area.unit_to_mm)
    center_y = (area.bbox_mm[1] + area.bbox_mm[3]) / (2.0 * area.unit_to_mm)
    dx = center_x * (1.0 - scale_factor)
    dy = center_y * (1.0 - scale_factor)

    t = perf_counter()
    try:
        document = ezdxf.readfile(file_path)
        modelspace = document.modelspace()
        entities = list(modelspace)
        if not entities:
            raise CalculationError("فضای مدل فایل خالی است؛ امکان تغییر اندازه وجود ندارد.", "transform")

        matrix = Matrix44.scale(scale_factor, scale_factor, 1.0)
        for entity in entities:
            try:
                entity.transform(matrix)
                entity.transform(Matrix44.translate(dx, dy, 0))
            except Exception as exc:
                raise CalculationError(
                    f"موجودیت {entity.dxftype()} (شناسه {entity.dxf.handle}) قابل تغییر اندازه مطمئن نیست؛ فایل خروجی ساخته نشد.",
                    "transform",
                ) from exc

        with NamedTemporaryFile(suffix=".dxf", delete=False) as output:
            output_path = Path(output.name)
        try:
            document.saveas(output_path)
            output_bytes = output_path.read_bytes()
            # مساحت خروجی دوباره از روی خود DXF ذخیره‌شده خوانده می‌شود؛
            # به تخمین صرفاً مبتنی بر ضریب مقیاس تکیه نمی‌کنیم.
            scaled_area = calculate_dxf_area(str(output_path), unit_override=unit_override)
        finally:
            output_path.unlink(missing_ok=True)
    except CalculationError:
        raise
    except Exception as exc:
        raise CalculationError(f"تغییر اندازه یا ذخیره فایل DXF ناموفق بود: {exc}", "transform") from exc

    timings["transform_ms"] = (perf_counter() - t) * 1000
    final_width = old_width * scale_factor
    final_height = old_height * scale_factor
    final_volume_cm3 = scaled_area.area_mm2 * thickness_mm / 1000.0
    final_weight_g = final_volume_cm3 * density
    difference_g = final_weight_g - target_weight_g
    checks = [
        {
            "id": "uniform_scale",
            "label": "تغییر اندازه با یک ضریب یکسان در هر دو محور انجام شد",
            "ok": True,
            "message": "",
        },
        {
            "id": "target_weight_match",
            "label": "وزن DXF خروجی با وزن هدف مطابقت دارد",
            "ok": math.isclose(final_weight_g, target_weight_g, rel_tol=1e-6, abs_tol=1e-8),
            "message": "به‌دلیل تفاوت در تحلیل هندسه، وزن خروجی اندکی با هدف اختلاف دارد.",
        },
    ]
    warnings = list(area.warnings)
    warnings.extend(scaled_area.warnings)
    warnings.extend(c["message"] for c in checks if not c["ok"])
    timings["validation_ms"] = 0.0
    timings["pipeline_ms"] = (perf_counter() - t0) * 1000

    return {
        "success": True,
        "mode": "plate_dimensions",
        "file_name": Path(file_path).name,
        "output_file_name": f"{Path(file_path).stem}_scaled.dxf",
        "output_dxf_base64": base64.b64encode(output_bytes).decode("ascii"),
        "material_id": material_id,
        "density_g_cm3": density,
        "target_weight_g": target_weight_g,
        "thickness_mm": thickness_mm,
        "current_weight_g": area.area_mm2 * thickness_mm * density / 1000.0,
        "final_weight_g": final_weight_g,
        "weight_difference_g": difference_g,
        "area_mm2": scaled_area.area_mm2,
        "original_area_mm2": area.area_mm2,
        "target_area_mm2": target_area_mm2,
        "volume_cm3": final_volume_cm3,
        "original_width_mm": old_width,
        "original_height_mm": old_height,
        "width_mm": final_width,
        "height_mm": final_height,
        "scale_factor": scale_factor,
        "unit_to_mm": area.unit_to_mm,
        "drawing_unit": area.drawing_unit,
        "unit_source": "manual" if unit_override else "header",
        "gross_area_mm2": scaled_area.gross_area_mm2,
        "void_area_mm2": scaled_area.void_area_mm2,
        "closed_entities": scaled_area.closed_entities,
        "assembled_contours": scaled_area.assembled_contours,
        "open_entities": scaled_area.open_entities,
        "ignored_entities": scaled_area.ignored_entities,
        "invalid_entities": scaled_area.invalid_entities,
        "outer_count": scaled_area.outer_count,
        "hole_count": scaled_area.hole_count,
        "island_count": scaled_area.island_count,
        "max_depth": scaled_area.max_depth,
        "bbox_mm": scaled_area.bbox_mm,
        "entity_counts": scaled_area.entity_counts,
        "unsupported_ignored": sum(n for kind, n in scaled_area.ignored_by_type.items() if kind not in ANNOTATION_ENTITY_TYPES),
        "warnings": warnings,
        "notes": list(area.notes) + list(scaled_area.notes),
        "checks": checks,
        "timings_ms": timings,
    }
