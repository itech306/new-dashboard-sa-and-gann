"""Mswings: Mswing Homma (sakatas homma) har stock ke liye, group-level table index.html banata hai.

Input : history (date, symbol, close, prev_close, turnover ...) update.py se, sector_map.csv, listing_dates.csv
Output: mswings_data.json  ->  [ {meta}, [sym, industry, subgroup, dm, w0, w1, w2, w3, d1, wk, ipo, liq, td, v20, cap], ... ]  (ek line = ek record)
        mswings_history/YYYY-MM-DD.json -> [ [sym, dm, w0, w1, w2, w3, d1, wk, ipo, liq, td, v20], ... ]  (pichle MS_SNAP_DAYS din,
        page ka date picker inhe kholta hai; industry / subgroup latest file se judte hain)
        mswings_history/index.json -> {"dates": [...]}

  Mswing = (C - C[20 ago]) * 100 / C[20 ago] / 20  +  (C - C[50 ago]) * 100 / C[50 ago] / 50
  dm = daily candles par Mswing, w0 = weekly candles par (chalta hua hafta bhi, latest close par)
  w1, w2, w3 = same weekly Mswing 1, 2, 3 weekly candle pehle
  d1 = 1 din ka % change, wk = 1 week ka % change (weekly candle vs pichli weekly candle)
  ipo = 1 agar stock last IPO_DAYS din me list hua
  liq = 1 agar liquidity filter pass (aaj ka Close*Volume > 10 cr YA 20-din avg > 20 cr)
  td  = aaj ka Close*Volume (crore), v20 = 20-din ka avg Close*Volume (crore). Page inse apne thresholds / switches se
        liquidity filter lagata hai (liq flag sirf purane page / fallback ke liye).

Group ke % / average columns page (index.html) me bante hain, taaki thresholds wahin badal sako.
"""
import datetime as dt
import json
import os

import numpy as np
import pandas as pd

import caps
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
# Date picker ke liye itne trading din ke snapshots mswings_history/ me rakhte hain (gann.SNAP_DAYS jitna rakho,
# taaki date picker ki saari dates mswings me bhi chalein).
MS_SNAP_DAYS = 100
SNAP_DIR = "mswings_history"


def _mswing(c: pd.DataFrame, relax: bool) -> pd.DataFrame:
    b20, b50 = c.shift(20), c.shift(50)
    if relax:
        first = pd.DataFrame(np.tile(c.bfill().iloc[0].values, (len(c), 1)), index=c.index, columns=c.columns)
        b50 = b50.fillna(first.where(b20.notna()))
    return (c - b20) * 100 / b20 / 20 + (c - b50) * 100 / b50 / 50


def _num(v, nd=2):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def _wm_at(aC: pd.DataFrame, wkey: np.ndarray, i: int) -> pd.DataFrame:
    """Weekly Mswing as of trading day i: weekly candles sirf i tak ke data se, chalte hafte ka candle i ke close par."""
    wC = aC.iloc[: i + 1].groupby(wkey[: i + 1], sort=True).last()
    return _mswing(wC, IPO_RELAX), wC


def _write(path: str, objs) -> None:
    with open(path, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, separators=(",", ":")) for x in objs) + "\n]\n")


def run(hist: pd.DataFrame, sector_csv: str, out_path: str, listing_csv: str = None, cap_csv: str = None):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("close", "prev_close", "turnover", "volume")}
    close, prev, vol = P["close"], P["prev_close"], P["volume"]
    # split / bonus adjustment (screeners.py / gann.py jaisi)
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    aC = close * factor
    dates = list(aC.index)
    latest = dates[-1]

    # weekly candles: har ISO week ka aakhri close (chalte hafte ka candle as-of din ke close par band hota hai)
    iso = pd.to_datetime(pd.Series(dates, index=aC.index)).dt.isocalendar()
    wkey = (iso["year"] * 100 + iso["week"]).values

    dm = _mswing(aC, IPO_RELAX)
    d1 = aC.pct_change(fill_method=None) * 100

    # liquidity: raw (unadjusted) Close x Volume, jaise Chartink
    cv = close * vol
    td_all = cv / 1e7                                                     # aaj ka turnover (crore)
    v20_all = cv.rolling(20, min_periods=20).mean() / 1e7                 # 20-din avg turnover (crore)
    t20 = P["turnover"].rolling(20, min_periods=20).mean() / 1e7          # MIN_TURNOVER_CR ke liye (NSE traded value)

    sectors = screeners.load_sectors(sector_csv)
    listing = screeners.load_listing(listing_csv)
    capmap = caps.load_caps(cap_csv) if cap_csv else {}        # L / M / S (Nifty 100 / Midcap 150 / Smallcap 250); baaki = O
    first_seen = hist.groupby("symbol")["date"].min()
    early = (dt.date.fromisoformat(dates[0]) + dt.timedelta(days=10)).isoformat()

    def snapshot(i: int):
        """as-of dates[i] ke saare stock records: [sym, ind, sub, dm, w0..w3, d1, wk, ipo, liq, td, v20]"""
        day = dates[i]
        ipo_from = (dt.date.fromisoformat(day) - dt.timedelta(days=IPO_DAYS)).isoformat()
        wm, wC = _wm_at(aC, wkey, i)
        wk = wC.pct_change(fill_method=None) * 100
        out = []
        for s in aC.columns:
            sec = sectors.get(s.upper())
            if not sec or not sec[0]:
                continue                                   # sector_map.csv me nahi hai
            if pd.isna(aC.at[day, s]):
                continue                                   # us din trade nahi hua
            if MIN_PRICE and aC.at[day, s] <= MIN_PRICE:
                continue
            if MIN_TURNOVER_CR and not (t20.at[day, s] > MIN_TURNOVER_CR):
                continue
            ind, sub, ld = (list(sec) + ["", "", ""])[:3]
            ld = ld or listing.get(s.upper(), "")
            if not ld and s in first_seen.index and first_seen[s] > early:
                ld = first_seen[s]
            ipo = 1 if ld and ipo_from <= ld <= day else 0
            wv = [wm[s].iloc[-1 - k] if len(wm) > k else np.nan for k in range(4)]
            td, v20 = td_all.at[day, s], v20_all.at[day, s]
            liq = int(bool((td > LIQ_DAY_CR) or (v20 > LIQ_AVG20_CR)))
            out.append([s, ind, sub, _num(dm.at[day, s]), *[_num(x) for x in wv],
                        _num(d1.at[day, s]), _num(wk[s].iloc[-1]), ipo, liq, _num(td, 1), _num(v20, 1), capmap.get(s.upper(), "O")])
        out.sort(key=lambda r: (r[1], r[2], r[0]))
        return out

    # date picker ke liye pichle MS_SNAP_DAYS din ke snapshots
    snap_dates = dates[-MS_SNAP_DAYS:] if MS_SNAP_DAYS else [latest]
    sdir = os.path.join(os.path.dirname(os.path.abspath(out_path)), SNAP_DIR)
    os.makedirs(sdir, exist_ok=True)
    rows = []
    for d in snap_dates:
        r = snapshot(dates.index(d))
        if d == latest:
            rows = r
        _write(os.path.join(sdir, d + ".json"), [x[:1] + x[3:14] for x in r])      # industry / subgroup latest file se judte hain
    keep = {d + ".json" for d in snap_dates} | {"index.json"}
    for fn in os.listdir(sdir):                                                  # purane snapshots hatao
        if fn not in keep:
            os.remove(os.path.join(sdir, fn))
    with open(os.path.join(sdir, "index.json"), "w") as f:
        json.dump({"dates": snap_dates}, f, separators=(",", ":"))

    meta = {"asof": latest, "ipo_days": IPO_DAYS, "ipo_relax": IPO_RELAX, "liq_day_cr": LIQ_DAY_CR,
            "liq_avg20_cr": LIQ_AVG20_CR, "n": len(rows), "snap_from": snap_dates[0], "snap_to": snap_dates[-1]}
    _write(out_path, [meta] + rows)
    print(f"mswings_data.json: {len(rows)} stocks, {sum(r[10] for r in rows)} IPO, {sum(r[11] for r in rows)} liquid; "
          f"{len(snap_dates)} snapshots in {SNAP_DIR}/")
    return rows
