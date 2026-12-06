"""RSI universal scan: market ke mood (regime) ke hisaab se daily / weekly / monthly RSI conditions badalna.

Idea: market gir raha ho, chop me ho ya chadh raha ho, har mood me alag RSI combo kaam karta hai.
 1. Regime (roz): aapke Market Monitor (data.json: MR20, U4, D4, W20 se bane regimes) se:
       WEAK = Oversold + Falling (3+ days) | CHOP = Chop | NEUTRAL = Neutral | STRONG = Overbought + Overextended.
    (data.json na mile to fallback: % liquid stocks jo 50-din SMA ke upar hain, 3 barabar hisse.)
 2. Har regime me ~900 RSI combos test: daily RSI (low..high), weekly RSI >= w, monthly RSI >= m (+ liquidity, close <= 5000).
 3. TRAIN (pehle 60% din) par best chunte hain, TEST (aakhri 40% din, naya data) par check karte hain.
 4. "Adaptive" scan = har din ke regime ka best combo. Isko ek fixed combo se compare karta hai.
Hit = signal-day close se agle 5 din me best High 13%+ / 20%+.

Chalane ka tareeka:  python rsi_regime.py     (GitHub: Actions > "RSI regime scan")
Output: rsi_regime_report.csv + screen par summary.
"""
import itertools
import os
import sys

import numpy as np
import pandas as pd

import backtest as B
import screeners as S
import tune as T

HERE = os.path.dirname(os.path.abspath(__file__))
D_LO = [0, 30, 40, 50, 60]
D_HI = [40, 50, 55, 60, 70, 80, 101]
W_MIN = [0, 50, 55, 60, 65]
M_MIN = [0, 50, 55, 60, 65]
MAX_STK_WK = 40          # selection: regime ke hafte me itne se zyada stocks nahi
MIN_13_WK = 2.0          # selection: regime ke hafte me kam se kam itne 13%+ stocks (train me)


MM_GROUP = {"Oversold": "weak", "Falling (3+ days)": "weak", "Chop": "chop", "Neutral": "neutral",
            "Overbought": "strong", "Overextended": "strong"}
ALL_REG = ("weak", "chop", "neutral", "strong")


def monitor_regimes(index):
    """data.json (Market Monitor) ke regime ko price-history ki dates par laata hai. Na mile to None."""
    import json
    path = os.path.join(HERE, "data.json")
    if not os.path.exists(path):
        return None
    try:
        rows = json.load(open(path, encoding="utf-8"))["rows"]
        m = {r["date"]: MM_GROUP.get(r.get("regime"), "na") for r in rows}
    except Exception as e:  # noqa: BLE001
        print("data.json padh nahi paya:", e)
        return None
    reg = pd.Series([m.get(d, "na") for d in index], index=index)
    return reg if (reg != "na").mean() > 0.8 else None


def regimes(F):
    base = F["liq"] & F["sma50"].notna()
    breadth = ((F["aC"] > F["sma50"]) & base).sum(axis=1) / base.sum(axis=1).replace(0, np.nan) * 100
    reg = monitor_regimes(F["aC"].index)
    if reg is not None:
        print("Regime source: Market Monitor (data.json)")
        return breadth, reg, ALL_REG
    ok = breadth.notna()
    q1, q2 = np.nanpercentile(breadth[ok], [33.3, 66.7])
    reg = pd.Series(np.where(breadth <= q1, "weak", np.where(breadth >= q2, "strong", "chop")), index=breadth.index)
    reg[~ok] = "na"
    print(f"Regime source: breadth fallback (weak <= {q1:.0f}%, chop {q1:.0f}-{q2:.0f}%, strong >= {q2:.0f}%)")
    return breadth, reg, ("weak", "chop", "strong")


def metrics(sig, R5v, day_mask):
    """sig/R5v numpy (days x stocks), day_mask bool (days). Weekly rates = un dino ke hisaab se."""
    r = R5v[day_mask]
    s = sig[day_mask] & np.isfinite(r)
    days = int(np.isfinite(r).any(axis=1).sum())
    weeks = max(days, 1) / 5
    n = int(s.sum())
    o = int(((r >= 13) & s).sum())
    rd = int(((r >= 20) & s).sum())
    return {"days": days, "stk_wk": round(n / weeks, 1), "13_wk": round(o / weeks, 2), "red_wk": round(rd / weeks, 2),
            "13_pct": round(o / n * 100, 1) if n else np.nan, "red_pct": round(rd / n * 100, 1) if n else np.nan}


def main():
    F = T.load()
    n = len(F["aC"])
    split = int(n * T.TRAIN_FRAC)
    breadth, reg, REG = regimes(F)
    print(f"history: {n} din | aaj ka regime: {reg.iloc[-1].upper()}  (breadth {float(breadth.iloc[-1]):.0f}% stocks > 50DMA)", flush=True)
    train = np.arange(n) < split
    test = ~train
    rv = reg.values
    masks = {k: (rv == k) for k in REG}
    REG = tuple(k for k in REG if (masks[k] & train).sum() >= 30 and (masks[k] & test).sum() >= 15)   # bahut kam din wala regime chhod do
    for k in REG:
        print(f"  {k}: train {int((masks[k] & train).sum())} din, test {int((masks[k] & test).sum())} din")
    R5v = F["R5"].values
    rsi_d, rsi_w, rsi_m = F["rsi_d"].values, F["rsi_w"].values, F["rsi_m"].values
    base = (F["liq"] & (F["close"] <= 5000)).values

    rows, sigs = [], {}
    combos = [(a, b, w, m) for a, b, w, m in itertools.product(D_LO, D_HI, W_MIN, M_MIN) if b > a + 5]
    print(len(combos), "RSI combos x 3 regimes...", flush=True)
    for (a, b, w, m) in combos:
        sig = base & (rsi_d >= a) & (rsi_d < b) & (rsi_w >= w) & (rsi_m >= m)
        sigs[(a, b, w, m)] = sig
        row = {"d_lo": a, "d_hi": b, "w_min": w, "m_min": m}
        for k in REG:
            for nm, dm in (("train", masks[k] & train), ("test", masks[k] & test)):
                for key, v in metrics(sig, R5v, dm).items():
                    row[f"{k}_{nm}_{key}"] = v
        for nm, dm in (("train", train), ("test", test)):
            for key, v in metrics(sig, R5v, dm).items():
                row[f"all_{nm}_{key}"] = v
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "rsi_regime_report.csv"), index=False)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300)

    best = {}
    for k in REG:
        c = df[(df[f"{k}_train_stk_wk"] <= MAX_STK_WK) & (df[f"{k}_train_13_wk"] >= MIN_13_WK)]
        if not len(c):   # constraint koi pass na kare to dheela: sirf stocks/hafta limit rakhte hain
            print(f"({k}: MIN_13_WK pass nahi hua, sirf MAX_STK_WK ke saath best dikha rahe hain)")
            c = df[(df[f"{k}_train_stk_wk"] <= MAX_STK_WK) & (df[f"{k}_train_stk_wk"] > 0)]
        c = c.sort_values([f"{k}_train_13_pct", f"{k}_train_red_pct"], ascending=False)
        cols = ["d_lo", "d_hi", "w_min", "m_min"] + [f"{k}_{p}_{x}" for p in ("train", "test") for x in ("stk_wk", "13_wk", "13_pct", "red_pct")]
        print(f"\n===== {k.upper()} market: best RSI combos (train me chuni, test me verify) =====")
        print(c.head(8)[cols].to_string(index=False) if len(c) else "koi combo constraint pass nahi kari (MAX_STK_WK / MIN_13_WK dheele karo)")
        if len(c):
            best[k] = tuple(int(c.iloc[0][x]) for x in ("d_lo", "d_hi", "w_min", "m_min"))
        cur = df[(df.d_lo == 0) & (df.d_hi == 60) & (df.w_min == 60) & (df.m_min == 60)]
        if len(cur):
            print("(reference: Reversal jaisa  daily<60, weekly>=60, monthly>=60 ->", {x: cur.iloc[0][f"{k}_test_{x}"] for x in ("stk_wk", "13_pct", "red_pct")}, "test)")

    # Adaptive scan vs ek fixed combo (test period)
    if len(best) == len(REG) and len(REG) >= 2:
        adapt = np.zeros_like(base)
        for k in REG:
            adapt |= sigs[best[k]] & masks[k][:, None]
        fixed_key = df[(df.all_train_stk_wk <= MAX_STK_WK)].sort_values("all_train_13_pct", ascending=False).iloc[0]
        fk = tuple(int(fixed_key[x]) for x in ("d_lo", "d_hi", "w_min", "m_min"))
        print("\n===== ADAPTIVE (regime ke hisaab se badalta) vs FIXED (ek hi combo) =====")
        print("adaptive combos (d_lo, d_hi, w_min, m_min):", {k: best[k] for k in REG})
        print("fixed best combo:", fk)
        allv = np.ones(n, bool)
        for nm, sg in (("adaptive", adapt), ("fixed", sigs[fk])):
            for pn, dm in (("train", train), ("test", test)):
                print(f"{nm:9s} {pn:5s}", metrics(sg, R5v, dm))
        today = reg.iloc[-1]
        if today in best:
            print(f"\nAAJ regime = {today.upper()}  ->  scan: daily RSI {best[today][0]}-{best[today][1]}, weekly >= {best[today][2]}, monthly >= {best[today][3]}")
    print("\nSaved: rsi_regime_report.csv")


if __name__ == "__main__":
    main()
