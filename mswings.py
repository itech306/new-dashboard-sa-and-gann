"""Mswings: Mswing Homma (sakatas homma) har stock ke liye, group-level table index.html banata hai.

Input : history (date, symbol, close, prev_close, turnover ...) update.py se, sector_map.csv, listing_dates.csv
Output: mswings_data.json  ->  [ {meta}, [sym, industry, subgroup, dm, w0, w1, w2, w3, d1, wk, ipo, liq], ... ]  (ek line = ek record)

  Mswing = (C - C[20 ago]) * 100 / C[20 ago] / 20  +  (C - C[50 ago]) * 100 / C[50 ago] / 50
  dm = daily candles par Mswing, w0 = weekly candles par (chalta hua hafta bhi, latest close par)
  w1, w2, w3 = same weekly Mswing 1, 2, 3 weekly candle pehle
  d1 = 1 din ka % change, wk = 1 week ka % change (weekly candle vs pichli weekly candle)
  ipo = 1 agar stock last IPO_DAYS din me list hua
  liq = 1 agar liquidity filter pass (aaj ka Close*Volume > 10 cr YA 20-din avg > 20 cr)

Group ke % / average columns page (index.html) me bante hain, taaki thresholds wahin badal sako.
"""
import datetime as dt
import json

import numpy as np
import pandas as pd

import screeners

IPO_DAYS = 365
# Chartink ke {cash} jaisa universe: koi liquidity filter nahi. Chaho to yahan lagao (0 = off).
MIN_PRICE = 0
MIN_TURNOVER_CR = 0          # 20-din ka avg turnover (crore)
# True  = IPO group ke liye: 50-candle wala hissa listing-din ke close se nikalta hai (20 candle to chahiye hi).
#         Purane stocks par koi fark nahi padta (unke paas 50 candle hote hain).
# False = Chartink jaisa: 20/50 candle nahi hain to Mswing nahi banta, naye IPO ke weekly columns khaali rehte hain
#         (weekly Mswing ko 50 weekly candle chahiye = lagbhag 1 saal).
IPO_RELAX = True
# Liquidity flag (Chartink {cash} filter, "passes any 1 of"):
#   (1) aaj ka Close x Volume / 1 crore > LIQ_DAY_CR        (Daily Min(1, Close*Volume) / 10000000 > 10)
#   (2) 20-din ka SMA(Volume x Close) > LIQ_AVG20_CR crore  (Daily Sma(Volume*Close, 20) > 200000000)
# Stock rows me 'liq' (1/0) save hota hai; page par ON/OFF toggle se filter lagta hai.
LIQ_DAY_CR = 10
LIQ_AVG20_CR = 20


def _mswing(c: pd.DataFrame, relax: bool) -> pd.DataFrame:
    b20, b50 = c.shift(20), c.shift(50)
    if relax:
        first = pd.DataFrame(np.tile(c.bfill().iloc[0].values, (len(c), 1)), index=c.index, columns=c.columns)
        b50 = b50.fillna(first.where(b20.notna()))
    return (c - b20) * 100 / b20 / 20 + (c - b50) * 100 / b50 / 50


def _num(v, nd=2):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def run(hist: pd.DataFrame, sector_csv: str, out_path: str, listing_csv: str = None):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("close", "prev_close", "turnover", "volume")}
    close, prev, turn, vol = P["close"], P["prev_close"], P["turnover"], P["volume"]
    # split / bonus adjustment (screeners.py / gann.py jaisi)
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    aC = close * factor
    dates = list(aC.index)
    latest = dates[-1]

    # weekly candles: har ISO week ka aakhri close (chalte hafte ka candle latest close par band hota hai)
    iso = pd.to_datetime(pd.Series(dates, index=aC.index)).dt.isocalendar()
    wkey = (iso["year"] * 100 + iso["week"]).values
    wC = aC.groupby(wkey, sort=True).last()

    dm = _mswing(aC, IPO_RELAX)
    wm = _mswing(wC, IPO_RELAX)
    d1 = aC.pct_change(fill_method=None) * 100
    wk = wC.pct_change(fill_method=None) * 100
    t20 = (close * 0 + turn).rolling(20, min_periods=20).mean() / 1e7     # turnover crore

    # liquidity: raw (unadjusted) Close x Volume, jaise Chartink
    cv = close * vol
    liq_day = cv.iloc[-1] / 1e7 > LIQ_DAY_CR
    liq_avg = cv.rolling(20, min_periods=20).mean().iloc[-1] / 1e7 > LIQ_AVG20_CR
    liq = (liq_day | liq_avg)

    sectors = screeners.load_sectors(sector_csv)
    listing = screeners.load_listing(listing_csv)
    first_seen = hist.groupby("symbol")["date"].min()
    early = (dt.date.fromisoformat(dates[0]) + dt.timedelta(days=10)).isoformat()
    ipo_from = (dt.date.fromisoformat(latest) - dt.timedelta(days=IPO_DAYS)).isoformat()

    rows = []
    for s in aC.columns:
        sec = sectors.get(s.upper())
        if not sec or not sec[0]:
            continue                                   # sector_map.csv me nahi hai
        if pd.isna(aC.at[latest, s]):
            continue                                   # latest din trade nahi hua
        if MIN_PRICE and aC.at[latest, s] <= MIN_PRICE:
            continue
        if MIN_TURNOVER_CR and not (t20.at[latest, s] > MIN_TURNOVER_CR):
            continue
        ind, sub, ld = (list(sec) + ["", "", ""])[:3]
        ld = ld or listing.get(s.upper(), "")
        if not ld and s in first_seen.index and first_seen[s] > early:
            ld = first_seen[s]
        ipo = 1 if ld and ld >= ipo_from else 0
        wv = [wm[s].iloc[-1 - k] if len(wm) > k else np.nan for k in range(4)]
        rows.append([s, ind, sub, _num(dm.at[latest, s]), *[_num(x) for x in wv],
                     _num(d1.at[latest, s]), _num(wk[s].iloc[-1]), ipo, int(bool(liq.get(s, False)))])
    rows.sort(key=lambda r: (r[1], r[2], r[0]))
    meta = {"asof": latest, "ipo_days": IPO_DAYS, "ipo_relax": IPO_RELAX, "liq_day_cr": LIQ_DAY_CR, "liq_avg20_cr": LIQ_AVG20_CR, "n": len(rows)}
    with open(out_path, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, separators=(",", ":")) for x in [meta] + rows) + "\n]\n")
    print(f"mswings_data.json: {len(rows)} stocks, {sum(r[10] for r in rows)} IPO, {sum(r[11] for r in rows)} liquid")
    return rows
