"""Chart data for the stock chart (chart.html)  ->  gann_history/h/SYMBOL.json

Sirf OHLCV (koi indicator nahi). Apni bhavcopy history (history.csv.gz) se, split/bonus adjusted.
File format:  {"t":["2025-01-01",...], "o":[...], "h":[...], "l":[...], "c":[...], "v":[...]}   (oldest first)
Browser me chart.html isse TradingView Lightweight Charts se draw karta hai.
"""
import json
import os
import re

import pandas as pd

N_BARS = 400          # itne trading din per stock (zyada chahiye to badha do; history ~750 din ki hai)


def fname(sym):
    return re.sub(r"[^A-Za-z0-9_-]", "_", sym) + ".json"


def build(hist: pd.DataFrame, symbols, out_dir: str, n_bars: int = N_BARS):
    """hist: date,symbol,open,high,low,close,prev_close,volume.  symbols: in stocks ke chart files banti hain."""
    want = set(symbols)
    os.makedirs(out_dir, exist_ok=True)
    h = hist[hist["symbol"].isin(want)].sort_values(["symbol", "date"])
    R = lambda a: [round(float(x), 2) for x in a]
    kept, written = set(), 0
    for sym, g in h.groupby("symbol", sort=True):
        try:
            g = g.drop_duplicates("date").reset_index(drop=True)
            close, prev = g["close"].astype(float), g["prev_close"].astype(float)
            ratio = (prev / close.shift(1)).fillna(1.0)               # same split/bonus method as gann.py / screeners.py
            ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
            f = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0).values
            o, hi, lo, c = (g[k].astype(float).values * f for k in ("open", "high", "low", "close"))
            v = g["volume"].astype(float).fillna(0).values
            g2 = pd.DataFrame({"t": g["date"].astype(str), "o": o, "h": hi, "l": lo, "c": c, "v": v})
            g2 = g2.dropna(subset=["o", "h", "l", "c"]).tail(n_bars)
            if g2.empty:
                continue
            out = {"t": g2["t"].tolist(), "o": R(g2["o"]), "h": R(g2["h"]), "l": R(g2["l"]), "c": R(g2["c"]),
                   "v": [int(x) for x in g2["v"]]}
            path = os.path.join(out_dir, fname(sym))
            txt = json.dumps(out, separators=(",", ":"))
            if not (os.path.exists(path) and open(path).read() == txt):   # unchanged file ko dobara nahi likhte (git quiet rahe)
                with open(path, "w") as fh:
                    fh.write(txt)
                written += 1
            kept.add(fname(sym))
        except Exception:                                              # ek stock ki wajah se daily job nahi rukna chahiye
            continue
    for fn in os.listdir(out_dir):                                     # jo stock ab list me nahi, uski purani file hata do
        if fn.endswith(".json") and fn not in kept:
            os.remove(os.path.join(out_dir, fn))
    print(f"charts: {len(kept)} stocks, {written} file(s) updated in {out_dir}")
    return kept
