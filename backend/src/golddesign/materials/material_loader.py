
from .density import DENSITY_G_CM3
from .material_store import get_all_materials


def load_all_densities() -> dict[str, float]:
    """
    تمام چگالی‌های پروژه را در یک دیکشنری جمع‌آوری می‌کند.

    منابع:
        1. چگالی‌های پیش‌فرض density.py
        2. چگالی‌های ذخیره‌شده در SQLite

    خروجی:
        یک دیکشنری کامل با ساختار DENSITY_G_CM3
    """

    # ابتدا تمام چگالی‌های پیش‌فرض را کپی می‌کنیم.
    all_densities = DENSITY_G_CM3.copy()

    # سپس تمام مواد ذخیره‌شده در دیتابیس را می‌خوانیم.
    saved_materials = get_all_materials()

    # چگالی مواد ذخیره‌شده را به دیکشنری اضافه می‌کنیم.
    for material in saved_materials:
        material_id = material["material_id"]
        density = material["density_g_cm3"]

        all_densities[material_id] = float(density)

    return all_densities
