"""Watchlist Rank (Stockbee / Bonde style) -> watchlist_data.json

Bonde ka formula (1M / 3M / 6M momentum):
    m1 = c / avg(c, 25)    m3 = c / avg(c, 66)    m6 = c / avg(c, 126)
Har list me top 25-30, phir tightness se chhanto.

Tightness = TTT (Pine "TTT - 3 Day Avg Body %"): pichle 3 poore hue din ke candle body % ka average,
    body% = |close - open| / open * 100
Pine me [1] (aaj ka chalta bar chhod ke) lagta hai. Yaha EOD file me aaj ka bar bhi poora ho chuka hota hai,
isliye "last 3 completed days" = aakhri 3 bars. Kal subah Pine ka TTT yehi value dikhayega.

Input : history (update.py wali: date, symbol, open, high, low, close, prev_close, volume), sector_map.csv
Output: watchlist_data.json
  { asof, n, stocks: [ {s, ind, c, m1, m3, m6, b:[b1,b2,b3], ba, e50, t}, ... ] }
    m1/m3/m6 = (ratio - 1) * 100  (% me, c / avg(c, N) - 1)
    b        = pichle 3 din ka body % (purana -> naya)
    ba       = pichle 50 din ka avg body % (contraction check ke liye)
    e50      = 1 agar adjusted close > 50 EMA
    t        = 20-din avg turnover (crore)
Universe: 10-din avg turnover > LIQ_CR crore aur close > MIN_PRICE (MR20 universe jaisa). Ranking page par hoti hai.
"""
import json
import os

import numpy as np
import pandas as pd

LIQ_CR = 10
MIN_PRICE = 10
BODY_AVG_DAYS = 50
PERIODS = {"m1": 25, "m3": 66, "m6": 126}


def _industry(path):
    try:
        df = pd.read_csv(path, encoding="utf-8-sig")
        sym, ind = df.columns[0], df.columns[1]
        return {str(a).strip().upper(): str(b).strip() for a, b in zip(df[sym], df[ind])}
    except Exception:  # noqa: BLE001
        return {}


def run(hist, sector_csv, out_path):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("open", "close", "prev_close", "volume")}
    close, opn, prev, vol = P["close"], P["open"], P["prev_close"], P["volume"]
    ratio = (prev / close.shift(1)).fillna(1.0)                    # split / bonus adjust (baaki modules jaisa)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    adj_c, adj_o = close * factor, opn * factor
    dates = list(adj_c.index)
    if len(dates) < 130:
        print("::warning::watchlist_data.json ke liye history kam hai (126+ din chahiye)")
        return None

    turn = vol * close
    liq = (turn.rolling(10, min_periods=10).mean() / 1e7 > LIQ_CR) & (close > MIN_PRICE)
    body = (adj_c - adj_o).abs() / adj_o * 100
    ema50 = adj_c.ewm(span=50, adjust=False, min_periods=50).mean()
    mom = {k: (adj_c / adj_c.rolling(n, min_periods=n).mean() - 1) * 100 for k, n in PERIODS.items()}
    ba = body.rolling(BODY_AVG_DAYS, min_periods=BODY_AVG_DAYS).mean()
    t20 = turn.rolling(20, min_periods=10).mean() / 1e7

    last = dates[-1]
    ind = _industry(sector_csv)
    stocks = []
    for s in adj_c.columns:
        if not bool(liq.at[last, s]):
            continue
        b3 = body[s].iloc[-3:].tolist()
        m = [mom[k][s].iloc[-1] for k in PERIODS]
        if any(pd.isna(x) for x in b3) or all(pd.isna(x) for x in m):
            continue
        stocks.append({
            "s": s, "ind": ind.get(s.upper(), ""),
            "c": round(float(adj_c[s].iloc[-1]), 2),
            "m1": None if pd.isna(m[0]) else round(float(m[0]), 2),
            "m3": None if pd.isna(m[1]) else round(float(m[1]), 2),
            "m6": None if pd.isna(m[2]) else round(float(m[2]), 2),
            "b": [round(float(x), 2) for x in b3],
            "ba": None if pd.isna(ba[s].iloc[-1]) else round(float(ba[s].iloc[-1]), 2),
            "e50": int(bool(adj_c[s].iloc[-1] > ema50[s].iloc[-1])) if not pd.isna(ema50[s].iloc[-1]) else 0,
            "t": None if pd.isna(t20[s].iloc[-1]) else round(float(t20[s].iloc[-1]), 1),
        })
    out = {"asof": str(last), "n": len(stocks), "stocks": stocks}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"watchlist_data.json: {len(stocks)} stocks, asof {last}")
    return out
