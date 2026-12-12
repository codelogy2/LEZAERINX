
# ==========================================
# GoldDesign - Alloy Elements Registry
# File: materials/elements.py
#
# فهرست عناصر مجاز برای ترکیب آلیاژها
#
# نکته:
# اطلاعات چگالی عناصر در density.py نگهداری می‌شود.
# این فایل فقط هویت و دسته‌بندی عناصر را مشخص می‌کند.
# ==========================================

ELEMENTS_DATABASE = {

    # --------------------------------------
    # فلزات گران‌بها
    # --------------------------------------

    "gold": {
        "name_fa": "طلا",
        "name_en": "Gold",
        "symbol": "Au",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "silver": {
        "name_fa": "نقره",
        "name_en": "Silver",
        "symbol": "Ag",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "platinum": {
        "name_fa": "پلاتین",
        "name_en": "Platinum",
        "symbol": "Pt",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "palladium": {
        "name_fa": "پالادیوم",
        "name_en": "Palladium",
        "symbol": "Pd",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "rhodium": {
        "name_fa": "رودیوم",
        "name_en": "Rhodium",
        "symbol": "Rh",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "ruthenium": {
        "name_fa": "روتنیم",
        "name_en": "Ruthenium",
        "symbol": "Ru",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "iridium": {
        "name_fa": "ایریدیوم",
        "name_en": "Iridium",
        "symbol": "Ir",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    "osmium": {
        "name_fa": "اسمیم",
        "name_en": "Osmium",
        "symbol": "Os",
        "category": "precious_metal",
        "alloy_enabled": True,
    },

    # --------------------------------------
    # فلزات پایه و عناصر آلیاژی
    # --------------------------------------

    "copper": {
        "name_fa": "مس",
        "name_en": "Copper",
        "symbol": "Cu",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "nickel": {
        "name_fa": "نیکل",
        "name_en": "Nickel",
        "symbol": "Ni",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "zinc": {
        "name_fa": "روی",
        "name_en": "Zinc",
        "symbol": "Zn",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "tin": {
        "name_fa": "قلع",
        "name_en": "Tin",
        "symbol": "Sn",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "aluminum": {
        "name_fa": "آلومینیوم",
        "name_en": "Aluminum",
        "symbol": "Al",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "iron": {
        "name_fa": "آهن",
        "name_en": "Iron",
        "symbol": "Fe",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "cobalt": {
        "name_fa": "کبالت",
        "name_en": "Cobalt",
        "symbol": "Co",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "chromium": {
        "name_fa": "کروم",
        "name_en": "Chromium",
        "symbol": "Cr",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "tungsten": {
        "name_fa": "تنگستن",
        "name_en": "Tungsten",
        "symbol": "W",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "magnesium": {
        "name_fa": "منیزیم",
        "name_en": "Magnesium",
        "symbol": "Mg",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "molybdenum": {
        "name_fa": "مولیبدن",
        "name_en": "Molybdenum",
        "symbol": "Mo",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "tantalum": {
        "name_fa": "تانتالوم",
        "name_en": "Tantalum",
        "symbol": "Ta",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "niobium": {
        "name_fa": "نیوبیوم",
        "name_en": "Niobium",
        "symbol": "Nb",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "bismuth": {
        "name_fa": "بیسموت",
        "name_en": "Bismuth",
        "symbol": "Bi",
        "category": "base_metal",
        "alloy_enabled": True,
    },

    "lead": {
        "name_fa": "سرب",
        "name_en": "Lead",
        "symbol": "Pb",
        "category": "base_metal",
        "alloy_enabled": True,
    },
}


def get_element(element_id: str) -> dict | None:
    """
    دریافت اطلاعات یک عنصر با استفاده از شناسه آن.
    چگالی عنصر از density.py خوانده می‌شود، نه از این فایل.
    """
    return ELEMENTS_DATABASE.get(element_id)


def get_all_elements() -> dict:
    """
    دریافت فهرست کامل عناصر قابل استفاده در آلیاژسازی.
    """
    return ELEMENTS_DATABASE.copy()


def get_elements_by_category(category: str) -> dict:
    """
    دریافت عناصر بر اساس دسته‌بندی:
    precious_metal یا base_metal
    """
    return {
        element_id: data
        for element_id, data in ELEMENTS_DATABASE.items()
        if data["category"] == category
    }


def is_valid_element(element_id: str) -> bool:
    """
    بررسی معتبر بودن شناسه عنصر برای استفاده در آلیاژسازی.
    """
    element = get_element(element_id)

    return (
        element is not None
        and element["alloy_enabled"] is True
    )
