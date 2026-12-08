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
# تنظیمات بله (از config خوانده می‌شود)
# ==========================================
BALE_URL = f"https://tapi.bale.ai/bot{config.BALE_TOKEN}/sendMessage"

# ==========================================
# تنظیمات اسکن
# ==========================================
SYMBOLS = ['EURUSD=X', 'GBPUSD=X', 'USDJPY=X', 'AUDUSD=X', 'USDCAD=X']
TIMEFRAME_ENTRY = "1h" # تایم‌فریم ورود
TIMEFRAME_TREND = "4h" # تایم‌فریم تایید روند

def send_bale(text):
    print("\n--- شروع ارسال به بله ---")
    if not config.BALE_TOKEN or not config.BALE_CHAT_ID:
        print("❌ خطا: توکن یا چت آیدی بله در Secrets تنظیم نشده است.")
        return
        
    try:
        response = requests.post(
            BALE_URL, 
            json={"chat_id": config.BALE_CHAT_ID, "text": text}, 
            timeout=15
        )
        print(f"✅ پاسخ سرور بله: کد {response.status_code}")
        if response.status_code != 200:
            print(f"❌ متن خطای بله: {response.text}")
        else:
            print("پیام با موفقیت تحویل بله داده شد.")
    except Exception as e:
        print(f"❌ خطای شبکه در ارسال به بله: {e}")

def calculate_indicators(df):
    # حل مشکل MultiIndex در yfinance
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df['EMA20'] = df['Close'].ewm(span=20, adjust=False).mean()
    df['EMA50'] = df['Close'].ewm(span=50, adjust=False).mean()
    
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    
    high_low = df['High'] - df['Low']
    high_close = np.abs(df['High'] - df['Close'].shift())
    low_close = np.abs(df['Low'] - df['Close'].shift())
    ranges = pd.concat([high_low, high_close, low_close], axis=1)
    true_range = np.max(ranges, axis=1)
    df['ATR'] = true_range.rolling(14).mean()
    
    return df

def main():
    now = datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y/%m/%d - %H:%M")
    print(f"[{now}] شروع اسکن چند تایم‌فریمی بازار فارکس...")
    
    signals = []
    
    for symbol in SYMBOLS:
        try:
            # دریافت داده‌های ۱ ساعته (برای ۳ ماه اخیر تا داده کافی برای ۴ ساعته داشته باشیم)
            df_1h = yf.download(symbol, interval="1h", period="3mo", progress=False)
            if df_1h.empty or len(df_1h) < 50:
                continue
                
            if isinstance(df_1h.columns, pd.MultiIndex):
                df_1h.columns = df_1h.columns.get_level_values(0)
                
            # تبدیل داده‌های ۱ ساعته به ۴ ساعته (Resample)
            df_4h = df_1h.resample('4h').agg({
                'Open': 'first',
                'High': 'max',
                'Low': 'min',
                'Close': 'last',
                'Volume': 'sum'
            }).dropna()

            if len(df_4h) < 50:
                continue

            # محاسبه اندیکاتورها
            df_1h = calculate_indicators(df_1h)
            df_4h['EMA50'] = df_4h['Close'].ewm(span=50, adjust=False).mean()

            last_1h = df_1h.iloc[-1]
            prev_1h = df_1h.iloc[-2]
            
            last_4h_close = float(df_4h['Close'].iloc[-1])
            last_4h_ema50 = float(df_4h['EMA50'].iloc[-1])
            
            # تبدیل صریح به عدد
            last_close = float(last_1h['Close'])
            last_ema20 = float(last_1h['EMA20'])
            last_ema50 = float(last_1h['EMA50'])
            last_rsi = float(last_1h['RSI'])
            last_atr = float(last_1h['ATR'])
            
            prev_ema20 = float(prev_1h['EMA20'])
            prev_ema50 = float(prev_1h['EMA50'])
            
            # 🛠️ فیلتر تایم ۴ ساعته (Multi-Timeframe Filter)
            is_trend_up = last_4h_close > last_4h_ema50
            is_trend_down = last_4h_close < last_4h_ema50

            # سیگنال خرید فقط اگر روند ۴ ساعته صعودی باشد
            is_buy = is_trend_up and (prev_ema20 <= prev_ema50) and (last_ema20 > last_ema50) and (50 <= last_rsi <= 70)
            
            # سیگنال فروش فقط اگر روند ۴ ساعته نزولی باشد
            is_sell = is_trend_down and (prev_ema20 >= prev_ema50) and (last_ema20 < last_ema50) and (30 <= last_rsi <= 50)
            
            if is_buy or is_sell:
                if is_buy:
                    sl = last_close - (1.5 * last_atr)
                    tp = last_close + (3.0 * last_atr)
                    sig_type = "🟢 خرید (BUY)"
                    trend_status = "صعودی (بالای EMA50)"
                else:
                    sl = last_close + (1.5 * last_atr)
                    tp = last_close - (3.0 * last_atr)
                    sig_type = "🔴 فروش (SELL)"
                    trend_status = "نزولی (زیر EMA50)"
                    
                dec = 2 if "JPY" in symbol else 4
                
                signals.append({
                    "symbol": symbol.replace("=X", ""),
                    "type": sig_type,
                    "trend": trend_status,
                    "entry": last_close,
                    "sl": sl,
                    "tp": tp,
                    "rsi": last_rsi,
                    "dec": dec
                })
                print(f"✅ سیگنال {sig_type} برای {symbol} (تایید روند ۴ ساعته)")
            else:
                print(f"ℹ️ بدون سیگنال: {symbol} | RSI: {last_rsi:.1f} | روند 4H: {'صعودی' if is_trend_up else 'نزولی'}")
                
        except Exception as e:
            print(f"❌ خطا در {symbol}: {e}")

    if not signals:
        print("سیگنالی یافت نشد.")
        test_msg = f"🔍 اسکن چند تایم‌فریمی انجام شد.\n🕒 زمان: {now}\n\nدر این لحظه هیچ سیگنال معتبری با تایید روند ۴ ساعته یافت نشد."
        send_bale(test_msg)
        return

    msg = f"🚀 سیگنال‌های حرفه‌ای فارکس (MTF)\n🕒 زمان: {now}\n"
    msg += "━━━━━━━━━━━━━━━━━━\n"
    
    for sig in signals:
        d = sig["dec"]
        msg += (
            f"\n💱 جفت‌ارز: {sig['symbol']}\n"
            f"📊 نوع سیگنال: {sig['type']}\n"
            f"📈 روند ۴ ساعته: {sig['trend']}\n"
            f"💰 قیمت ورود: {sig['entry']:.{d}f}\n"
            f"🛑 حد ضرر: {sig['sl']:.{d}f}\n"
            f"🎯 حد سود: {sig['tp']:.{d}f}\n"
            f"📊 RSI (1H): {sig['rsi']:.1f}\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )
        
    send_bale(msg)
    print("پایان اجرای ربات.")

if __name__ == "__main__":
    main()
