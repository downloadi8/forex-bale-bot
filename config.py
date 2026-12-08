import os

# استفاده از strip برای پاک کردن هرگونه فاصله یا Enter نامرئی از سکرت‌های گیت‌هاب
BALE_TOKEN   = os.getenv("BALE_TOKEN", "").strip()
BALE_CHAT_ID = os.getenv("BALE_CHAT_ID", "").strip()
