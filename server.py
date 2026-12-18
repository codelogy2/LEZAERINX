"""اجرای سرور محلی GoldDesign و باز کردن رابط در مرورگر."""

from pathlib import Path
import sys
import threading
import time
import webbrowser

ROOT = Path(__file__).resolve().parent
BACKEND_SRC = ROOT / "backend" / "src"

# برای اجرای مستقیم server.py نیازی به نصب editable یا تنظیم PYTHONPATH نیست.
sys.path.insert(0, str(BACKEND_SRC))


def open_browser():
    time.sleep(1.2)
    webbrowser.open("http://127.0.0.1:8000")


if __name__ == "__main__":
    import uvicorn

    threading.Thread(target=open_browser, daemon=True).start()
    print("GoldDesign is starting at http://127.0.0.1:8000")
    print("API documentation: http://127.0.0.1:8000/docs")
    print("Press CTRL+C to stop the server.")
    uvicorn.run("golddesign.api.app:app", host="127.0.0.1", port=8000, reload=False)
