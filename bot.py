import os
import sys
import requests
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding='utf-8')

BALE_TOKEN = os.getenv("BALE_TOKEN")
BALE_CHAT_ID = os.getenv("BALE_CHAT_ID")
BALE_URL = f"https://tapi.bale.ai/bot{BALE_TOKEN}/sendMessage"

SYMBOLS = ['EURUSD=X', 'GBPUSD=X', 'USDJPY=X', 'AUDUSD=X', 'USDCAD=X']
TIMEFRAME = "1h"

def send_bale(text):
    if not BALE_TOKEN or not BALE_CHAT_ID: return
    try:
        requests.post(BALE_URL, json={"chat_id": BALE_CHAT_ID, "text": text}, timeout=15)
    except Exception as e:
        print("Bale Error:", e)

def calculate_indicators(df):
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
    print(f"[{now}] شروع اسکن بازار فارکس...")
    
    signals = []
    
    for symbol in SYMBOLS:
        try:
            df = yf.download(symbol, interval=TIMEFRAME, period="1mo", progress=False)
            if df.empty or len(df) < 50:
                continue
                
            df = calculate_indicators(df)
            last = df.iloc[-1]
            prev = df.iloc[-2]
            
            is_buy = (prev['EMA20'] <= prev['EMA50']) and (last['EMA20'] > last['EMA50']) and (50 <= last['RSI'] <= 70)
            is_sell = (prev['EMA20'] >= prev['EMA50']) and (last['EMA20'] < last['EMA50']) and (30 <= last['RSI'] <= 50)
            
            if is_buy or is_sell:
                entry = float(last['Close'])
                atr = float(last['ATR'])
                
                if is_buy:
                    sl = entry - (1.5 * atr)
                    tp = entry + (3.0 * atr)
                    sig_type = "🟢 خرید (BUY)"
                else:
                    sl = entry + (1.5 * atr)
                    tp = entry - (3.0 * atr)
                    sig_type = "🔴 فروش (SELL)"
                    
                dec = 2 if "JPY" in symbol else 4
                
                signals.append({
                    "symbol": symbol.replace("=X", ""),
                    "type": sig_type,
                    "entry": entry,
                    "sl": sl,
                    "tp": tp,
                    "rsi": float(last['RSI']),
                    "dec": dec
                })
                print(f"✅ سیگنال {sig_type} برای {symbol}")
                
        except Exception as e:
            print(f"خطا در {symbol}: {e}")

    if not signals:
        print("سیگنالی یافت نشد.")
        return

    msg = f"🚀 سیگنال‌های بازار فارکس (تایم‌فریم ۱ ساعته)\n🕒 زمان: {now}\n"
    msg += "━━━━━━━━━━━━━━━━━━\n"
    
    for sig in signals:
        d = sig["dec"]
        msg += (
            f"\n💱 جفت‌ارز: {sig['symbol']}\n"
            f"📊 نوع سیگنال: {sig['type']}\n"
            f"💰 قیمت ورود: {sig['entry']:.{d}f}\n"
            f"🛑 حد ضرر: {sig['sl']:.{d}f}\n"
            f"🎯 حد سود: {sig['tp']:.{d}f}\n"
            f"📈 RSI: {sig['rsi']:.1f}\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )
        
    send_bale(msg)
    print("گزارش به بله ارسال شد.")

if __name__ == "__main__":
    main()
