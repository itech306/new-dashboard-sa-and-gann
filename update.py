"""Daily EOD update: NSE bhavcopy -> MR20 / U4 / D4 / W20 -> data.json.

Run:  python update.py
Needs: pandas, requests.

Files it keeps in this folder:
  data.json        the site's data (oldest first), appended every run
  history.csv.gz   last ~750 trading days of per-stock OHLC/volume (EMA + screeners + Gann). Actions cache me rehti hai.

Definitions (calibrate once against your Chartink numbers, see README):
  universe  same as the Chartink filter: 10-day avg volume x close / 1 crore > 10
            AND close > 10 (rupees)
  MR20      % of universe with adjusted close above its 20-day EMA
  U4 / D4   close up / down 4%+ vs previous close AND volume above previous day
  W20       adjusted close up 20%+ vs 5 trading days ago
Prices are adjusted for splits/bonus using NSE's own previous-close column:
if today's PrevClose differs from yesterday's Close, older prices are rescaled.
"""
import datetime as dt
import io
import json
import os
import sys
import time
import zipfile

import pandas as pd
import requests

from sa_logic import enrich
import gann
import caps
import mswings
import persist
import breadth
import screeners
import setups

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data.json")
HIST = os.path.join(HERE, "history.csv.gz")
SECTORS = os.path.join(HERE, "sector_map.csv")      # tumhari sector/industry file (manual update)
SCREENER_OUT = os.path.join(HERE, "screener_data.json")
GANN_OUT = os.path.join(HERE, "gann_data.json")
MSWINGS_OUT = os.path.join(HERE, "mswings_data.json")
BREADTH_OUT = os.path.join(HERE, "breadth_data.json")
SETUPS_OUT = os.path.join(HERE, "setups_data.json")
PERSIST_OUT = os.path.join(HERE, "persist_data.json")
CAP_MAP = os.path.join(HERE, "cap_map.csv")         # Symbol,Cap (L/M/S): Nifty 100 / Midcap 150 / Smallcap 250 (NSE se mahine me ek baar refresh)
CAP_OUT = os.path.join(HERE, "cap_data.json")
LISTING = os.path.join(HERE, "listing_dates.csv")   # NSE EQUITY_L.csv se: symbol,listing_date
LISTING_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
FO_CSV = os.path.join(HERE, "fo_list.csv")          # NSE F&O underlyings: symbol
BAND_CSV = os.path.join(HERE, "price_band.csv")     # circuit band: symbol,band (sirf 2 / 5)
FO_URLS = ["https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv", "https://archives.nseindia.com/content/fo/fo_mktlots.csv"]
BAND_ALL = os.path.join(HERE, "price_band_all.csv")   # saare stocks ka band (kal se compare karne ke liye): symbol,band (0 = no band)
BAND_LOG = os.path.join(HERE, "band_changes.csv")    # circuit change history: date,symbol,old,new
BAND_URLS_LIVE = ["https://nsearchives.nseindia.com/content/equities/sec_list.csv"]   # aaj ka band (NSE ki current file)
BAND_URLS = ["https://nsearchives.nseindia.com/content/equities/sec_list_{dmy}.csv"]   # fallback: dated file  # Securities with price band, DDMMYYYY

AVG_TURNOVER_CR = 10  # 10-day avg volume x close, in crore
MIN_PRICE = 10
METHOD = "chartink-v3"  # bump when the calculation changes (forces a recompute)
MM_CSV = os.path.join(HERE, "Market_Monitor.csv")  # Chartink Market Monitor export: jo dates isme hon, wahi numbers site par dikhte hain
BASE_END = "2026-10-09"  # last day that comes from the original sheet
U4_PCT = 0.04
WARMUP_DAYS = 1100  # calendar days (~750 trading days): EMA + weekly SMA(50) + cool-off + Gann swing anchors (strength 40, cycles 720)

URLS = [
    # UDiFF format (NSE, from July 2024)
    "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/",
}
COLS = {  # UDiFF name -> our name (old-format names as fallback)
    "TckrSymb": "symbol", "SYMBOL": "symbol",
    "SctySrs": "series", "SERIES": "series",
    "OpnPric": "open", "OPEN": "open",
    "HghPric": "high", "HIGH": "high",
    "LwPric": "low", "LOW": "low",
    "ClsPric": "close", "CLOSE": "close",
    "PrvsClsgPric": "prev_close", "PREVCLOSE": "prev_close",
    "TtlTradgVol": "volume", "TOTTRDQTY": "volume",
    "TtlTrfVal": "turnover", "TOTTRDVAL": "turnover",
}


def fetch_day(day: dt.date, session: requests.Session):
    """Return a DataFrame for one trading day, or None (holiday / not published)."""
    ymd = day.strftime("%Y%m%d")
    for tpl in URLS:
        url = tpl.format(ymd=ymd)
        for attempt in range(3):
            try:
                r = session.get(url, headers=HEADERS, timeout=30)
            except requests.RequestException:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 404:
                break
            if r.status_code != 200 or not r.content[:2] == b"PK":
                time.sleep(2 * (attempt + 1))
                continue
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                df = pd.read_csv(z.open(z.namelist()[0]))
            df = df.rename(columns=COLS)
            need = {"symbol", "series", "open", "high", "low", "close", "prev_close", "volume", "turnover"}
            if not need.issubset(df.columns):
                print(f"{day}: unexpected columns {list(df.columns)[:12]}", file=sys.stderr)
                return None
            df = df[df["series"] == "EQ"][["symbol", "open", "high", "low", "close", "prev_close", "volume", "turnover"]].copy()
            df.insert(0, "date", day.isoformat())
            return df
    return None


def refresh_listing(session):
    """NSE ki EQUITY_L.csv se listing dates. Fail ho to purani listing_dates.csv chalti rahegi."""
    try:
        r = session.get(LISTING_URL, headers=HEADERS, timeout=30)
        if r.status_code != 200:
            print(f"EQUITY_L.csv nahi mili (HTTP {r.status_code}), purani listing_dates.csv use hogi.", file=sys.stderr)
            return
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = [c.strip().upper() for c in df.columns]
        if not {"SYMBOL", "DATE OF LISTING"}.issubset(df.columns):
            print(f"EQUITY_L.csv ke columns alag hain: {list(df.columns)}", file=sys.stderr)
            return
        out = pd.DataFrame({"symbol": df["SYMBOL"].astype(str).str.strip(),
                            "listing_date": df["DATE OF LISTING"].astype(str).str.strip()})
        out.to_csv(LISTING, index=False)
        print(f"listing_dates.csv: {len(out)} symbols")
    except Exception as e:  # noqa: BLE001
        print(f"listing dates update fail: {e}", file=sys.stderr)


def log_band_changes(full, day):
    """Kal ke band se compare karke jinka band badla unhe band_changes.csv me jodo (date = sec_list file ki date)."""
    if not os.path.exists(BAND_ALL):
        print("price_band_all.csv pehli baar bani: aaj se changes track honge.")
        return
    old = pd.read_csv(BAND_ALL).set_index("symbol")["band"]
    new = full.set_index("symbol")["band"]
    j = pd.concat([old.rename("old"), new.rename("new")], axis=1, join="inner")
    ch = j[j["old"] != j["new"]].reset_index()
    if ch.empty:
        return
    ch.insert(0, "date", day.isoformat())
    log = pd.read_csv(BAND_LOG) if os.path.exists(BAND_LOG) else pd.DataFrame(columns=["date", "symbol", "old", "new"])
    log = pd.concat([log, ch[["date", "symbol", "old", "new"]]], ignore_index=True).drop_duplicates(["date", "symbol"], keep="last")
    log.sort_values(["date", "symbol"]).to_csv(BAND_LOG, index=False)
    print(f"band_changes.csv: {len(ch)} circuit changes ({day})")


def refresh_fo_band(session):
    """F&O list + price band (2% / 5% circuit) NSE se. Fail ho to purani CSV files chalti rahengi."""
    try:
        r = None
        for u in FO_URLS:
            r = session.get(u, headers=HEADERS, timeout=30)
            if r.status_code == 200:
                break
        if r is not None and r.status_code == 200:
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = [c.strip().upper() for c in df.columns]
            col = "SYMBOL" if "SYMBOL" in df.columns else df.columns[1]
            syms = df[col].astype(str).str.strip()
            syms = syms[syms.str.match(r"^[A-Z0-9&\-]+$") & (syms != "SYMBOL")].drop_duplicates()
            # index rows (NIFTY, BANKNIFTY ...) bhi list me aate hain, wo screener me kabhi nahi dikhte, harmless
            if len(syms) > 50:
                pd.DataFrame({"symbol": syms}).to_csv(FO_CSV, index=False)
                print(f"fo_list.csv: {len(syms)} symbols")
            else:
                print(f"fo_mktlots.csv me kam symbols ({len(syms)}), purani fo_list.csv use hogi.", file=sys.stderr)
        else:
            print(f"fo_mktlots.csv nahi mili (HTTP {r.status_code}), purani fo_list.csv use hogi.", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"F&O list update fail: {e}", file=sys.stderr)
    # price band: NSE ki sec_list.csv (Symbol,Series,Security Name,Band,Remarks), roz badalti hai. Band = 2/5/10/20 ya "No Band"
    try:
        today = dt.date.today()
        cands = [(u, today) for u in BAND_URLS_LIVE]
        for back in range(0, 8):
            day = today - dt.timedelta(days=back)
            cands += [(u.format(dmy=day.strftime("%d%m%Y")), day) for u in BAND_URLS]
        r, day = None, today
        for u, d in cands:
            try:
                r = session.get(u, headers=HEADERS, timeout=30)
            except requests.RequestException:
                r = None
                continue
            if r.status_code == 200 and len(r.content) > 1000:
                day = d
                print(f"price band file: {u}")
                break
            r = None
        if r is None:
            print("sec_list (price band) file nahi mili, purani price_band.csv use hogi.", file=sys.stderr)
            return
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = [c.strip().upper() for c in df.columns]
        bcol = next((c for c in df.columns if "BAND" in c), None)
        scol = next((c for c in df.columns if c in ("SYMBOL", "SECURITY ID")), df.columns[0])
        if bcol is None:
            print(f"sec_list columns alag hain: {list(df.columns)}", file=sys.stderr)
            return
        ser = next((c for c in df.columns if c == "SERIES"), None)
        if ser:
            df = df[df[ser].astype(str).str.strip() == "EQ"]
        band = pd.to_numeric(df[bcol].astype(str).str.replace("%", "", regex=False).str.strip(), errors="coerce")
        full = pd.DataFrame({"symbol": df[scol].astype(str).str.strip(), "band": band.fillna(0).astype(int)})
        full = full.drop_duplicates("symbol")
        log_band_changes(full, day)
        full.to_csv(BAND_ALL, index=False)
        out = full[full["band"].isin([2, 5])]
        out.to_csv(BAND_CSV, index=False)
        print(f"price_band.csv: {len(out)} stocks in 2%/5% band ({day}), {int((full['band'] == 0).sum())} 'No Band'")
        # F&O list nahi bani to "No Band" wale stocks (F&O stocks par band nahi hota) ko approx F&O maan lo
        if not os.path.exists(FO_CSV):
            nb = full[full["band"] == 0][["symbol"]]
            if len(nb) > 50:
                nb.to_csv(FO_CSV, index=False)
                print(f"fo_list.csv: fo_mktlots nahi mili, 'No Band' se approx {len(nb)} F&O stocks bane", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"price band update fail: {e}", file=sys.stderr)


def load_history():
    cols = ["date", "symbol", "open", "high", "low", "close", "prev_close", "volume", "turnover"]
    if os.path.exists(HIST):
        h = pd.read_csv(HIST)
        if set(cols).issubset(h.columns):
            return h
        print("history.csv.gz me open/high/low nahi hai, dobara download hoga.")
    return pd.DataFrame(columns=cols)


def compute_day(hist: pd.DataFrame, day: str):
    """Compute MR20/U4/D4/W20/universe for `day` using history up to and including it."""
    h = hist[hist["date"] <= day]
    close = h.pivot(index="date", columns="symbol", values="close").sort_index()
    prev = h.pivot(index="date", columns="symbol", values="prev_close").sort_index()
    vol = h.pivot(index="date", columns="symbol", values="volume").sort_index()
    turn = h.pivot(index="date", columns="symbol", values="turnover").sort_index()

    # split/bonus adjustment: ratio of NSE's prev close to our stored previous close
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    adj = close * factor

    ema = adj.ewm(span=20, adjust=False, min_periods=20).mean()
    avg_vol10 = vol.rolling(10, min_periods=10).mean().loc[day]
    universe = (avg_vol10 * close.loc[day] / 1e7 > AVG_TURNOVER_CR) & (close.loc[day] > MIN_PRICE)
    last_adj, last_ema = adj.loc[day], ema.loc[day]
    valid = universe & last_ema.notna() & last_adj.notna()
    mr20 = round(100 * (last_adj[valid] > last_ema[valid]).mean(), 1)

    ret = close.loc[day] / prev.loc[day] - 1
    vol_up = vol.loc[day] > vol.shift(1).loc[day]
    u4 = int((universe & (ret >= U4_PCT) & vol_up).sum())
    d4 = int((universe & (ret <= -U4_PCT) & vol_up).sum())

    if len(adj) > 5:
        w = adj.loc[day] / adj.shift(5).loc[day] - 1
        w20 = int((universe & (w >= 0.20)).sum())
    else:
        w20 = 0
    return {"date": day, "MR20": float(mr20), "U4": u4, "D4": d4, "W20": w20,
            "universe": int(universe.sum())}


def main():
    with open(DATA) as f:
        payload = json.load(f)
    rows = payload["rows"]
    if payload.get("method") != METHOD:
        # calculation changed: keep the sheet's history, recompute everything after it
        rows = [r for r in rows if r["date"] <= BASE_END]
    last = dt.date.fromisoformat(rows[-1]["date"])
    today = dt.date.today()

    hist = load_history()
    have = set(hist["date"].unique())
    start = today - dt.timedelta(days=WARMUP_DAYS)

    session = requests.Session()
    session.get("https://www.nseindia.com/", headers=HEADERS, timeout=30)  # cookies
    refresh_listing(session)
    refresh_fo_band(session)
    try:
        caps.refresh(session, CAP_MAP)
    except Exception as e:  # noqa: BLE001
        print(f"::warning::cap_map.csv refresh nahi hua: {e}")
    new_frames, fetched = [], []
    d = start
    while d <= today:
        # weekend bhi try karo: Muhurat (Diwali) / budget jaise special Sat-Sun sessions ka bhavcopy aata hai.
        # Band din par NSE 404 deta hai, to fetch_day None lautata hai (weekend par sleep nahi).
        if d.isoformat() not in have:
            df = fetch_day(d, session)
            if df is not None:
                new_frames.append(df)
                fetched.append(d.isoformat())
            if d.weekday() < 5:
                time.sleep(1)
        d += dt.timedelta(days=1)
    if new_frames:
        hist = pd.concat([hist] + new_frames, ignore_index=True)
    cutoff = (today - dt.timedelta(days=WARMUP_DAYS + 20)).isoformat()
    hist = hist[hist["date"] >= cutoff].sort_values(["date", "symbol"])
    if hist.empty:
        sys.exit("NSE se koi bhavcopy download nahi hui (shayad NSE ne GitHub ka IP block kiya). Log upar dekho.")
    hist = hist.round({"open": 2, "high": 2, "low": 2, "close": 2, "prev_close": 2, "volume": 0, "turnover": 0})
    hist.to_csv(HIST, index=False, compression="gzip")

    todo = [x for x in sorted(hist["date"].unique()) if x > rows[-1]["date"]]
    if todo or payload.get("method") != METHOD or _mm_changed(rows):
        update_monitor(rows, hist, todo)
    else:
        print("No new trading days for MR20 monitor.")
    # Setups to Focus: 6 scans ke roz ke counts (alag try: screeners / gann fail ho to bhi chale)
    try:
        setups.run(hist, SETUPS_OUT)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::setups_data.json update nahi hua: {e}")

    # Industry / Subgroup breadth (Sector Rotation page): alag try
    try:
        breadth.run(hist, SECTORS, BREADTH_OUT)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::breadth_data.json nahi bana: {e}")

    # Cap Performance (Large / Mid / Small): alag try
    try:
        caps.run(hist, CAP_MAP, CAP_OUT)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::cap_data.json nahi bana: {e}")

    # Mswings (Sector & Group Movers menu): alag try, screeners / gann fail ho to bhi chale
    try:
        mswings.run(hist, SECTORS, MSWINGS_OUT, LISTING, CAP_MAP)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::mswings_data.json nahi bana: {e}")

    # Persistent Momentum (CountTrue(c>c1, N) for 504/252/126/...): alag try, baaki pages ko na rokey
    try:
        persist.run(hist, SECTORS, PERSIST_OUT, CAP_MAP)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::persist_data.json nahi bana: {e}")

    # screeners: har run me dobara (sector_map.csv badli ho to naya mapping bhi lag jaye)
    # Strong Sector / Gann me dikkat aaye to bhi market monitor (data.json) ka kaam na rukey
    try:
        sp = screeners.run(hist, SECTORS, SCREENER_OUT, LISTING, FO_CSV, BAND_CSV, BAND_LOG)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::screener_data.json nahi bana: {e}")
        return
    try:
        gann.run(hist, sp, SECTORS, GANN_OUT)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::gann_data.json nahi bana: {e}")
    # stock charts: screener hits + Gann / Gap Up / BB stocks ke liye gann_history/h/SYMBOL.json (OHLCV)
    try:
        import charts
        syms = {h[2] for h in sp["hits"]}
        try:
            with open(GANN_OUT) as fh:
                gd = json.load(fh)
            for k in ("stocks", "gap", "bb"):
                for r in gd.get(k, []):
                    syms.add(r["s"] if "s" in r else r["o"]["s"])
        except Exception:
            pass
        charts.build(hist, syms, os.path.join(os.path.dirname(GANN_OUT), "gann_history", "h"))
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"::warning::chart data nahi bana: {e}")


def load_mm_csv():
    """Chartink Market Monitor export (Date, Mr 20, U4, D4, W20) -> {iso_date: {MR20,U4,D4,W20}}.
    Date format: 18th Nov'26. File na ho ya kharab ho to {} (tab bhavcopy wala calculation chalta hai)."""
    import re
    if not os.path.exists(MM_CSV):
        return {}
    try:
        df = pd.read_csv(MM_CSV, encoding="utf-8-sig")
        df.columns = [str(c).strip().lower().replace(" ", "") for c in df.columns]
        out = {}
        for _, r in df.iterrows():
            m = re.match(r"\s*(\d{1,2})\w*\s+([A-Za-z]{3})'(\d{2})", str(r["date"]))
            if not m:
                continue
            day = dt.datetime.strptime(f"{m.group(1)} {m.group(2)} 20{m.group(3)}", "%d %b %Y").date().isoformat()
            out[day] = {"MR20": round(float(r["mr20"]), 2), "U4": int(r["u4"]), "D4": int(r["d4"]), "W20": int(r["w20"])}
        print(f"Market_Monitor.csv: {len(out)} din ({min(out)} se {max(out)})")
        return out
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Market_Monitor.csv padh nahi paya, calculation use hoga: {e}")
        return {}


def _mm_changed(rows):
    """True agar Market_Monitor.csv ka koi din data.json se alag ho (ya data.json me ho hi na)."""
    cur = {r["date"]: r for r in rows}
    for day, v in load_mm_csv().items():
        r = cur.get(day)
        if r is None or any(r.get(k) != v[k] for k in ("MR20", "U4", "D4", "W20")):
            return True
    return False


def update_monitor(rows, hist, todo):
    base = [{k: r[k] for k in ("date", "MR20", "U4", "D4", "W20", "universe")} for r in rows]
    for day in todo:
        base.append(compute_day(hist, day))
        print("added", base[-1])
    # Chartink CSV jin dates ke liye hai, un dino ke numbers wahi (bhavcopy calculation ko override karta hai)
    mm = load_mm_csv()
    if mm:
        by = {r["date"]: r for r in base}
        for day, v in mm.items():
            by[day] = {"date": day, **v, "universe": by.get(day, {}).get("universe", 0)}
        base = [by[k] for k in sorted(by)]
    full = enrich(base)
    with open(DATA, "w") as f:
        json.dump({"updated": full[-1]["date"], "method": METHOD, "rows": full}, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
