"""Persistent Momentum: har stock ke liye "pichle N trading dino me kitne din close pichle close se upar tha".

Chartink / Telechart ka CountTrue(c > c1, N) jaisa. Output persist_data.json, jise index.html ka
Screener > Persistent Momentum page (sortable table) padhta hai.

  { "meta": {asof, windows, score_windows, n, cols},
    "rows": [ [sym, industry, subgroup, cap, close, ret1y, td_cr, v20_cr, bars, c_W1, c_W2, ..., score, rank], ... ] }

  c_W   = us window ke kitne din close > pichla close (None = stock ke paas W+1 bar nahi, jaise naya IPO)
  score = SCORE_WINDOWS me (c_W / W x 100) ka average. 50 = coin flip.
  rank  = universe me score ka percentile (0-100)

Windows badalni ho to sirf neeche WINDOWS badlo (max ~740: update.py ~750 trading din ka history rakhta hai).
"""
import json

import numpy as np
import pandas as pd

import caps
import screeners

WINDOWS = (504, 252, 126, 60, 40, 20, 10, 5)
SCORE_WINDOWS = (504, 252, 126, 60)


def _num(v, nd=1):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def run(hist: pd.DataFrame, sector_csv: str, out_path: str, cap_csv: str = None):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("close", "prev_close", "turnover", "volume")}
    close, prev, vol = P["close"], P["prev_close"], P["volume"]

    # split / bonus adjustment (screeners.py / mswings.py jaisi)
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    aC = close * factor
    latest = list(aC.index)[-1]

    # trade na hone wale din pichla close le lete hain (wo din "up" nahi ginta); listing se pehle NaN = up False
    aCf = aC.ffill()
    up = (aCf > aCf.shift(1)).astype(np.int32)
    bars = aC.notna().sum()
    cnt = {w: up.rolling(w, min_periods=w).sum().iloc[-1] for w in WINDOWS}

    cv = close * vol
    td = cv.iloc[-1] / 1e7
    v20 = cv.rolling(20, min_periods=20).mean().iloc[-1] / 1e7
    ret1y = (aC.iloc[-1] / aC.shift(252).iloc[-1] - 1) * 100 if len(aC) > 252 else pd.Series(np.nan, index=aC.columns)

    sectors = screeners.load_sectors(sector_csv)
    capmap = caps.load_caps(cap_csv) if cap_csv else {}
    parts = [(cnt[w] / w * 100).where(bars > w) for w in SCORE_WINDOWS if w in cnt]
    score = pd.concat(parts, axis=1).mean(axis=1) if parts else pd.Series(np.nan, index=aC.columns)

    rows = []
    for s in aC.columns:
        if pd.isna(aC.iloc[-1][s]):
            continue                                          # aaj trade nahi hua (delisted / suspended)
        ind, sub, _ = (list(sectors.get(s.upper(), ["", "", ""])) + ["", "", ""])[:3]
        b = int(bars[s])
        rows.append([s, ind, sub, capmap.get(s.upper(), "O"), _num(close.iloc[-1][s], 2), _num(ret1y[s]),
                     _num(td[s]), _num(v20[s]), b,
                     *[int(cnt[w][s]) if b > w else None for w in WINDOWS],
                     _num(score[s], 2), None])
    pr = pd.Series([r[-2] for r in rows], dtype="float64").rank(pct=True) * 100
    for r, p in zip(rows, pr):
        r[-1] = None if pd.isna(p) else int(round(p))
    rows.sort(key=lambda r: (-(r[-2] if r[-2] is not None else -1), r[0]))

    meta = {"asof": latest, "windows": list(WINDOWS), "score_windows": list(SCORE_WINDOWS), "n": len(rows),
            "cols": ["sym", "ind", "sub", "cap", "close", "ret1y", "td", "v20", "bars"] + [f"c{w}" for w in WINDOWS] + ["score", "rank"]}
    with open(out_path, "w") as f:
        json.dump({"meta": meta, "rows": rows}, f, separators=(",", ":"))
    print(f"persist_data.json: {len(rows)} stocks, {sum(1 for r in rows if r[9] is not None)} with full {WINDOWS[0]}-day window")
    return rows
