"""Application configuration loaded from .env / environment variables."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default

def _ids(name: str) -> set[int]:
    result = set()
    for item in os.getenv(name, "").replace(";", ",").split(","):
        item = item.strip()
        if item:
            try:
                result.add(int(item))
            except ValueError:
                raise ValueError(f"{name}: ожидаются Telegram ID, разделённые запятыми")
    return result

CUSTOMER_BOT_TOKEN = os.getenv("CUSTOMER_BOT_TOKEN", "").strip()
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN", "").strip()
ADMIN_IDS = _ids("ADMIN_IDS")
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(ROOT / "data" / "shop.db"))).expanduser()
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(ROOT / "uploads"))).expanduser()
CURRENCY = os.getenv("CURRENCY", "RUB").upper()
CURRENCY_LABEL = os.getenv("CURRENCY_LABEL", "₽")
DELIVERY_PRICE = _int("DELIVERY_PRICE", 450)
PICKUP_ADDRESS = os.getenv("PICKUP_ADDRESS", "Укажите адрес самовывоза")
PICKUP_HOURS = os.getenv("PICKUP_HOURS", "Ежедневно, время уточняется")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "")
SHOP_NAME = os.getenv("SHOP_NAME", "Магазин")
PAGE_SIZE = max(1, min(50, _int("PAGE_SIZE", 20)))
MAX_CART_QUANTITY = max(1, _int("MAX_CART_QUANTITY", 999999))
ORDER_EMAIL_TO = os.getenv("ORDER_EMAIL_TO", "").strip()
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER).strip()
YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY", "").strip()
PAYMENT_RETURN_URL = os.getenv("PAYMENT_RETURN_URL", "https://t.me/").strip()
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

def validate(bot: str) -> None:
    """Validate settings required by the selected bot process."""
    if bot not in {"customer", "admin"}:
        raise ValueError("bot должен быть 'customer' или 'admin'")

    missing = []
    if bot == "customer" and not CUSTOMER_BOT_TOKEN:
        missing.append("CUSTOMER_BOT_TOKEN")
    if bot == "admin" and not ADMIN_BOT_TOKEN:
        missing.append("ADMIN_BOT_TOKEN")
    if not ADMIN_IDS:
        missing.append("ADMIN_IDS")
    if missing:
        raise RuntimeError("Не заполнены обязательные параметры .env: " + ", ".join(missing))

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
