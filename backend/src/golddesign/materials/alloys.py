
# ==========================================
# GoldDesign - Alloy Analyzer
# File: materials/alloys.py
#
# وظایف:
# 1. اعتبارسنجی ترکیب آلیاژ
# 2. محاسبه چگالی تخمینی
# 3. ارزیابی ریسک ترکیب
# 4. تولید گزارش تحلیل
#
# درصد عناصر بر اساس درصد وزنی هستند.
# ==========================================

from dataclasses import dataclass, field
from math import isfinite
from typing import Optional

from .elements import (
    ELEMENTS_DATABASE,
    get_element,
    is_valid_element,
)

from .density import DENSITY_G_CM3


# ------------------------------------------
# تنظیمات عمومی
# ------------------------------------------

COMPOSITION_TOLERANCE = 0.01

RISK_LEVELS = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "unknown": 0,
}


# ------------------------------------------
# قوانین اولیه ارزیابی ریسک
# ------------------------------------------

ELEMENT_RISK_RULES = {

    "lead": {
        "level": "high",
        "message": (
            "وجود سرب به دلیل سمیت، برای کاربردهای "
            "زیورآلات و تماس پوستی ریسک جدی دارد."
        ),
    },

    "nickel": {
        "level": "medium",
        "message": (
            "نیکل می‌تواند در افراد حساس باعث "
            "واکنش آلرژیک پوستی شود."
        ),
    },

}


# ------------------------------------------
# ارتباط عناصر با چگالی مرجع
# ------------------------------------------

ELEMENT_DENSITY_KEYS = {

    "gold": "gold_24k",
    "silver": "silver_999",
    "platinum": "platinum_999",
    "palladium": "palladium_999",
    "rhodium": "rhodium",
    "ruthenium": "ruthenium",
    "iridium": "iridium",
    "osmium": "osmium",

    "copper": "copper",
    "nickel": "nickel",
    "zinc": "zinc",
    "tin": "tin",
    "aluminum": "aluminum",
    "iron": "iron",
    "cobalt": "cobalt",
    "chromium": "chromium",
    "tungsten": "tungsten",
    "magnesium": "magnesium",
    "molybdenum": "molybdenum",
    "tantalum": "tantalum",
    "niobium": "niobium",
    "bismuth": "bismuth",
    "lead": "lead",

}


# ------------------------------------------
# ساختار نتیجه تحلیل
# ------------------------------------------

@dataclass
class AlloyResult:

    composition_valid: bool

    density: Optional[float] = None

    risk_level: str = "unknown"

    composition_total: float = 0.0

    warnings: list[str] = field(default_factory=list)

    errors: list[str] = field(default_factory=list)

    # خطاها به‌صورت ساخت‌یافته: [{"element": ..., "code": ..., "message": ...}]
    error_items: list[dict] = field(default_factory=list)

    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """تبدیل نتیجه تحلیل به دیکشنری."""

        return {
            "composition_valid": self.composition_valid,
            "density": self.density,
            "risk_level": self.risk_level,
            "composition_total": self.composition_total,
            "warnings": self.warnings.copy(),
            "errors": self.errors.copy(),
            "error_items": [dict(item) for item in self.error_items],
            "recommendations": self.recommendations.copy(),
        }


# ------------------------------------------
# دریافت چگالی یک عنصر
# ------------------------------------------

def _valid_density(value) -> Optional[float]:
    """فقط عدد واقعی، متناهی و مثبت پذیرفته می‌شود؛ هیچ مقدار جایگزینی ساخته نمی‌شود."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or value <= 0
    ):
        return None

    return float(value)


def resolve_element_density_key(element_id: str) -> Optional[str]:
    """
    کلید چگالی عنصر را در density.py پیدا می‌کند.

    ترتیب جست‌وجو (بدون اضافه‌کردن هیچ مقدار ساختگی):
        1. فیلد اختیاری density_key در خود تعریف عنصر (elements.py)
        2. نگاشت قدیمی ELEMENT_DENSITY_KEYS (برای عناصر فلز گران‌بها)
        3. خودِ شناسه عنصر، اگر در density.py با همان نام وجود داشته باشد

    بنابراین برای عنصر جدید کافی است در elements.py تعریف شود و چگالی
    آن در density.py (با همان شناسه یا با density_key) ثبت شده باشد.
    """

    element = get_element(element_id)

    if element is None:
        return None

    candidates = (
        element.get("density_key"),
        ELEMENT_DENSITY_KEYS.get(element_id),
        element_id,
    )

    for key in candidates:
        if isinstance(key, str) and key in DENSITY_G_CM3:
            return key

    return None


def get_element_density(element_id: str) -> Optional[float]:
    """
    دریافت چگالی عنصر از density.py.

    اگر عنصر معتبر نباشد یا چگالی معتبر نداشته باشد، None برمی‌گردد.
    """

    if not is_valid_element(element_id):
        return None

    key = resolve_element_density_key(element_id)

    if key is None:
        return None

    return _valid_density(DENSITY_G_CM3.get(key))


def get_element_status(element_id: str) -> dict:
    """
    وضعیت قابل‌انتخاب‌بودن عنصر برای آلیاژسازی را برمی‌گرداند.

    خروجی:
        {"selectable": bool, "reason": str | None, "density": float | None}
    """

    element = get_element(element_id)

    if element is None:
        return {
            "selectable": False,
            "reason": "عنصر در بانک عناصر تعریف نشده است.",
            "density": None,
        }

    if element.get("alloy_enabled") is not True:
        return {
            "selectable": False,
            "reason": "این عنصر برای آلیاژسازی فعال نشده است.",
            "density": get_element_density_unchecked(element_id),
        }

    density = get_element_density(element_id)

    if density is None:
        return {
            "selectable": False,
            "reason": "چگالی معتبر برای این عنصر در بانک چگالی ثبت نشده است.",
            "density": None,
        }

    return {"selectable": True, "reason": None, "density": density}


def get_element_density_unchecked(element_id: str) -> Optional[float]:
    """چگالی ثبت‌شده را بدون بررسی فعال‌بودن عنصر برمی‌گرداند (فقط برای نمایش)."""

    key = resolve_element_density_key(element_id)

    if key is None:
        return None

    return _valid_density(DENSITY_G_CM3.get(key))


# ------------------------------------------
# اعتبارسنجی ترکیب
# ------------------------------------------

def _element_label(element_id: str) -> str:
    element = get_element(element_id) if isinstance(element_id, str) else None

    if element is None:
        return str(element_id)

    return f"{element['name_fa']} ({element['symbol']})"


def validate_composition_detailed(
    composition: dict[str, float]
) -> list[dict]:
    """
    اعتبارسنجی ترکیب آلیاژ با خروجی ساخت‌یافته.

    هر خطا شامل element (یا None برای خطای کلی)، code و message است.

    مثال ترکیب:
        {"gold": 75, "silver": 15, "copper": 10}

    مجموع درصدها باید 100 باشد.
    """

    items: list[dict] = []

    def add(element, code, message):
        items.append({"element": element, "code": code, "message": message})

    if not isinstance(composition, dict) or not composition:
        add(None, "empty", "ترکیب آلیاژ خالی یا نامعتبر است.")
        return items

    total = 0.0

    for element_id, percentage in composition.items():

        if not isinstance(element_id, str):
            add(None, "bad_id", "شناسه عنصر باید رشته باشد.")
            continue

        element = get_element(element_id)

        if element is None:
            add(element_id, "unknown_element",
                f"عنصر ناشناخته است: {element_id}")
            continue

        label = _element_label(element_id)

        if element.get("alloy_enabled") is not True:
            add(element_id, "disabled_element",
                f"عنصر {label} برای آلیاژسازی فعال نشده است.")
            continue

        if (
            isinstance(percentage, bool)
            or not isinstance(percentage, (int, float))
        ):
            add(element_id, "bad_percentage",
                f"درصد عنصر {label} باید عددی باشد.")
            continue

        if not isfinite(percentage):
            add(element_id, "bad_percentage",
                f"درصد عنصر {label} باید عددی محدود باشد.")
            continue

        if percentage <= 0 or percentage > 100:
            add(element_id, "percentage_range",
                f"درصد عنصر {label} باید بزرگ‌تر از صفر "
                "و حداکثر 100 باشد.")
            continue

        if get_element_density(element_id) is None:
            add(element_id, "no_density",
                f"چگالی معتبر برای عنصر {label} در بانک چگالی ثبت نشده است؛ "
                "مقدار جایگزین فرض نمی‌شود.")
            continue

        total += percentage

    if abs(total - 100) > COMPOSITION_TOLERANCE and not items:
        add(None, "total",
            f"مجموع درصدها باید 100 باشد. مجموع فعلی: {total:.4f}")
    elif abs(total - 100) > COMPOSITION_TOLERANCE:
        # وقتی خطای عنصر وجود دارد، مجموع فقط برای اطلاع کاربر گزارش می‌شود.
        add(None, "total",
            f"مجموع درصدهای معتبر باید 100 باشد. مجموع فعلی: {total:.4f}")

    return items


def validate_composition(
    composition: dict[str, float]
) -> list[str]:
    """
    اعتبارسنجی ترکیب آلیاژ؛ فهرست پیام‌های خطا (خالی یعنی معتبر).
    """

    return [
        item["message"]
        for item in validate_composition_detailed(composition)
    ]


# ------------------------------------------
# محاسبه چگالی آلیاژ
# ------------------------------------------

def calculate_alloy_density(
    composition: dict[str, float]
) -> float:
    """
    تخمین چگالی آلیاژ از درصد وزنی عناصر.

    فرمول:

        Density = 1 / Sum(weight_fraction / element_density)

    این فرمول یک تخمین نظری است و تغییر حجم ناشی از
    تشکیل آلیاژ را به صورت مستقل محاسبه نمی‌کند.
    """

    errors = validate_composition(composition)

    if errors:
        raise ValueError(" | ".join(errors))

    specific_volume = 0.0

    for element_id, percentage in composition.items():

        density = get_element_density(element_id)

        if density is None:
            raise ValueError(
                f"چگالی عنصر {element_id} در دسترس نیست."
            )

        weight_fraction = percentage / 100.0

        specific_volume += weight_fraction / density

    if specific_volume <= 0:
        raise ValueError("حجم مخصوص محاسبه‌شده معتبر نیست.")

    return 1.0 / specific_volume


# ------------------------------------------
# ارزیابی ریسک
# ------------------------------------------

def evaluate_alloy_risk(
    composition: dict[str, float]
) -> dict:
    """
    بررسی ریسک‌های شناخته‌شده عناصر موجود در ترکیب.

    توجه:
        نبود هشدار به معنی تأیید ایمنی یا کیفیت آلیاژ نیست.
    """

    warnings = []
    recommendations = []

    risk_level = "low"

    for element_id, percentage in composition.items():

        if percentage <= 0:
            continue

        rule = ELEMENT_RISK_RULES.get(element_id)

        if rule is None:
            continue

        warnings.append({
            "element": element_id,
            "percentage": percentage,
            "level": rule["level"],
            "message": rule["message"],
        })

        if (
            RISK_LEVELS[rule["level"]]
            > RISK_LEVELS[risk_level]
        ):
            risk_level = rule["level"]

    if risk_level == "high":

        recommendations.append(
            "پیش از استفاده، ترکیب از نظر ایمنی و کاربرد نهایی "
            "باید بررسی شود."
        )

    elif risk_level == "medium":

        recommendations.append(
            "میزان نیکل و احتمال حساسیت پوستی باید "
            "با توجه به کاربرد محصول بررسی شود."
        )

    else:

        recommendations.append(
            "در قوانین فعلی هشدار شناخته‌شده‌ای پیدا نشد. "
            "این نتیجه تأیید کیفیت یا ایمنی آلیاژ نیست."
        )

    return {
        "risk_level": risk_level,
        "warnings": warnings,
        "recommendations": recommendations,
    }


# ------------------------------------------
# تحلیل کامل آلیاژ
# ------------------------------------------

def analyze_alloy(
    composition: dict[str, float]
) -> dict:
    """
    تحلیل کامل ترکیب آلیاژ.

    مراحل:
        1. اعتبارسنجی عناصر
        2. بررسی مجموع درصدها
        3. محاسبه چگالی
        4. ارزیابی ریسک
        5. تولید گزارش
    """

    error_items = validate_composition_detailed(composition)
    errors = [item["message"] for item in error_items]

    composition_total = 0.0

    if isinstance(composition, dict):

        for percentage in composition.values():

            if (
                isinstance(percentage, (int, float))
                and not isinstance(percentage, bool)
                and isfinite(percentage)
            ):
                composition_total += percentage

    if errors:

        return AlloyResult(
            composition_valid=False,
            risk_level="unknown",
            composition_total=composition_total,
            errors=errors,
            error_items=error_items,
        ).to_dict()

    density = calculate_alloy_density(composition)

    risk = evaluate_alloy_risk(composition)

    return AlloyResult(
        composition_valid=True,
        density=round(density, 4),
        risk_level=risk["risk_level"],
        composition_total=composition_total,
        warnings=risk["warnings"],
        recommendations=risk["recommendations"],
    ).to_dict()
