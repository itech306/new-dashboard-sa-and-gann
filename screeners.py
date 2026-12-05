"""Screener engine: 8 Chartink-style screeners + cool-off + sector join -> screener_data.json.

Input  : per-stock daily history (date, symbol, open, high, low, close, prev_close, volume, turnover)
         from update.py (history.csv.gz) and sector_map.csv (your manual sector/industry file).
Output : screener_data.json, read by screeners.html.

Screeners (conditions copied from the Chartink queries):
  d4      4% gain, daily           no cool-off (har din ki har hit dikhti hai)
  mb      MB (Momentum Burst)      no cool-off; cash stocks 4%+ / F&O stocks 0.5%+ with range expansion (neeche dekho)
  pb      PB                       no cool-off; Chartink query (EMA50 trend + range contraction + liquidity)
  rb      RB (Repeat Burst)        no cool-off; pichle 2 saal me 6 din me 25%+ (20-50% page par chun sakte ho) ki rally kam se kam 3 baar, liquidity 20 cr+ (10 / 20 / 50 cr)
  sgb     SG Babies                no cool-off; Chartink query (1.8x/1.19x/1.05x trend + range contraction + liquidity)
  bra     Breakout Retest A        no cool-off; RSI pullback + range contraction + pichle 3-7 din me 320-din closing high (RSI>70)
  brb     Breakout Retest B        no cool-off; A jaisa hi, bina breakout wali shart ke
  dep     Delayed EP               no cool-off; gap up 3%+, volume 3x, liquidity (condition toggles ke saath)
  ct      CT                       no cool-off; 65-din +5%, range contraction, turnover surge (condition toggles ke saath)
  rev     Reversal                 no cool-off; daily RSI<55 + weekly/monthly RSI>60 + Close<=5000 (condition toggles ke saath)
  m14     50% in 14 days           cool-off 14 trading days
  m2      50% in 2 months (40d)    cool-off 40 trading days
  w5_20   20% in 5 days            cool-off 5 trading days
  w5_13   13% in 5 days            cool-off 5 trading days
  wk13    13% in a week            sirf completed week (Friday), cool-off 1 week
  wk20    20% in a week            sirf completed week (Friday), cool-off 1 week

Cool-off rule: jis din stock pehli baar dikhta hai, wahi se cool-off shuru. Agle N periods
tak wo stock us screener me dobara nahi dikhta (chahe raw condition true rahe). N periods
ke baad hi dobara dikh sakta hai. Cool-off sirf dikhaye gaye hits se ginta hai.
"""
import csv
import datetime as dt
import json
import os

import numpy as np
import pandas as pd

MIN_PRICE = 20
WEEK_MIN_PERIODS = 10   # weekly volume SMA(50) ke liye kam se kam itne weeks ka data
IPO_DAYS = 365          # itne din ke andar listed stock "IPO" maana jaata hai
BR_A_FIX_7D = False     # Breakout Retest A: True = 7 days ago wali line me bhi 7 days ago Close ka Max(320) (query ka typo theek)
IPO_RELAX_SMA = False   # True: SMA50 ke liye sirf 10 din ka data bhi chalega (naye IPO ke liye)
KEEP_DAYS = 100         # screener_data.json me itne calendar days ke hits rakhte hain
TOGGLE_MAX_MISS = 1     # Delayed EP / CT / Reversal: itne condition-groups fail hone par bhi row json me jaati hai
                        # (page par itne hi groups OFF karne par poora result milta hai; 2 karoge to json bhari hogi)

# RB (Repeat Burst): jin stocks ne pichle 2 saal me baar-baar 6 din me 25%+ ki rally di
RB_MIN_RETURN = 25      # default filter: 6 trading din me kam se kam 25% (close / close 6 din pehle - 1)
RB_THRESHOLDS = (20, 25, 30, 40, 50)   # page par chunne ke options (%); har ek ke liye alag ginti json me jaati hai
RB_WINDOW = 6           # rally ka window (trading days)
RB_MIN_BURSTS = 3       # kam se kam itni alag-alag rallies
RB_GAP_DAYS = 10        # 2 rallies ke beech kam se kam itne trading din
RB_LOOKBACK = 500       # ~2 saal (trading days)
RB_LIQ_CR = 20          # default filter: Close x Volume > 20 cr YA SMA20(Close x Volume) > 20 cr (PB / SG Babies jaisa)
RB_LIQ_BASE_CR = 10     # json me itni liquidity wale stocks aate hain, page par 10 / 20 / 50 cr chun sakte ho

SCREENERS = [
    {"id": "d4",    "name": "4% Gain (Daily)",  "short": "4% Daily",      "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "mb",    "name": "MB",              "short": "MB",            "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "pb",    "name": "PB",             "short": "PB",            "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "sgb",   "name": "SG Babies",      "short": "SG Babies",     "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "rb",    "name": "RB (Repeat Burst)", "short": "RB",          "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "bra",   "name": "Breakout Retest A", "short": "Breakout Retest A", "cooloff": 0, "unit": "day", "kind": "daily"},
    {"id": "brb",   "name": "Breakout Retest B", "short": "Breakout Retest B", "cooloff": 0, "unit": "day", "kind": "daily"},
    {"id": "dep",   "name": "Delayed EP",      "short": "Delayed EP",    "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "ct",    "name": "CT",              "short": "CT",            "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "rev",   "name": "Reversal",        "short": "Reversal",      "cooloff": 0,  "unit": "day",  "kind": "daily"},
    {"id": "w5_20", "name": "20% in 5 Days",    "short": "20% in 5 Days", "cooloff": 5,  "unit": "day",  "kind": "cool"},
    {"id": "w5_13", "name": "13% in 5 Days",    "short": "13% in 5 Days", "cooloff": 5,  "unit": "day",  "kind": "cool"},
    {"id": "m14",   "name": "50% in 14 Days",   "short": "50% in 14 Days", "cooloff": 14, "unit": "day",  "kind": "cool"},
    {"id": "m2",    "name": "50% in 2 Months",  "short": "50% in 2 Months", "cooloff": 40, "unit": "day",  "kind": "cool"},
    {"id": "wk13",  "name": "13% in a Week",   "short": "13% in a Week", "cooloff": 1,  "unit": "week", "kind": "week"},
    {"id": "wk20",  "name": "20% in a Week",   "short": "20% in a Week", "cooloff": 1,  "unit": "week", "kind": "week"},
]


def cooloff(hit: pd.DataFrame, n: int) -> pd.DataFrame:
    """Keep a hit only if the stock was not shown in the previous n rows."""
    if n <= 0:
        return hit
    h = hit.values
    out = np.zeros_like(h, dtype=bool)
    last = np.full(h.shape[1], -10**9)
    for i in range(h.shape[0]):
        ok = h[i] & ((i - last) > n)
        out[i] = ok
        last = np.where(ok, i, last)
    return pd.DataFrame(out, index=hit.index, columns=hit.columns)


def build_toggle(groups):
    """groups = [("and" | "or", [bool_df, ...]), ...]  (groups AND hote hain, group ke andar leaves and / or).
    Returns (candidate_df, mask_df):
      candidate_df = stock-din jo kam se kam (len(groups) - TOGGLE_MAX_MISS) groups pass karta hai
      mask_df      = int bitmask, har leaf ek bit (groups ke order me, bit 0 = pehla leaf)."""
    mask, bit, passed = 0, 0, []
    for op, leaves in groups:
        g = None
        for leaf in leaves:
            leaf = leaf.fillna(False).astype(bool)
            mask = mask + leaf.astype(np.int64) * (1 << bit)
            bit += 1
            g = leaf if g is None else ((g | leaf) if op == "or" else (g & leaf))
        passed.append(g)
    miss = sum((~g).astype(int) for g in passed)
    return miss <= TOGGLE_MAX_MISS, mask


def load_sectors(path):
    m = {}
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = (r.get("Security Id") or "").strip().upper()
                if k:
                    m[k] = ((r.get("Industry New Name") or "").strip(), (r.get("ISubgroup Name") or "").strip(),
                            parse_date(r.get("Listing Date")))
    return m


def parse_date(v):
    """'08-JAN-2024', '2024-01-08' ya '08/01/2024' -> 'YYYY-MM-DD' (nahi samjha to '')."""
    v = (v or "").strip()
    for f in ("%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(v.title() if "%b" in f else v, f).date().isoformat()
        except ValueError:
            pass
    return ""


def load_fo(path):
    """fo_list.csv (symbol) - update.py NSE ki F&O lot-size file se banata hai."""
    out = set()
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = (r.get("symbol") or "").strip().upper()
                if k:
                    out.add(k)
    return out


def load_band(path):
    """price_band.csv (symbol,band) - sirf 2 ya 5 (% circuit) wale stocks rakhte hain."""
    m = {}
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = (r.get("symbol") or "").strip().upper()
                try:
                    b = int(float(r.get("band")))
                except (TypeError, ValueError):
                    continue
                if k and b in (2, 5):
                    m[k] = b
    return m


def load_band_changes(path, cutoff):
    """band_changes.csv (date,symbol,old,new) -> [[date, symbol, old, new], ...] cutoff ke baad ke."""
    out = []
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    d, s, o, n = r["date"].strip(), r["symbol"].strip(), int(float(r["old"])), int(float(r["new"]))
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
                if d >= cutoff and s:
                    out.append([d, s, o, n])
    return sorted(out)


def load_listing(path):
    """listing_dates.csv (symbol,listing_date) - update.py NSE ki EQUITY_L.csv se banata hai."""
    m = {}
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = (r.get("symbol") or "").strip().upper()
                d = parse_date(r.get("listing_date"))
                if k and d:
                    m[k] = d
    return m


def rsi_wilder(c: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """RSI(14), Wilder smoothing (Chartink jaisa). c = close pivot (date x symbol)."""
    d = c.diff()
    up, dn = d.clip(lower=0), (-d).clip(lower=0)
    au = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    ad = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + au / ad.replace(0, np.nan))


def period_rsi(close: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Weekly / Monthly RSI(14), har trading din par. Chalta hua (adhura) week/month bhi ginta hai
    (Chartink me bhi current candle count hoti hai). rule: 'W-FRI' ya 'M'."""
    idx = pd.to_datetime(close.index)
    per = idx.to_period(rule)
    pc = close.groupby(per).last()            # har period ka last close (aaj tak)
    r = rsi_wilder(pc, 14)
    return pd.DataFrame(r.reindex(per).values, index=close.index, columns=close.columns)


def compute_hits(hist: pd.DataFrame, fo_set=None):
    """Return {screener_id: (shown_bool_df, pct_df)} plus the list of dates."""
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index()
         for c in ["open", "high", "low", "close", "prev_close", "turnover", "volume"]}
    close, prev, turn = P["close"], P["prev_close"], P["turnover"]

    # split / bonus adjustment (same method as update.py)
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    aO, aH, aL, aC = (P[k] * factor for k in ("open", "high", "low", "close"))

    t20 = turn.rolling(20, min_periods=20).mean()
    # NOTE: naye IPO ke paas 50 din ka data nahi hota, isliye 4% screener me wo pehle ~50 din nahi aate
    # (Chartink me bhi yahi hota hai). IPO_RELAX_SMA=True karne par ye rok hat jaati hai.
    t50 = turn.rolling(50, min_periods=(10 if IPO_RELAX_SMA else 50)).mean()
    liquid = (close > MIN_PRICE) & (t20 > 3e7)
    res = {}

    # 1) 4% gain, daily, no cool-off. 4.99-5.01% moves (5% circuit stocks) are excluded.
    pct = (close - prev) / prev * 100
    d4 = (close > prev * 1.04) & (close > MIN_PRICE) & (t50 > 3e7) & ~((pct >= 4.99) & (pct <= 5.01))
    res["d4"] = (cooloff(d4, 0), pct)

    # 1b) MB (Momentum Burst), Chartink query, no cool-off. Dono groups ke liye common:
    #     Range expansion = |Open-Close| / |1 candle ago Open-Close| * 100 >= 100   (aaj ki body >= kal ki body)
    #     Close Range %   = (Close-Low) / (High-Low) * 100 >= 80
    #     1 day ago % change <= 2  aur  2 days ago % change <= 2     (pichle 2 din shaant)
    #     Close <= 5000  aur  Close * Volume / 1 crore > 20          (turnover 20 cr se zyada)
    #   Cash group (stock F&O me nahi): Daily % change >= 4  aur  Volume >= kal ka Volume
    #   Futures group (stock F&O me):   Daily % change >= 0.5
    #   Futures segment ka data nahi hai, isliye F&O stocks par bhi cash OHLC / volume use hota hai.
    vol = P["volume"]
    body = (aO - aC).abs()
    rexp = body / body.shift(1).replace(0, np.nan) * 100
    crng = (aC - aL) / (aH - aL).replace(0, np.nan) * 100
    mb_base = ((rexp >= 100) & (crng >= 80) & (pct.shift(1) <= 2) & (pct.shift(2) <= 2)
               & (close <= 5000) & (close * vol / 1e7 > 20))
    fo_cols = np.array([str(c).upper() in (fo_set or set()) for c in close.columns])
    fo_mask = pd.DataFrame(np.broadcast_to(fo_cols, close.shape), index=close.index, columns=close.columns)
    mb_cash = mb_base & (pct >= 4) & (vol >= vol.shift(1))
    mb_fut = mb_base & (pct >= 0.5)
    res["mb"] = (cooloff(mb_fut.where(fo_mask, mb_cash), 0), pct)


    # 1c) PB + SG Babies (Chartink queries, daily, no cool-off). R = High - Low (split adjusted).
    #     Chartink Min(n, x)/Max(n, x) = pichle n candles (aaj samet).
    #     Dono ka liquidity: Close*Volume/1 crore > 20  YA  SMA(Close*Volume, 20) > 20 crore.
    R = aH - aL
    mn15, mx15 = R.rolling(15, min_periods=15).min(), R.rolling(15, min_periods=15).max()
    mn5, mx5r = R.rolling(5, min_periods=5).min(), R.rolling(5, min_periods=5).max()
    cv = close * vol
    liq_pbs = (cv / 1e7 > 20) | (cv.rolling(20, min_periods=20).mean() > 2e8)
    # PB: Count(40, Close > EMA(Close,50)) >= 30
    #     (R - Min15(R)) * 5 < Max15(R) - Min5(R)            [aaj]
    #     YA  (upar wali aaj ki shart  AUR  (R1 - Min15(R)1) * 5 < Max5(R)1 - Min15(R)1  [kal])
    ema50 = aC.ewm(span=50, adjust=False, min_periods=50).mean()
    cnt40 = (aC > ema50).rolling(40, min_periods=40).sum()
    pb_a = (R - mn15) * 5 < (mx15 - mn5)
    pb_b = (R.shift(1) - mn15.shift(1)) * 5 < (mx5r.shift(1) - mn15.shift(1))
    pb = (cnt40 >= 30) & (pb_a | (pb_a & pb_b)) & liq_pbs
    res["pb"] = (cooloff(pb, 0), pct)
    # SG Babies: Close >= 1.8*Min(252,Low)  YA  Close >= 1.19*Close[126 din pehle]  YA  Close >= 1.05*Close[65 din pehle]
    #     (R - Min15(R)) * 5 < Max15(R) - Min15(R)           [aaj]
    #     YA  (upar wali aaj ki shart  AUR  yahi shart kal ke liye)
    trend = ((aC >= 1.8 * aL.rolling(252, min_periods=252).min()) | (aC >= 1.19 * aC.shift(126))
             | (aC >= 1.05 * aC.shift(65)))
    sg_a = (R - mn15) * 5 < (mx15 - mn15)
    sg_b = sg_a.shift(1, fill_value=False).astype(bool)
    sgb = trend & (sg_a | (sg_a & sg_b)) & liq_pbs
    res["sgb"] = (cooloff(sgb, 0), pct)

    # 1d) RB (Repeat Burst), daily snapshot, no cool-off. Stock us din dikhta hai jab:
    #     - pichle RB_LOOKBACK (~2 saal) trading dino me kam se kam RB_MIN_BURSTS alag rallies ho chuki hon
    #       (rally = close >= RB_WINDOW din pehle ke close ka 1.25x; 2 rallies ke beech >= RB_GAP_DAYS din)
    #     - liquidity: Close x Volume > 20 cr YA SMA20(Close x Volume) > 20 cr  (PB / SG Babies wali)
    #     Rally ginti split / bonus adjusted close par hoti hai. Greedy chain poori history par ek baar chalti hai
    #     (cooloff() wahi karta hai: gap ke andar wali rally ginti nahi hoti), phir har din ke liye pichle 500 din ki ginti.
    #     Move column = last rally ka 6-din ka return %; rb_info me (bursts, last burst date) page ke tag ke liye.
    #     Page par 3 filter hain (Min burst %, Min bursts, Liquidity cr); har % option ki alag ginti json me jaati hai.
    rb_ret = aC / aC.shift(RB_WINDOW) - 1
    rb_L = pd.DataFrame(np.fmax(cv.values, cv.rolling(20, min_periods=20).mean().values),
                        index=cv.index, columns=cv.columns) / 1e7     # max(aaj ka turnover, 20-din avg), crore
    rb_cnt, rb_last, rb_lret = {}, {}, {}
    for t in RB_THRESHOLDS:
        b = cooloff(rb_ret >= t / 100, RB_GAP_DAYS - 1)
        rb_cnt[t] = b.astype(int).rolling(RB_LOOKBACK, min_periods=1).sum()
        pos = np.where(b.values, np.arange(len(b))[:, None], np.nan)
        rb_last[t] = pd.DataFrame(pos, index=b.index, columns=b.columns).ffill()   # index of the latest burst
        rb_lret[t] = rb_ret.where(b).ffill() * 100                                 # its 6-day return %
    any_ok = pd.DataFrame(False, index=cv.index, columns=cv.columns)
    for t in RB_THRESHOLDS:
        any_ok |= rb_cnt[t] >= RB_MIN_BURSTS
    rb = any_ok & (rb_L >= RB_LIQ_BASE_CR)
    res["rb"] = (cooloff(rb, 0), rb_lret[RB_MIN_RETURN])
    rb_info = {"cnt": rb_cnt, "last": rb_last, "ret": rb_lret, "L": rb_L, "dates": list(close.index)}

    # 1e) Breakout Retest A / B (Chartink queries, daily, no cool-off).
    #     Common (A aur B dono):
    #       Daily RSI(14) < 65,  Weekly RSI(14) > 60,  Monthly RSI(14) > 60
    #       Liquidity (koi ek): Close*Volume/1 crore > 10  YA  SMA(Close*Volume, 20) > 10 crore
    #       Range contraction (R = High-Low): (R - Min15(R)) * 5 < Max15(R) - Min5(R)  [aaj]
    #                         YA (wahi aaj ki shart AUR (R1 - Min15(R)1) * 5 < Max5(R)1 - Min15(R)1  [kal])
    #     Sirf A me extra: pichle 3..7 din me se koi ek din k aisa ho ki us din
    #         RSI(14) > 70  AUR  Close >= Max(320, Close)   (320 din ka closing high)
    #       (Chartink query me 7 days ago wali line me "Max(320, 3 days ago Close)" likha hai, wahi literal rakha hai;
    #        BR_A_FIX_7D = True karne par ye 7 days ago Close ke hisaab se hoga, baaki 3-6 jaisa.)
    rsi_d = rsi_wilder(aC, 14)
    rsi_w = period_rsi(aC, "W-FRI")
    rsi_m = period_rsi(aC, "M")
    br_liq = (cv / 1e7 > 10) | (cv.rolling(20, min_periods=20).mean() > 1e8)
    br_a_rng = (R - mn15) * 5 < (mx15 - mn5)
    br_b_rng = (R.shift(1) - mn15.shift(1)) * 5 < (mx5r.shift(1) - mn15.shift(1))
    br_core = (rsi_d < 65) & (rsi_w > 60) & (rsi_m > 60) & br_liq & (br_a_rng | (br_a_rng & br_b_rng))
    hi320 = aC.rolling(320, min_periods=320).max()          # Max(320, Close), aaj samet
    hi320_3 = hi320.shift(3)                                 # Max(320, 3 days ago Close) (series shift)
    brk_any = pd.DataFrame(False, index=close.index, columns=close.columns)
    for k in (3, 4, 5, 6, 7):
        ref = hi320.shift(k) if (k < 7 or BR_A_FIX_7D) else hi320_3.shift(k)
        brk_any |= (rsi_d.shift(k) > 70) & (aC.shift(k) >= ref)
    res["bra"] = (cooloff(br_core & brk_any, 0), pct)
    res["brb"] = (cooloff(br_core, 0), pct)

    # 1f) Delayed EP / CT / Reversal (Chartink queries, daily, no cool-off), har condition ke on/off toggle ke saath.
    #     Page par har condition ka switch hai. Isliye sirf "saari conditions pass" wali rows nahi, balki wo rows bhi
    #     JSON me jaati hain jo kam se kam (groups - TOGGLE_MAX_MISS) condition-groups pass karti hain, aur har row ke saath
    #     ek bitmask (har condition ka pass/fail, order neeche ki list jaisa, index.html ke CND se match hona chahiye).
    #     Page toggles ke hisaab se rows filter karta hai: sab ON = bilkul Chartink jaisa.
    cv20 = cv.rolling(20, min_periods=20).mean()
    cv10 = cv.rolling(10, min_periods=10).mean()
    liq_avg = cv20 > 2e8                 # SMA(Close*Volume, 20) > 20 cr
    liq_day = cv / 1e7 > 10              # Min(1, Close*Volume / 1 cr) > 10  (= aaj ka turnover > 10 cr)
    masks = {}

    def toggle_screener(sid, groups):
        cand, m = build_toggle(groups)
        res[sid] = (cooloff(cand, 0), pct)
        masks[sid] = m

    # Delayed EP: groups = [gap up] AND [volume 3x] AND [liquidity: avg OR today]
    toggle_screener("dep", [
        ("and", [aO > aC.shift(1) * 1.03]),                                    # Open > 1 day ago Close * 1.03
        ("and", [vol > vol.rolling(10, min_periods=10).mean() * 3]),           # Volume > SMA(Volume,10) * 3
        ("or",  [liq_avg, liq_day]),
    ])
    # CT: groups = [65-day +5%] AND [liquidity] AND [range contraction] AND [turnover surge: 63d-high OR 15d-high]
    # (Chartink me contraction ke andar "aaj ki shart YA (aaj ki shart AUR kal ki shart)" hai, jo math me sirf "aaj ki shart" hi hai)
    ct_rng = (R - mn15) * 5 < (mx15 - mn5)
    ct_t63 = (cv20 >= cv20.rolling(63, min_periods=63).max()).astype(int).rolling(10, min_periods=10).sum() >= 3
    ct_t15 = (cv10 >= cv10.rolling(15, min_periods=15).max()).astype(int).rolling(10, min_periods=10).sum() >= 3
    toggle_screener("ct", [
        ("and", [aC >= 1.05 * aC.shift(65)]),                                  # Close >= 1.05 * 65 days ago Close
        ("or",  [liq_avg, liq_day]),
        ("and", [ct_rng]),
        ("or",  [ct_t63, ct_t15]),
    ])
    # Reversal: groups = [RSI d<55] AND [RSI w>60] AND [RSI m>60] AND [Close<=5000] AND [liquidity]
    toggle_screener("rev", [
        ("and", [rsi_d < 55]),
        ("and", [rsi_w > 60]),
        ("and", [rsi_m > 60]),
        ("and", [close <= 5000]),
        ("or",  [liq_avg, liq_day]),
    ])

    # 2) 50% in 14 days: close / lowest low of last 14 days >= 1.5
    low14 = aL.rolling(14, min_periods=14).min()
    m14 = (aC / low14 >= 1.5) & liquid
    res["m14"] = (cooloff(m14, 14), (aC / low14 - 1) * 100)

    # 3) 50% in 2 months: close >= close 40 trading days ago * 1.5, avg turnover(20d) >= 15 cr
    m2 = (t20 >= 1.5e8) & (aC >= aC.shift(40) * 1.5) & (close > MIN_PRICE)
    res["m2"] = (cooloff(m2, 40), (aC / aC.shift(40) - 1) * 100)

    # 4/5) 20% / 13% in 5 days: highest close of last 5 days >= close 5 days ago * 1.20 / 1.13
    max5 = aC.rolling(5, min_periods=5).max()
    for sid, mult in (("w5_20", 1.20), ("w5_13", 1.13)):
        h = (max5 >= aC.shift(5) * mult) & liquid
        res[sid] = (cooloff(h, 5), (max5 / aC.shift(5) - 1) * 100)

    # 6/7) weekly: completed weeks only (week ends Friday). Evaluated on the week's last trading day.
    dates = list(close.index)
    latest = dt.date.fromisoformat(dates[-1])
    wk = pd.to_datetime(pd.Series(dates)).dt.to_period("W-FRI").values
    g = lambda df, how: getattr(df.groupby(wk), how)()
    wo, wh = g(aO, "first"), g(aH, "max")
    wt, wclose = g(turn, "sum"), g(close, "last")
    wend = pd.Series(dates).groupby(wk).last()
    wt50 = wt.rolling(50, min_periods=WEEK_MIN_PERIODS).mean()
    wk_liquid = (wclose < 10000) & (wt50 / 5 / 1e7 > 3)
    complete = pd.Series([p.end_time.date() <= latest for p in wo.index], index=wo.index)
    for sid, mult in (("wk13", 1.13), ("wk20", 1.20)):
        h = (wh > wo * mult) & wk_liquid
        h = h.loc[complete]
        p = ((wh / wo - 1) * 100).loc[complete]
        shown = cooloff(h, 1)
        idx = wend.loc[shown.index].values
        shown.index = idx
        p.index = idx
        res[sid] = (shown, p)
    # extra columns for the page filters: raw close and 50-day avg turnover (crore), same basis as Gap Up
    extra = {"close": close, "t50cr": turn.rolling(50, min_periods=20).mean() / 1e7, "rb": rb_info, "masks": masks}
    return res, dates, extra


def run(hist: pd.DataFrame, sector_csv: str, out_path: str, listing_csv: str = None,
        fo_csv: str = None, band_csv: str = None, band_log_csv: str = None):
    fo_set = load_fo(fo_csv)
    res, dates, extra = compute_hits(hist, fo_set)
    sectors = load_sectors(sector_csv)
    listing = load_listing(listing_csv)
    band_map = load_band(band_csv)
    hist_syms = set(hist["symbol"].unique())
    first_seen = hist.groupby("symbol")["date"].min()
    hist_start = dates[0]
    early = (dt.date.fromisoformat(hist_start) + dt.timedelta(days=10)).isoformat()
    latest = dates[-1]
    cutoff = (dt.date.fromisoformat(latest) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    hits, used = [], set()
    for sid, (shown, pct) in res.items():
        sub = shown.loc[shown.index >= cutoff]
        r, c = np.nonzero(sub.values)
        for i, j in zip(r, c):
            day, sym = sub.index[i], sub.columns[j]
            v = pct.loc[day, sym]
            c, t = extra["close"].at[day, sym], extra["t50cr"].at[day, sym]
            # [date, screener, symbol, move %, close on that day, 50d avg turnover in cr]  (rb: + bursts[], last burst date[], last burst %[], liquidity cr)
            row = [day, sid, sym, None if pd.isna(v) else round(float(v), 1),
                   None if pd.isna(c) else round(float(c), 2), None if pd.isna(t) else round(float(t), 1)]
            if sid == "rb":
                # + [bursts per RB_THRESHOLDS, last burst date per threshold, last burst % per threshold, liquidity cr]
                rbi, cn, ld, lr = extra["rb"], [], [], []
                for t in RB_THRESHOLDS:
                    li, rv = rbi["last"][t].at[day, sym], rbi["ret"][t].at[day, sym]
                    cn.append(int(rbi["cnt"][t].at[day, sym]))
                    ld.append(rbi["dates"][int(li)] if not pd.isna(li) and cn[-1] else None)
                    lr.append(round(float(rv), 1) if not pd.isna(rv) and cn[-1] else None)
                if row[3] is None:
                    row[3] = next((x for x in lr if x is not None), 0)
                row += [cn, ld, lr, round(float(rbi["L"].at[day, sym]), 1)]
            elif sid in extra["masks"]:
                row.append(int(extra["masks"][sid].at[day, sym]))   # condition pass/fail bitmask (page toggles ke liye)
            hits.append(row)
            used.add(sym)
    hits.sort(key=lambda x: (x[0], x[1], x[2]))
    sec = {}
    for s in sorted(used):
        ind, sub, ld = (list(sectors.get(s.upper(), ["", "", ""])) + ["", "", ""])[:3]
        # listing date: 1) sector_map.csv "Listing Date"  2) NSE EQUITY_L.csv  3) history me pehla din
        ld = ld or listing.get(s.upper(), "")
        if not ld and s in first_seen.index and first_seen[s] > early:
            ld = first_seen[s]
        sec[s] = [ind, sub, ld]
    # IPO (last 1 year) toggle Gann / Gap Up / BB pages par bhi chalta hai, wahan ke stocks screener hit me
    # nahi hote, isliye har symbol ki listing date alag se (sirf recent listings, file chhoti rehti hai)
    ipo_from = (dt.date.fromisoformat(latest) - dt.timedelta(days=IPO_DAYS + KEEP_DAYS + 30)).isoformat()
    lst = {}
    for s in sorted(hist_syms):
        ld = (list(sectors.get(s.upper(), ["", "", ""])) + [""])[2] or listing.get(s.upper(), "")
        if not ld and s in first_seen.index and first_seen[s] > early:
            ld = first_seen[s]
        if ld and ld >= ipo_from:
            lst[s] = ld
    # Tools > Sector Mapping: sector_map.csv ke saare Industry -> Subgroups (Claude ko same spelling dene ke liye)
    grp_map = {}
    for _ind, _sub, _ld in sectors.values():
        if _ind and _sub:
            grp_map.setdefault(_ind, set()).add(_sub)
    grp_map = {k: sorted(v) for k, v in sorted(grp_map.items())}
    unmapped = sorted(s for s, v in sec.items() if not v[0])
    payload = {
        "updated": latest,
        "ipo_days": IPO_DAYS,
        "demo": False,
        "screeners": SCREENERS,
        "cn_miss": TOGGLE_MAX_MISS,
        "dates": [d for d in dates if d >= cutoff],
        "sectors": sec,
        # F&O + 2%/5% circuit: saare listed symbols (screener, Gann aur Gap Up teeno pages ke liye)
        "fo": sorted(s for s in hist_syms if s.upper() in fo_set),
        "band": {s: band_map[s.upper()] for s in sorted(hist_syms) if s.upper() in band_map},
        "listing": lst,
        "groups": grp_map,
        "unmapped": unmapped,
        "band_changes": load_band_changes(band_log_csv, (dt.date.fromisoformat(latest) - dt.timedelta(days=200)).isoformat()),  # [date, symbol, old %, new %]; 0 = no band
        "hits": hits,
    }
    with open(out_path, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"screener_data.json: {len(hits)} hits, {len(unmapped)} unmapped symbols, "
          f"{len(payload['fo'])} F&O, {len(payload['band'])} circuit-band (2/5%), {len(payload['band_changes'])} band changes")
    return payload
