# flips_bot_dark_rsi_fixed.py
# Wymagania: pip install yfinance pandas numpy python-telegram-bot==13.15 APScheduler pytz matplotlib

import yfinance as yf
import pandas as pd
import numpy as np
from telegram import Update, Bot
from telegram.ext import Updater, CommandHandler, CallbackContext
from apscheduler.schedulers.background import BackgroundScheduler
import pytz
import json
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io

# ===== TELEGRAM =====
TOKEN = "8255733959:AAHvRKseKvxO8YzV6YJQqTtbHGiTdYN28KQ"
CHAT_ID = 7382335576
bot = Bot(token=TOKEN)

# ===== PLIK DO ZAPISU POZYCJI =====
POSITION_FILE = "position.json"

def save_position(position):
    with open(POSITION_FILE, 'w') as f:
        json.dump(position, f, default=str)

def load_position():
    if os.path.exists(POSITION_FILE):
        with open(POSITION_FILE, 'r') as f:
            try:
                return json.load(f)
            except:
                return {"BTC": {}, "NASDAQ 100": {}, "EUR/USD": {}}
    return {"BTC": {}, "NASDAQ 100": {}, "EUR/USD": {}}

# ===== FUNKCJE =====
def compute_indicators(df):
    df['EMA20'] = df['Close'].ewm(span=20, adjust=False).mean()
    df['EMA50'] = df['Close'].ewm(span=50, adjust=False).mean()
    df['VWAP'] = (df['Close'] * df['Volume']).cumsum() / df['Volume'].cumsum()
    tr = pd.concat([df['High']-df['Low'],
                    (df['High']-df['Close'].shift(1)).abs(),
                    (df['Low']-df['Close'].shift(1)).abs()], axis=1).max(axis=1)
    df['ATR14'] = tr.ewm(span=14, adjust=False).mean()
    delta = df['Close'].diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.rolling(14).mean()
    avg_loss = loss.rolling(14).mean()
    rs = avg_gain / avg_loss
    df['RSI14'] = 100 - (100 / (1 + rs))
    return df

position = load_position()

# ===== WYKRESY Z REALISTIC WIN RATIO =====
def plot_chart(df, name):
    plt.style.use('dark_background')
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12,8), gridspec_kw={'height_ratios':[3,1]}, sharex=True)
    
    ax1.plot(df['Close'], label='Close', color='magenta', linewidth=1.5)
    ax1.plot(df['EMA20'], label='EMA20', color='pink', linestyle='--')
    ax1.plot(df['EMA50'], label='EMA50', color='hotpink', linestyle='-.')
    ax1.plot(df['VWAP'], label='VWAP', color='violet', linestyle=':')
    
    prev_long, prev_short = False, False
    trades = []

    for idx in df.index:
        row = df.loc[idx]
        close = float(row['Close'].iloc[0])
        ema20 = float(row['EMA20'].iloc[0])
        ema50 = float(row['EMA50'].iloc[0])
        vwap = float(row['VWAP'].iloc[0])
        rsi = float(row['RSI14'].iloc[0])
        atr = float(row['ATR14'].iloc[0])

        trend_up = ema20 > ema50
        trend_down = ema20 < ema50
        long_cond = trend_up and close <= vwap and rsi < 60
        short_cond = trend_down and close >= vwap and rsi > 40

        if long_cond and not prev_long:
            tp = close + 2*atr
            sl = close - atr
            ax1.scatter(idx, close, color='lime', s=60, marker='^')
            ax1.scatter(idx, tp, color='red', s=40, marker='v')
            ax1.scatter(idx, sl, color='orange', s=40, marker='v')
            trades.append({'type':'LONG','entry':close,'tp':tp,'sl':sl,'entry_time':idx})

        if short_cond and not prev_short:
            tp = close - 2*atr
            sl = close + atr
            ax1.scatter(idx, close, color='red', s=60, marker='v')
            ax1.scatter(idx, tp, color='lime', s=40, marker='^')
            ax1.scatter(idx, sl, color='orange', s=40, marker='^')
            trades.append({'type':'SHORT','entry':close,'tp':tp,'sl':sl,'entry_time':idx})

        prev_long = long_cond
        prev_short = short_cond

    # ===== REALISTIC WIN RATIO i PnL =====
    win_trades = 0
    net_pnl = 0

    for t in trades:
        df_after_entry = df.loc[df.index >= t['entry_time']]
        max_price = float(df_after_entry['High'].max())
        min_price = float(df_after_entry['Low'].min())

        pnl = 0
        if t['type']=='LONG':
            if max_price >= t['tp']:
                pnl = t['tp'] - t['entry']
                win_trades += 1
            elif min_price <= t['sl']:
                pnl = t['sl'] - t['entry']
        elif t['type']=='SHORT':
            if min_price <= t['tp']:
                pnl = t['entry'] - t['tp']
                win_trades += 1
            elif max_price >= t['sl']:
                pnl = t['entry'] - t['sl']

        net_pnl += pnl

    total_trades = len(trades)
    win_ratio = (win_trades / total_trades * 100) if total_trades>0 else 0

    ax1.text(0.98, 0.95, f"Win Ratio: {win_ratio:.1f}%\nNet PnL: {net_pnl:.4f}", 
             transform=ax1.transAxes, ha='right', va='top',
             bbox=dict(facecolor='black', alpha=0.5), color='white', fontsize=10)

    ax1.set_ylabel('Price', color='white')
    ax1.tick_params(colors='white')
    ax1.legend(loc='upper left', fontsize=8)
    ax1.grid(True, color='gray', linestyle='--', alpha=0.3)

    ax2.plot(df['RSI14'], label='RSI14', color='magenta', linewidth=1.5)
    ax2.axhline(70, color='pink', linestyle='--', alpha=0.5)
    ax2.axhline(30, color='pink', linestyle='--', alpha=0.5)
    ax2.set_ylabel('RSI', color='white')
    ax2.set_xlabel('Time', color='white')
    ax2.tick_params(colors='white')
    ax2.legend(loc='upper left', fontsize=8)
    ax2.grid(True, color='gray', linestyle='--', alpha=0.3)

    fig.suptitle(f'{name} - 15m chart with potential entries', color='white')
    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight')
    buf.seek(0)
    plt.close(fig)
    return buf

# ===== POWIADOMIENIA TP/SL =====
def notify_exit(name, pos, exit_price, exit_reason):
    pnl = (exit_price - pos['entry_price']) * (1 if pos['type']=='LONG' else -1)
    emoji = "🎯" if exit_reason == 'TP' else "⛔"
    text = (f"{emoji} **Pozycja zamknięta** {emoji}\n\n"
            f"{name} {pos['type']} {exit_reason}\n"
            f"• Entry: {pos['entry_price']:.4f}\n"
            f"• Exit: {exit_price:.4f}\n"
            f"• PnL: {pnl:.4f}\n"
            f"• RSI: {pos['RSI14']:.2f}, ATR: {pos['ATR14']:.4f}")
    bot.send_message(chat_id=CHAT_ID, text=text, parse_mode='Markdown')

# ===== CHECK TRADES =====
def check_trades():
    global position
    assets = {"BTC-USD":"BTC", "^NDX":"NASDAQ 100", "EURUSD=X":"EUR/USD"}
    for symbol,name in assets.items():
        df = yf.download(symbol, period="2d", interval="15m", progress=False, auto_adjust=True)
        if df is None or df.empty:
            continue
        df = compute_indicators(df)
        last = df.iloc[-1]

        close = float(last['Close'])
        ema20 = float(last['EMA20'])
        ema50 = float(last['EMA50'])
        vwap = float(last['VWAP'])
        atr = float(last['ATR14'])
        hi = float(last['High'])
        lo = float(last['Low'])
        rsi = float(last['RSI14'])

        trend_up = ema20 > ema50
        trend_down = ema20 < ema50

        long_cond = trend_up and close <= vwap and atr>0 and rsi<60
        short_cond = trend_down and close >= vwap and atr>0 and rsi>40

        if name not in position:
            position[name] = {}

        pos = position[name]

        if not pos and long_cond:
            stop = close - atr
            target = close + 2*atr
            position[name] = {'type':'LONG','entry_price':close,'stop':stop,'target':target,
                              'entry_time':str(last.name),'EMA20':ema20,'EMA50':ema50,'RSI14':rsi,'ATR14':atr}
            save_position(position)
        elif not pos and short_cond:
            stop = close + atr
            target = close - 2*atr
            position[name] = {'type':'SHORT','entry_price':close,'stop':stop,'target':target,
                              'entry_time':str(last.name),'EMA20':ema20,'EMA50':ema50,'RSI14':rsi,'ATR14':atr}
            save_position(position)
        elif pos:
            exit_price, exit_reason = None, None
            if pos['type']=='LONG':
                if hi >= pos['target']:
                    exit_price, exit_reason = pos['target'],'TP'
                elif lo <= pos['stop']:
                    exit_price, exit_reason = pos['stop'],'SL'
            elif pos['type']=='SHORT':
                if lo <= pos['target']:
                    exit_price, exit_reason = pos['target'],'TP'
                elif hi >= pos['stop']:
                    exit_price, exit_reason = pos['stop'],'SL'
            if exit_price is not None:
                notify_exit(name,pos,exit_price,exit_reason)
                position[name]={}
                save_position(position)

# ===== KOMENDY TELEGRAM =====
def start_command(update: Update, context: CallbackContext):
    opis = ("👋 **Witaj w FlipsRSI!**\n\n"
            "Bot monitoruje BTC, NASDAQ 100 i EUR/USD co 15 minut.\n"
            "Analizuje EMA20, EMA50, VWAP, ATR i RSI.\n"
            "Wysyła sygnały LONG/SHORT i monitoruje TP/SL.\n\n"
            "Dostępne komendy:\n"
            "/check – sprawdza, że bot jest aktywny\n"
            "/status – pokazuje aktualne pozycje i wskaźniki\n"
            "/charts – pokazuje potencjalne wejścia i wyjścia z Win Ratio i Net PnL")
    update.message.reply_text(opis, parse_mode="Markdown")

def check_command(update: Update, context: CallbackContext):
    update.message.reply_text("✅ Bot jest aktywny", parse_mode="Markdown")

def status_command(update: Update, context: CallbackContext):
    text = "📊 **Status aktywów:**\n\n"
    for name,pos in position.items():
        if pos:
            arrow = "📈" if pos['type']=='LONG' else "📉"
            text += (f"**{name} {arrow}**\n"
                     f"• Entry: {pos['entry_price']:.4f}\n"
                     f"• Stop: {pos['stop']:.4f}\n"
                     f"• Target: {pos['target']:.4f}\n"
                     f"• EMA20: {pos['EMA20']:.4f}, EMA50: {pos['EMA50']:.4f}\n"
                     f"• RSI: {pos['RSI14']:.2f}, ATR: {pos['ATR14']:.4f}\n\n")
        else:
            text += f"**{name}**\n• Brak aktywnej pozycji\n\n"
    update.message.reply_text(text, parse_mode="Markdown")

def charts_command(update: Update, context: CallbackContext):
    assets = {"BTC-USD":"BTC", "^NDX":"NASDAQ 100", "EURUSD=X":"EUR/USD"}
    for symbol,name in assets.items():
        df = yf.download(symbol, period="2d", interval="15m", progress=False, auto_adjust=True)
        df = compute_indicators(df)
        buf = plot_chart(df,name)
        update.message.reply_photo(photo=buf, caption=f"{name} - 15m chart with potential entries", parse_mode="Markdown")

# ===== URUCHOMIENIE BOTA =====
updater = Updater(TOKEN,use_context=True)
dispatcher = updater.dispatcher

dispatcher.add_handler(CommandHandler("start", start_command))
dispatcher.add_handler(CommandHandler("check", check_command))
dispatcher.add_handler(CommandHandler("status", status_command))
dispatcher.add_handler(CommandHandler("charts", charts_command))

scheduler = BackgroundScheduler()
scheduler.add_job(check_trades, 'interval', minutes=15, timezone=pytz.timezone('Europe/Warsaw'))
scheduler.start()

print("Bot uruchomiony. Możesz wysłać /start, /check, /status lub /charts na Telegramie.")
updater.start_polling()
updater.idle()
