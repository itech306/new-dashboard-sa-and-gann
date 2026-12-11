"""Watchlist Rank (Stockbee / Bonde style) -> watchlist_data.json  (date-wise, "Results as of" ke liye)

Bonde ka formula (1M / 3M / 6M momentum):
    m1 = c / avg(c, 25)    m3 = c / avg(c, 66)    m6 = c / avg(c, 126)
Har list me top 25-30, phir tightness se chhanto.

Tightness = TTT (Pine "TTT - 3 Day Avg Body %"): pichle 3 poore din ke candle body % ka average,
    body% = |close - open| / open * 100
Pine me [1] (aaj ka chalta bar chhod ke) lagta hai. Yaha EOD file me aaj ka bar bhi poora ho chuka hota hai,
isliye "last 3 completed days" = aakhri 3 bars. Kal subah Pine ka TTT yehi value dikhayega.

Input : history (update.py wali: date, symbol, open, high, low, close, prev_close, volume)
Output: watchlist_data.json  (har din ke liye alag snapshot, last DAYS trading din)
  { v:2, asof, topmax, dates:[...],
    days:{ "YYYY-MM-DD": { n: liquid stocks, q:[median TTT, bottom-quarter TTT],
                           s:[[sym, close, m1, m3, m6, r1, r3, r6, b1, b2, b3, ba, e50], ...] } } }
    m1/m3/m6 = (ratio - 1) * 100 (% me), r1/r3/r6 = poore liquid universe me rank (1 = sabse strong)
    b1..b3   = pichle 3 din ka body % (purana -> naya), ba = 50-din avg body %, e50 = close > 50 EMA
    Sirf wahi stocks jo us din kisi bhi list (1M / 3M / 6M) ke top TOPMAX me the (file chhoti rehti hai).
Universe: 10-din avg turnover > LIQ_CR crore aur close > MIN_PRICE (MR20 universe jaisa).
"""
import json

import numpy as np
import pandas as pd

LIQ_CR = 10
MIN_PRICE = 10
BODY_AVG_DAYS = 50
PERIODS = {"m1": 25, "m3": 66, "m6": 126}
TOPMAX = 50        # page par Top N 20 / 25 / 30 / 50
DAYS = 100         # kitne trading din ke snapshots (gann.SNAP_DAYS jitna rakho, date picker ki range wahi hai)


def _r(v, d=2):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), d)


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
    ttt = body.rolling(3, min_periods=3).mean()
    ba = body.rolling(BODY_AVG_DAYS, min_periods=BODY_AVG_DAYS).mean()
    ema50 = adj_c.ewm(span=50, adjust=False, min_periods=50).mean()
    mom = {k: (adj_c / adj_c.rolling(n, min_periods=n).mean() - 1) * 100 for k, n in PERIODS.items()}
    rank = {k: m.where(liq).rank(axis=1, ascending=False, method="min") for k, m in mom.items()}
    best = np.fmin(np.fmin(rank["m1"], rank["m3"]), rank["m6"])

    days = {}
    for d in dates[-DAYS:]:
        L = liq.loc[d]
        t = ttt.loc[d][L].dropna()
        if t.empty:
            continue
        pick = best.loc[d][best.loc[d] <= TOPMAX].index
        rows = []
        for s in pick:
            i = dates.index(d)
            b3 = [body[s].iloc[i - 2], body[s].iloc[i - 1], body[s].iloc[i]]
            if any(pd.isna(x) for x in b3):
                continue
            rows.append([s, _r(adj_c.at[d, s]), _r(mom["m1"].at[d, s]), _r(mom["m3"].at[d, s]), _r(mom["m6"].at[d, s]),
                         _r(rank["m1"].at[d, s], 0), _r(rank["m3"].at[d, s], 0), _r(rank["m6"].at[d, s], 0),
                         _r(b3[0]), _r(b3[1]), _r(b3[2]), _r(ba.at[d, s]),
                         int(bool(adj_c.at[d, s] > ema50.at[d, s])) if not pd.isna(ema50.at[d, s]) else 0])
        days[str(d)] = {"n": int(L.sum()), "q": [_r(t.median()), _r(t.quantile(.25))], "s": rows}
    ds = sorted(days)
    out = {"v": 2, "asof": ds[-1], "topmax": TOPMAX, "dates": ds, "days": days}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"watchlist_data.json: {len(ds)} days, last {ds[-1]} ({days[ds[-1]]['n']} liquid, {len(days[ds[-1]]['s'])} in top {TOPMAX})")
    return out
