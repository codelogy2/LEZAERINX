"""اطلاعات زنده و واقعی سخت‌افزار میزبان GoldDesign."""

from datetime import timedelta
import platform
import time

import psutil
from fastapi import APIRouter

router = APIRouter(prefix="/api/system", tags=["system"])

# مقدار اولیه برای اینکه اولین نمونه CPU هم واقعی و معنادار باشد.
psutil.cpu_percent(interval=None)

def _gpu_metrics():
    """اطلاعات NVIDIA را از NVML می‌خواند؛ در نبود آن مقدار جعلی برنمی‌گرداند."""
    try:
        import pynvml
        pynvml.nvmlInit()
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(handle)
            if isinstance(name, bytes):
                name = name.decode("utf-8", errors="replace")
            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
            memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
            try:
                temperature = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
            except Exception:
                temperature = None
            return {
                "available": True, "name": name, "percent": float(util.gpu),
                "memory_used_mb": round(memory.used / 1024**2, 1),
                "memory_total_mb": round(memory.total / 1024**2, 1),
                "temperature_c": temperature,
            }
        finally:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
    except Exception:
        return {"available": False, "name": None, "percent": None,
                "memory_used_mb": None, "memory_total_mb": None, "temperature_c": None}


@router.get("/metrics")
def system_metrics():
    cpu = psutil.cpu_percent(interval=None)
    memory = psutil.virtual_memory()
    boot = psutil.boot_time()
    uptime = max(0, int(time.time() - boot))
    gpu = _gpu_metrics()
    processor = platform.processor() or platform.machine() or "نامشخص"
    gpu_text = gpu["name"] if gpu["available"] else "در دسترس نیست یا پشتیبانی نمی‌شود"
    gpu_memory = (f'{gpu["memory_used_mb"]:.0f} / {gpu["memory_total_mb"]:.0f} MB'
                  if gpu["available"] else "—")
    info = {
        "پردازنده": processor,
        "هسته‌های فیزیکی / منطقی": f"{psutil.cpu_count(logical=False) or '—'} / {psutil.cpu_count(logical=True) or '—'}",
        "حافظه RAM": f"{memory.used / 1024**3:.1f} / {memory.total / 1024**3:.1f} GB",
        "سیستم‌عامل": f"{platform.system()} {platform.release()}",
        "پردازنده گرافیکی": gpu_text,
        "حافظه GPU": gpu_memory,
        "زمان روشن بودن سیستم": str(timedelta(seconds=uptime)),
    }
    return {
        "cpu_percent": cpu, "ram_percent": float(memory.percent),
        "gpu_percent": gpu["percent"], "gpu_available": gpu["available"],
        "gpu_temperature_c": gpu["temperature_c"], "uptime_seconds": uptime, "info": info,
    }
