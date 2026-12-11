"""Cap Performance: Large / Mid / Small cap stocks me kaun chal raha hai.

Buckets (NSE index lists se, SEBI market-cap buckets jaisi):
  Large     = Nifty 100
  Mid       = Nifty Midcap 150
  Small     = Nifty Smallcap 250
  MidSmall  = Mid + Small (Nifty MidSmallcap 400)
  Other     = baaki liquid stocks (micro cap / naye IPO / Nifty 500 se bahar)

Input : history (update.py wali), cap_map.csv  (Symbol,Cap  ->  Cap = L / M / S)
Output: cap_data.json
  { asof, dates:[...], n_days, caps:{ Large:{n, a20:[], a50:[], r1:[], r5:[], r20:[], u4:[], d4:[], idx:[]}, ... },
    top:{ Large:[[sym, r20, r1], ...], ... } }
  Har series me value = us din ke liquid stocks ka equal-weight number (index nahi, simple average / median).
    a20 / a50 = % stocks adjusted close > 20 / 50 EMA
    r1 / r5 / r20 = median % return 1 / 5 / 20 trading din
    u4 / d4 = ek din me 4%+ upar / neeche stocks ki ginti
    idx = equal-weight cumulative index (window ke pehle din = 100)

cap_map.csv roz nahi, mahine me ek baar refresh hoti hai (NSE index list 6 mahine me badalti hai).
Download fail ho to purani cap_map.csv chalti rehti hai. Haath se bhi bana sakte ho: Symbol,Cap (L / M / S).
"""
import datetime as dt
import io
import json
import os

import numpy as np
import pandas as pd
import requests

N_DAYS = 130            # page par kitne din ki series
LIQ_CR = 10             # 10-din avg turnover (crore), MR20 universe jaisa
MIN_PRICE = 10
TOP_N = 8               # har cap me top stocks (20-din return)
REFRESH_DAYS = 25       # cap_map.csv itne din se purani ho to dobara download

LISTS = {               # cap -> [url, ...]  (pehla chale to baaki try nahi hote)
    "L": ["https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv",
          "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv",
          "https://archives.nseindia.com/content/indices/ind_nifty100list.csv",
          "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv"],
    "M": ["https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
          "https://niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
          "https://archives.nseindia.com/content/indices/ind_niftymidcap150list.csv",
          "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv"],
    "S": ["https://www.niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv",
          "https://niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv",
          "https://archives.nseindia.com/content/indices/ind_niftysmallcap250list.csv",
          "https://nsearchives.nseindia.com/content/indices/ind_niftysmallcap250list.csv"],
}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept": "text/csv,*/*", "Referer": "https://www.niftyindices.com/"}
MIN_COUNT = {"L": 80, "M": 120, "S": 200}      # list me itne symbols na hon to download adhoora maano

NAMES = {"L": "Large", "M": "Mid", "S": "Small"}


def _fetch_list(session, urls):
    for u in urls:
        try:
            r = session.get(u, headers=HEADERS, timeout=30)
            if r.status_code != 200 or len(r.content) < 500:
                continue
            df = pd.read_csv(io.BytesIO(r.content))
            df.columns = [str(c).strip() for c in df.columns]
            col = next((c for c in df.columns if c.lower() == "symbol"), None)
            if col:
                return sorted({str(s).strip().upper() for s in df[col].dropna() if str(s).strip()})
        except Exception as e:  # noqa: BLE001
            print(f"cap list fetch fail {u}: {e}")
    return None


def refresh(session, cap_csv, force=False):
    """NSE se 3 index lists laake cap_map.csv banata hai. Kuch bhi galat ho to purani file waise hi rehti hai."""
    if os.path.exists(cap_csv) and not force:
        age = (dt.datetime.now() - dt.datetime.fromtimestamp(os.path.getmtime(cap_csv))).days
        if age < REFRESH_DAYS:
            return False
    got = {}
    for cap, urls in LISTS.items():
        syms = _fetch_list(session, urls)
        if not syms or len(syms) < MIN_COUNT[cap]:
            print(f"::warning::cap list {NAMES[cap]} download nahi hui ({0 if not syms else len(syms)} symbols); cap_map.csv purani rahegi")
            return False
        got[cap] = syms
    rows, seen = [], set()
    for cap in ("L", "M", "S"):            # ek stock do list me ho to bada cap jeetta hai
        for s in got[cap]:
            if s not in seen:
                seen.add(s)
                rows.append((s, cap))
    pd.DataFrame(rows, columns=["Symbol", "Cap"]).sort_values(["Cap", "Symbol"]).to_csv(cap_csv, index=False)
    print(f"cap_map.csv: {len(rows)} stocks (L {len(got['L'])}, M {len(got['M'])}, S {len(got['S'])})")
    return True


def load_caps(cap_csv):
    if not os.path.exists(cap_csv):
        return {}
    df = pd.read_csv(cap_csv)
    df.columns = [str(c).strip() for c in df.columns]
    out = {}
    for s, c in zip(df.iloc[:, 0], df.iloc[:, 1]):
        c = str(c).strip().upper()[:1]
        if c in ("L", "M", "S"):
            out[str(s).strip().upper()] = c
    return out


def _r(x, nd=2):
    return None if pd.isna(x) else round(float(x), nd)


def run(hist, cap_csv, out_path):
    caps = load_caps(cap_csv)
    if not caps:
        print("::warning::cap_map.csv nahi mili / khaali hai, cap_data.json nahi bana")
        return None
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ("close", "prev_close", "volume")}
    close, prev, vol = P["close"], P["prev_close"], P["volume"]
    ratio = (prev / close.shift(1)).fillna(1.0)                    # split / bonus adjust (baaki modules jaisa)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    adj = close * factor
    dates = list(adj.index)
    if len(dates) < 60:
        print("::warning::cap_data.json ke liye history kam hai")
        return None

    ema20 = adj.ewm(span=20, adjust=False, min_periods=20).mean()
    ema50 = adj.ewm(span=50, adjust=False, min_periods=50).mean()
    a20 = (adj > ema20).where(ema20.notna() & adj.notna())
    a50 = (adj > ema50).where(ema50.notna() & adj.notna())
    r1 = adj.pct_change(1, fill_method=None) * 100
    r5 = adj.pct_change(5, fill_method=None) * 100
    r20 = adj.pct_change(20, fill_method=None) * 100
    up4, dn4 = (r1 >= 4), (r1 <= -4)
    liq = (vol * close).rolling(10, min_periods=10).mean() / 1e7 > LIQ_CR
    liq &= close > MIN_PRICE

    syms = list(adj.columns)
    cmap = pd.Series({s: caps.get(s.upper(), "O") for s in syms})
    groups = {"Large": cmap == "L", "Mid": cmap == "M", "Small": cmap == "S",
              "MidSmall": cmap.isin(["M", "S"]), "Other": cmap == "O"}

    win = dates[-N_DAYS:]
    cr1 = r1.loc[win]
    out = {}
    for name, m in groups.items():
        cols = [s for s in syms if m[s]]
        if not cols:
            continue
        L = liq.loc[win, cols]
        n = L.sum(axis=1)
        def pct(df):
            return (df.loc[win, cols].where(L).sum(axis=1) / n.replace(0, np.nan) * 100)
        def med(df):
            return df.loc[win, cols].where(L).median(axis=1)
        ret = cr1[cols].where(L).mean(axis=1).fillna(0)                 # equal-weight daily return
        idx = 100 * (1 + ret / 100).cumprod()
        out[name] = {
            "n": [int(x) for x in n],
            "a20": [_r(x, 1) for x in pct(a20.astype(float))],
            "a50": [_r(x, 1) for x in pct(a50.astype(float))],
            "r1": [_r(x) for x in med(r1)],
            "r5": [_r(x) for x in med(r5)],
            "r20": [_r(x) for x in med(r20)],
            "u4": [int(x) for x in up4.loc[win, cols].where(L, False).sum(axis=1)],
            "d4": [int(x) for x in dn4.loc[win, cols].where(L, False).sum(axis=1)],
            "idx": [_r(x) for x in idx],
        }

    latest = dates[-1]
    top = {}
    for name, m in groups.items():
        if name == "MidSmall" or name not in out:
            continue
        cols = [s for s in syms if m[s] and bool(liq.at[latest, s]) and not pd.isna(r20.at[latest, s])]
        best = sorted(cols, key=lambda s: -r20.at[latest, s])[:TOP_N]
        top[name] = [[s, _r(r20.at[latest, s], 1), _r(r1.at[latest, s], 1)] for s in best]

    payload = {"asof": latest, "dates": win, "n_days": len(win), "caps": out, "top": top,
               "map_n": {k: int((cmap == k).sum()) for k in ("L", "M", "S", "O")},
               "updated": dt.datetime.utcnow().strftime("%Y-%m-%d")}
    with open(out_path, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    last = {k: (v["n"][-1], v["r20"][-1], v["a50"][-1]) for k, v in out.items()}
    print(f"cap_data.json: {len(win)} din, {last}")
    return payload
