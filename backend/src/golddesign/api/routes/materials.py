
"""مسیرهای مربوط به فهرست مواد."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import sqlite3

from golddesign.materials.density import DENSITY_G_CM3
from golddesign.materials.material_loader import load_all_densities
from golddesign.materials.material_store import (
    add_material,
    delete_material,
    get_all_materials,
)
from golddesign.materials.alloys import (
    analyze_alloy,
    get_element_status,
    get_element_density_unchecked,
)
from golddesign.materials.alloy_store import (
    delete_material_composition,
    get_alloy_history,
    get_alloy_history_item,
    get_material_compositions,
    save_alloy_analysis,
    save_material_composition,
)
from golddesign.materials.elements import ELEMENTS_DATABASE


router = APIRouter(
    prefix="/api/materials",
    tags=["materials"]
)


# نام فارسی خانواده‌های مواد پیش‌فرض
FAMILY_LABELS = {
    "gold": "طلا",
    "silver": "نقره",
    "platinum": "پلاتین",
    "palladium": "پالادیوم",
    "copper": "مس",
    "brass": "برنج",
    "bronze": "برنز",
    "nickel": "نیکل",
    "aluminum": "آلومینیوم",
    "iron": "آهن",
    "titanium": "تیتانیوم",
    "zinc": "روی",
    "tin": "قلع",
    "lead": "سرب",
    "tungsten": "تنگستن",
    "cobalt": "کبالت",
    "chromium": "کروم",
    "magnesium": "منیزیم",
    "molybdenum": "مولیبدن",
    "tantalum": "تانتالوم",
    "niobium": "نیوبیوم",
    "bismuth": "بیسموت",
    "rhodium": "رودیوم",
    "ruthenium": "روتنیم",
    "iridium": "ایریدیوم",
    "osmium": "اسمیم",
    "stainless": "فولاد ضدزنگ",
    "carbon": "فولاد کربنی",
    "cupronickel": "مس-نیکل",
}


# نام فارسی جزئیات آلیاژهای پیش‌فرض
DETAIL_LABELS = {
    "24k": "۲۴ عیار خالص",
    "22k_yellow": "۲۲ عیار زرد",
    "21k_yellow": "۲۱ عیار زرد",
    "18k_yellow": "۱۸ عیار زرد",
    "18k_rose": "۱۸ عیار رزگلد",
    "18k_red": "۱۸ عیار قرمز",
    "18k_white_palladium": "۱۸ عیار سفید پالادیومی",
    "18k_white_nickel": "۱۸ عیار سفید نیکلی",
    "14k_yellow": "۱۴ عیار زرد",
    "14k_white": "۱۴ عیار سفید",
    "14k_rose": "۱۴ عیار رزگلد",
    "10k_yellow": "۱۰ عیار زرد",
    "9k_yellow": "۹ عیار زرد",
    "8k": "۸ عیار",
    "999": "۹۹۹",
    "925_sterling": "۹۲۵ استرلینگ",
    "958_britannia": "۹۵۸ بریتانیا",
    "950_ruthenium": "۹۵۰ روتنیم",
    "950_iridium": "۹۵۰ ایریدیوم",
    "900_iridium": "۹۰۰ ایریدیوم",
    "304": "گرید ۳۰۴",
    "316l": "گرید ۳۱۶L",
}


def _material_label(material_id: str) -> str:
    """برای مواد پیش‌فرض یک عنوان فارسی تولید می‌کند."""

    family, _, detail = material_id.partition("_")

    family_label = FAMILY_LABELS.get(
        family,
        family.capitalize()
    )

    detail_label = DETAIL_LABELS.get(
        detail,
        detail.replace("_", " ")
    )

    return (
        f"{family_label} — {detail_label}"
        if detail
        else family_label
    )


KIND_LABELS = {
    "standard": "استاندارد / مرجع",
    "custom": "سفارشی",
    "calculated": "محاسبه‌شده توسط کاربر",
}

NO_COMPOSITION_STATUS = "در بانک فعلی ثبت نشده"


def _build_catalog() -> list[dict]:
    """
    فهرست یکپارچهٔ مواد: استاندارد (density.py)، سفارشی و محاسبه‌شده (SQLite).

    ترکیب شیمیایی فقط برای موادی که واقعاً از یک تحلیل آلیاژ ساخته شده‌اند
    برگردانده می‌شود؛ برای بقیه None است و هیچ ترکیبی حدس زده نمی‌شود.
    """

    all_densities = load_all_densities()
    custom_materials = {item["material_id"]: item for item in get_all_materials()}
    compositions = get_material_compositions()
    catalog = []

    for material_id, density in all_densities.items():
        custom = custom_materials.get(material_id)
        stored = compositions.get(material_id) if custom else None
        composition = stored["composition"] if stored else None
        warnings: list[str] = []
        notes: list[str] = []

        if custom is None:
            kind = "standard"
            notes.append("چگالی مرجع ثابت از بانک مواد برنامه است.")
        elif composition is not None:
            kind = "calculated"
            analysis = analyze_alloy(composition)
            notes.append("چگالی نظری از ترکیب وزنی محاسبه شده و جایگزین وزن‌کشی واقعی نیست.")
            if analysis["composition_valid"]:
                warnings.extend(w["message"] for w in analysis["warnings"])
            else:
                warnings.append(
                    "ترکیب ذخیره‌شده با بانک عناصر فعلی سازگار نیست: "
                    + " | ".join(analysis["errors"])
                )
        else:
            kind = "custom"
            notes.append("ماده سفارشی؛ چگالی را کاربر ثبت کرده است.")

        if composition is None:
            warnings.append("ترکیب شیمیایی این ماده در بانک ثبت نشده است.")

        catalog.append({
            "id": material_id,
            "label": custom["name_fa"] if custom else _material_label(material_id),
            "name_fa": custom["name_fa"] if custom else _material_label(material_id),
            "name_en": custom["name_en"] if custom else material_id.replace("_", " "),
            "category": custom["category"] if custom else material_id.split("_")[0],
            "density_g_cm3": float(density),
            "is_custom": custom is not None,
            "kind": kind,
            "kind_label": KIND_LABELS[kind],
            "composition": composition,
            "composition_status": "ثبت‌شده از تحلیل کاربر" if composition else NO_COMPOSITION_STATUS,
            "warnings": warnings,
            "notes": notes,
            "source_history_id": stored["source_history_id"] if stored else None,
        })

    return catalog


@router.get("")
def list_materials():
    """
    فهرست تمام مواد پیش‌فرض و سفارشی را همراه با چگالی برمی‌گرداند.
    """

    result = [
        {key: item[key] for key in (
            "id", "label", "name_fa", "name_en", "category",
            "density_g_cm3", "is_custom", "kind", "kind_label")}
        for item in _build_catalog()
    ]

    return {
        "materials": result,
        "count": len(result),
    }


class CustomMaterialRequest(BaseModel):
    material_id: str = Field(min_length=1, max_length=60)
    name_fa: str = Field(min_length=1, max_length=100)
    name_en: str = Field(min_length=1, max_length=100)
    density_g_cm3: float
    category: str = Field(default="custom", min_length=1, max_length=40)


@router.post("", status_code=201)
def create_custom_material(payload: CustomMaterialRequest):
    """یک ماده سفارشی با چگالی مشخص ذخیره می‌کند (ترکیب شیمیایی ثبت نمی‌شود)."""

    material_id = payload.material_id.strip()

    if material_id in DENSITY_G_CM3:
        raise HTTPException(
            status_code=409,
            detail="این شناسه برای یک ماده مرجع برنامه رزرو است؛ شناسهٔ دیگری انتخاب کنید.",
        )

    try:
        add_material(
            material_id, payload.name_fa, payload.name_en,
            payload.density_g_cm3, payload.category,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="ماده‌ای با این شناسه قبلاً ثبت شده است.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"material_id": material_id, "density_g_cm3": float(payload.density_g_cm3)}


@router.delete("/{material_id}")
def delete_custom_material(material_id: str):
    """فقط مواد سفارشی/محاسبه‌شده حذف می‌شوند؛ مواد مرجع برنامه قابل حذف نیستند."""

    if material_id in DENSITY_G_CM3:
        raise HTTPException(status_code=403, detail="ماده مرجع برنامه قابل حذف نیست.")

    try:
        delete_material(material_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    delete_material_composition(material_id)
    return {"deleted": material_id}


# ----------------------- بانک آلیاژ و تحلیل ترکیب -----------------------

alloys_router = APIRouter(prefix="/api", tags=["alloys"])


class CompositionComponent(BaseModel):
    element: str
    percent: float


class AlloyAnalysisRequest(BaseModel):
    name: str = Field(default="", max_length=100)
    # روش قدیمی (دیکشنری) هنوز پذیرفته می‌شود؛ روش جدید (فهرست) تکرار عنصر را تشخیص می‌دهد.
    composition: dict[str, float] | None = None
    components: list[CompositionComponent] | None = None


def _element_payload(element_id: str, data: dict) -> dict:
    status = get_element_status(element_id)
    return {
        "id": element_id,
        "name_fa": data.get("name_fa", ""),
        "name_en": data.get("name_en", ""),
        "symbol": data.get("symbol", ""),
        "category": data.get("category", ""),
        "alloy_enabled": data.get("alloy_enabled") is True,
        "selectable": status["selectable"],
        "unavailable_reason": status["reason"],
        # چگالی فقط در صورت وجود واقعی در بانک؛ در غیر این صورت None.
        "density_g_cm3": get_element_density_unchecked(element_id),
    }


@alloys_router.get("/elements", include_in_schema=True)
def list_elements():
    """
    تمام عناصر تعریف‌شده در elements.py، همراه با وضعیت قابل‌انتخاب‌بودن.

    رابط کاربری فقط از همین فهرست پر می‌شود؛ عنصر جدید بدون تغییر HTML/JS ظاهر می‌شود.
    """
    elements = [_element_payload(eid, data) for eid, data in ELEMENTS_DATABASE.items()]
    return {
        "elements": elements,
        "count": len(elements),
        "selectable_count": sum(1 for e in elements if e["selectable"]),
    }


@alloys_router.get("/alloys", include_in_schema=True)
def list_alloy_catalog():
    """بانک مرجع مواد و آلیاژها و فهرست عناصر قابل تحلیل."""
    catalog = _build_catalog()
    elements = [_element_payload(eid, data) for eid, data in ELEMENTS_DATABASE.items()]
    return {
        "materials": catalog,
        "elements": elements,
        "count": len(catalog),
        "counts_by_kind": {
            kind: sum(1 for item in catalog if item["kind"] == kind) for kind in KIND_LABELS
        },
    }


@alloys_router.get("/alloys/history", include_in_schema=True)
def list_alloy_analysis_history(limit: int | None = None):
    """آخرین تحلیل‌های موفق ثبت‌شده را برمی‌گرداند."""
    items = get_alloy_history(limit)
    return {"items": items, "count": len(items)}


def _composition_from_request(payload: AlloyAnalysisRequest) -> dict[str, float]:
    """ترکیب را از درخواست می‌سازد و عنصر تکراری را رد می‌کند."""

    if payload.components is not None:
        composition: dict[str, float] = {}
        duplicates: list[str] = []
        for component in payload.components:
            element_id = component.element.strip()
            if element_id in composition and element_id not in duplicates:
                duplicates.append(element_id)
            composition[element_id] = component.percent
        if duplicates:
            names = "، ".join(
                ELEMENTS_DATABASE.get(e, {}).get("name_fa", e) for e in duplicates)
            raise HTTPException(status_code=422, detail={
                "errors": [f"عنصر تکراری در ترکیب: {names}. هر عنصر فقط یک‌بار مجاز است."],
                "error_items": [
                    {"element": e, "code": "duplicate", "message": "عنصر تکراری است."}
                    for e in duplicates
                ],
                "composition_total": sum(c.percent for c in payload.components),
            })
        return composition

    if payload.composition is not None:
        return payload.composition

    raise HTTPException(status_code=422, detail={
        "errors": ["ترکیب آلیاژ ارسال نشده است."], "error_items": [], "composition_total": 0.0})


@alloys_router.post("/alloys/analyze", include_in_schema=True)
def create_alloy_analysis(payload: AlloyAnalysisRequest):
    """ترکیب وزنی دستی را تحلیل و نتیجه معتبر را در تاریخچه ذخیره می‌کند."""
    composition = _composition_from_request(payload)
    result = analyze_alloy(composition)
    if not result["composition_valid"]:
        raise HTTPException(status_code=422, detail={
            "errors": result["errors"],
            "error_items": result.get("error_items", []),
            "composition_total": result["composition_total"],
        })
    saved = save_alloy_analysis(payload.name, composition, result)
    return {**saved, "analysis": result}


@alloys_router.post("/alloys/history/{history_id}/material", status_code=201, include_in_schema=True)
def save_history_as_material(history_id: int):
    """
    نتیجهٔ یک تحلیل ذخیره‌شده را به‌عنوان «ماده محاسبه‌شده» قابل انتخاب در محاسبه وزن ثبت می‌کند.

    چگالی همان چگالی نظری تحلیل است و ترکیب واقعی ثبت‌شده همراه ماده نگهداری می‌شود.
    """
    item = get_alloy_history_item(history_id)
    if item is None:
        raise HTTPException(status_code=404, detail="تحلیل موردنظر پیدا نشد.")

    material_id = f"calc_{history_id}"
    name = item["name"].strip() or f"آلیاژ محاسبه‌شده شماره {history_id}"

    try:
        add_material(
            material_id, name, f"Calculated alloy #{history_id}",
            float(item["density_g_cm3"]), "calculated_alloy",
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="این تحلیل قبلاً به‌عنوان ماده ثبت شده است.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    save_material_composition(material_id, item["composition"], history_id)
    return {"material_id": material_id, "name_fa": name, "density_g_cm3": float(item["density_g_cm3"])}
