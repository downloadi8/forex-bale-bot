import os
import sys
import requests
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo

# ایمپورت کردن تنظیمات از فایل config.py
import config

sys.stdout.reconfigure(encoding='utf-8')

# ==========================================
# تنظیمات بله
# ==========================================
BALE_URL = f"https://tapi.bale.ai/bot{config.BALE_TOKEN}/sendMessage"

# ==========================================
# لیست دارایی‌ها (فارکس، طلا، نفت)
# ==========================================
SYMBOLS = {
    'EURUSD=X': 'یورو / دلار',
    'GBPUSD=X': 'پوند / دلار',
    'USDJPY=X': 'دلار / ین',
    'AUDUSD=X': 'دلار استرالیا / دلار',
    'USDCAD=X': 'دلار آمریکا / دلار کانادا',
    'GC=F': 'طلا (Gold)',
    'CL=F': 'نفت خام (Crude Oil)'
}

def send_bale(text):
    print("\n--- شروع ارسال به بله ---")
    if not config.BALE_TOKEN or not config.BALE_CHAT_ID:
        print("❌ خطا: توکن یا چت آیدی بله در Secrets تنظیم نشده است.")
        return
    try:
        response = requests.post(BALE_URL, json={"chat_id": config.BALE_CHAT_ID, "text": text}, timeout=15)
        print(f"✅ پاسخ سرور بله: کد {response.status_code}")
        if response.status_code != 200:
            print(f"❌ متن خطای بله: {response.text}")
        else:
            print("پیام با موفقیت تحویل بله داده شد.")
    except Exception as e:
        print(f"❌ خطای شبکه: {e}")

def calculate_ema(series, period):
    return series.ewm(span=period, adjust=False).mean()

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def get_trend_status(df):
    """تحلیل روند بر اساس EMA20, EMA50 و RSI"""
    if df.empty or len(df) < 50:
        return "⚪", 0 # خنثی

    close = df['Close']
    ema20 = calculate_ema(close, 20).iloc[-1]
    ema50 = calculate_ema(close, 50).iloc[-1]
    rsi = calculate_rsi(close).iloc[-1]
    current_price = close.iloc[-1]

    # شرط صعودی: قیمت بالای EMA20، EMA20 بالای EMA50 و RSI بالای 50
    if current_price > ema20 and ema20 > ema50 and rsi > 50:
        return "🟢", 1
    # شرط نزولی: قیمت زیر EMA20، EMA20 زیر EMA50 و RSI زیر 50
    elif current_price < ema20 and ema20 < ema50 and rsi < 50:
        return "🔴", -1
    else:
        return "🟡", 0 # رنج یا نامشخص

def analyze_symbol(symbol, name):
    try:
        # دریافت داده‌ها برای تایم‌فریم‌های مختلف
        df_1h = yf.download(symbol, interval="1h", period="3mo", progress=False)
        df_5m = yf.download(symbol, interval="5m", period="1mo", progress=False)
        
        if df_1h.empty or df_5m.empty: return None

        # اصلاح MultiIndex
        if isinstance(df_1h.columns, pd.MultiIndex): df_1h.columns = df_1h.columns.get_level_values(0)
        if isinstance(df_5m.columns, pd.MultiIndex): df_5m.columns = df_5m.columns.get_level_values(0)

        # تبدیل تایم‌فریم‌ها
        df_4h = df_1h.resample('4h').agg({'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'}).dropna()
        df_15m = df_5m.resample('15min').agg({'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'}).dropna()
        df_1d = df_1h.resample('1D').agg({'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'}).dropna()

        # تحلیل روند هر تایم‌فریم
        tf_1d_icon, tf_1d_val = get_trend_status(df_1d)
        tf_4h_icon, tf_4h_val = get_trend_status(df_4h)
        tf_1h_icon, tf_1h_val = get_trend_status(df_1h)
        tf_15m_icon, tf_15m_val = get_trend_status(df_15m)
        tf_5m_icon, tf_5m_val = get_trend_status(df_5m)

        # محاسبه همسویی کل
        total_val = tf_1d_val + tf_4h_val + tf_1h_val + tf_15m_val + tf_5m_val
        current_price = float(df_5m['Close'].iloc[-1])

        # محاسبه ATR برای حد ضرر در تایم ۱ ساعته
        high_low = df_1h['High'] - df_1h['Low']
        high_close = np.abs(df_1h['High'] - df_1h['Close'].shift())
        low_close = np.abs(df_1h['Low'] - df_1h['Close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        true_range = np.max(ranges, axis=1)
        atr = true_range.rolling(14).mean().iloc[-1]

        # تعیین سیگنال (شرایط جدید: حداقل ۳ تایم‌فریم هم‌جهت)
        signal_type = ""
        entry, sl, tp = 0, 0, 0
        
        if total_val >= 3:
            signal_type = "🚀 خرید (BUY)"
            entry = current_price
            sl = entry - (1.5 * atr)
            tp = entry + (3.0 * atr)
        elif total_val <= -3:
            signal_type = "🩸 فروش (SELL)"
            entry = current_price
            sl = entry + (1.5 * atr)
            tp = entry - (3.0 * atr)
        else:
            signal_type = "⚖️ بازار رنج / بدون سیگنال"

        # تعیین تعداد اعشار
        dec = 2 if ("JPY" in symbol or symbol in ['GC=F', 'CL=F']) else 4

        return {
            "name": name,
            "symbol": symbol.replace("=X", "").replace("=F", ""),
            "icons": f"1D:{tf_1d_icon} 4H:{tf_4h_icon} 1H:{tf_1h_icon} 15m:{tf_15m_icon} 5m:{tf_5m_icon}",
            "signal": signal_type,
            "entry": entry,
            "sl": sl,
            "tp": tp,
            "dec": dec,
            "is_signal": abs(total_val) >= 3,
            "is_super_strong": abs(total_val) == 5
        }
    except Exception as e:
        print(f"❌ خطا در {symbol}: {e}")
        return None

def main():
    now = datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y/%m/%d - %H:%M")
    print(f"[{now}] شروع اسکن Top-Down (چند تایم‌فریمی)...")
    
    results = []
    signals = []

    for symbol, name in SYMBOLS.items():
        print(f"بررسی {name}...")
        res = analyze_symbol(symbol, name)
        if res:
            results.append(res)
            if res["is_signal"]:
                signals.append(res)

    if not results:
        send_bale("❌ خطا در دریافت داده‌ها از بازار.")
        return

    # ساخت پیام
    msg = f"🌐 رادار چند تایم‌فریمی بازار (Top-Down)\n🕒 زمان: {now}\n"
    msg += "━━━━━━━━━━━━━━━━━━\n"

    # بخش اول: سیگنال‌ها
    if signals:
        msg += "🔥 **سیگنال‌های معاملاتی:**\n\n"
        for sig in signals:
            d = sig["dec"]
            super_tag = " ⭐(فوق‌قوی ۵ از ۵)" if sig["is_super_strong"] else ""
            msg += (
                f"💎 {sig['name']} ({sig['symbol']}){super_tag}\n"
                f"وضعیت: {sig['icons']}\n"
                f"سیگنال: {sig['signal']}\n"
                f"💰 ورود: {sig['entry']:.{d}f}\n"
                f"🛑 حد ضرر: {sig['sl']:.{d}f}\n"
                f"🎯 حد سود: {sig['tp']:.{d}f}\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )
    
    # بخش دوم: گزارش کلی بازار (برای آن‌هایی که سیگنال ندارند)
    msg += "\n📊 **سایر دارایی‌ها (بدون سیگنال):**\n"
    msg += "*(1D | 4H | 1H | 15m | 5m)*\n\n"
    
    for sig in results:
        if not sig["is_signal"]:
            msg += (
                f"🔹 {sig['name']} ({sig['symbol']})\n"
                f"وضعیت: {sig['icons']}\n"
                f"تحلیل: {sig['signal']}\n\n"
            )

    msg += "━━━━━━━━━━━━━━━━━━\n"
    msg += "🟢=صعودی | 🔴=نزولی | 🟡=رنج/خنثی"

    send_bale(msg)
    print("گزارش به بله ارسال شد.")

if __name__ == "__main__":
    main()
