"""Industry / Subgroup breadth (Sector Rotation page ka naya "Breadth heatmap") -> breadth_data.json

Input : history (date, symbol, close, prev_close, turnover, volume) update.py se, sector_map.csv
Output: breadth_data.json = {"asof", "dates": [...], "s": [[sym, industry, subgroup, td, v20, [d1% har din ke liye]], ...]}
  d1% = us din ka close-to-close % change (split / bonus adjust), us din trade na hua ho to null.
  td = latest Close x Volume (crore), v20 = 20-din avg (crore). Page inse liquidity filter lagata hai.
Group ka count / % page me banta hai (4% ki limit, min stocks, 1D/5D/10D/20D sab page se badal sakte ho).
"""
import json

import pandas as pd

import screeners

BR_DAYS = 70          # itne trading din (20D window + date picker ke liye peeche jaane ki jagah)


def run(hist: pd.DataFrame, sector_csv: str, out_path: str):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("close", "prev_close", "volume")}
    close, prev, vol = P["close"], P["prev_close"], P["volume"]
    ratio = (prev / close.shift(1)).fillna(1.0)                       # split / bonus adjustment (mswings.py jaisa)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    aC = close * factor
    d1 = aC.pct_change(fill_method=None) * 100
    cv = close * vol
    td = cv.iloc[-1] / 1e7
    v20 = cv.rolling(20, min_periods=20).mean().iloc[-1] / 1e7
    dates = list(aC.index)[-BR_DAYS:]
    sectors = screeners.load_sectors(sector_csv)
    rows = []
    for s in aC.columns:
        sec = sectors.get(s.upper())
        if not sec or not sec[0]:
            continue                                                  # sector_map.csv me nahi hai
        a = d1.loc[dates, s]
        if a.notna().sum() == 0:
            continue
        ind, sub = (list(sec) + ["", ""])[:2]
        t, v = td.get(s), v20.get(s)
        rows.append([s, ind, sub, None if pd.isna(t) else round(float(t), 1), None if pd.isna(v) else round(float(v), 1),
                     [None if pd.isna(x) else round(float(x), 1) for x in a]])
    rows.sort(key=lambda r: (r[1], r[2], r[0]))
    with open(out_path, "w") as f:
        f.write('{"asof":"%s","dates":%s,"s":[\n' % (dates[-1], json.dumps(dates)))
        f.write(",\n".join(json.dumps(r, separators=(",", ":")) for r in rows))
        f.write("\n]}\n")
    print(f"breadth_data.json: {len(rows)} stocks x {len(dates)} days")
    return rows
