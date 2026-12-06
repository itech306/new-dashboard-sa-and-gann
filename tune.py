"""Tune: Delayed EP / Reversal / CT ke thresholds badal ke dekhta hai ki kaun si setting
   kam stocks / hafta + 13%+ in 5d aur 20%+ in 5d ka zyada hit rate deti hai.

Chalane ka tareeka:  python tune.py        (history.csv.gz isi folder me; GitHub par Actions > "Tune screeners")
Overfitting se bachne ke liye history do hisson me baanti hai: TRAIN (pehle 60% din) aur TEST (aakhri 40% din, ye naya data hai).
Jo setting TEST me bhi achhi rahe wahi bharose ke layak hai. Hit = signal-day close se agle 5 din me best High 13%+ / 20%+.
Output: tune_report.csv (saari settings) + screen par har family ki top settings.
"""
import itertools
import os
import sys

import numpy as np
import pandas as pd

import backtest as B
import screeners as S

HERE = os.path.dirname(os.path.abspath(__file__))
TRAIN_FRAC = 0.6


def load():
    path = os.path.join(HERE, "history.csv.gz")
    if not os.path.exists(path):
        sys.exit("history.csv.gz nahi mili. GitHub Actions me chalao (wahan cache me hoti hai).")
    P = B.raw_frames(pd.read_csv(path))
    close, prev = P["close"], P["prev_close"]
    ratio = (prev / close.shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    F = {"aO": P["open"] * factor, "aH": P["high"] * factor, "aL": P["low"] * factor, "aC": close * factor,
         "vol": P["volume"], "close": close}
    aC, aH, aL, vol = F["aC"], F["aH"], F["aL"], F["vol"]
    cv = close * vol
    F["cv"] = cv
    F["liq"] = (cv.rolling(20, min_periods=20).mean() > 2e8) | (cv / 1e7 > 10)       # screeners ka liquidity group
    F["vol10"] = vol.rolling(10, min_periods=10).mean()
    F["vol20"] = vol.rolling(20, min_periods=20).mean()
    F["gap"] = (F["aO"] / aC.shift(1) - 1) * 100
    F["ret20"] = (aC.shift(1) / aC.shift(21) - 1) * 100                              # gap se pehle ka 20-din move
    F["sma50"] = aC.rolling(50, min_periods=50).mean()
    F["rsi_d"], F["rsi_w"], F["rsi_m"] = S.rsi_wilder(aC, 14), S.period_rsi(aC, "W-FRI"), S.period_rsi(aC, "M")
    R = aH - aL
    F["R"] = R
    F["mn15"], F["mx15"], F["mn5"] = (R.rolling(15, min_periods=15).min(), R.rolling(15, min_periods=15).max(),
                                       R.rolling(5, min_periods=5).min())
    cv20, cv10 = cv.rolling(20, min_periods=20).mean(), cv.rolling(10, min_periods=10).mean()
    t63 = (cv20 >= cv20.rolling(63, min_periods=63).max()).astype(int).rolling(10, min_periods=10).sum() >= 3
    t15 = (cv10 >= cv10.rolling(15, min_periods=15).max()).astype(int).rolling(10, min_periods=10).sum() >= 3
    F["surge"] = t63 | t15
    F["perf65"] = (aC / aC.shift(65) - 1) * 100
    F["near_hi"] = aC / aC.rolling(250, min_periods=100).max()
    F["R5"] = B.fwd_ret(aH, aC, 5)
    return F


def evaluate(sig, F, split):
    R5 = F["R5"]
    valid = sig & R5.notna()
    out = {}
    for nm, sl in (("all", slice(None)), ("train", slice(0, split)), ("test", slice(split, None))):
        s, r = valid.iloc[sl].values, R5.iloc[sl].values
        weeks = max(int(np.isfinite(r).any(axis=1).sum()), 1) / 5
        n = int(s.sum())
        o = int(((r >= 13) & s).sum())
        rd = int(((r >= 20) & s).sum())
        out[f"{nm}_stk_wk"] = round(n / weeks, 1)
        out[f"{nm}_13_wk"] = round(o / weeks, 2)
        out[f"{nm}_red_wk"] = round(rd / weeks, 2)
        out[f"{nm}_13_pct"] = round(o / n * 100, 1) if n else np.nan
        out[f"{nm}_red_pct"] = round(rd / n * 100, 1) if n else np.nan
    return out


def dep(F, gap, vm, turn, cpos, trend, quiet):
    s = (F["gap"] >= gap) & (F["vol"] > F["vol10"] * vm) & F["liq"]
    if turn:
        s &= F["cv"] / 1e7 > turn
    if cpos:
        s &= F["aC"] >= F["aL"] + (F["aH"] - F["aL"]) * cpos
    if trend:
        s &= F["aC"] > F["sma50"]
    if quiet:
        s &= F["ret20"] < quiet
    return s


def rev(F, d, w, m, trend, volx, turn):
    s = (F["rsi_d"] < d) & (F["rsi_w"] > w) & (F["rsi_m"] > m) & (F["close"] <= 5000) & F["liq"]
    if trend:
        s &= F["aC"] > F["sma50"]
    if volx:
        s &= F["vol"] > F["vol20"] * volx
    if turn:
        s &= F["cv"] / 1e7 > turn
    return s


def ct(F, perf, k, surge, near, turn):
    s = (F["perf65"] >= perf) & F["liq"] & ((F["R"] - F["mn15"]) * k < (F["mx15"] - F["mn5"]))
    if surge:
        s &= F["surge"]
    if near:
        s &= F["near_hi"] >= near
    if turn:
        s &= F["cv"] / 1e7 > turn
    return s


FAMILIES = {
    # naam: (function, [(param, [values])], baseline params = Chartink wali current setting)
    "Delayed EP": (dep, [("gap", [2, 3, 4, 5, 7]), ("vm", [2, 3, 4, 5, 8]), ("turn", [0, 20, 50]),
                         ("cpos", [0, 0.5, 0.7]), ("trend", [0, 1]), ("quiet", [0, 10, 25])],
                   dict(gap=3, vm=3, turn=0, cpos=0, trend=0, quiet=0)),
    "Reversal": (rev, [("d", [40, 45, 50, 55, 60]), ("w", [55, 60, 65]), ("m", [55, 60, 65]),
                       ("trend", [0, 1]), ("volx", [0, 1.5, 2]), ("turn", [0, 20])],
                 dict(d=55, w=60, m=60, trend=0, volx=0, turn=0)),
    "CT": (ct, [("perf", [5, 10, 20, 30]), ("k", [5, 4, 3, 2]), ("surge", [0, 1]), ("near", [0, 0.85, 0.95]),
                ("turn", [0, 20])],
           dict(perf=5, k=5, surge=1, near=0, turn=0)),
}


def main():
    F = load()
    n = len(F["aC"])
    split = int(n * TRAIN_FRAC)
    print(f"history: {n} trading days, {F['aC'].shape[1]} stocks | train = pehle {split} din, test = baaki {n - split} din", flush=True)
    rows = []
    for fam, (fn, grid, base) in FAMILIES.items():
        names = [g[0] for g in grid]
        combos = list(itertools.product(*[g[1] for g in grid]))
        print(fam, len(combos), "settings...", flush=True)
        for vals in combos:
            p = dict(zip(names, vals))
            r = {"family": fam, "baseline": p == base, **p}
            r.update(evaluate(fn(F, **p), F, split))
            rows.append(r)
    df = pd.DataFrame(rows)
    out = os.path.join(HERE, "tune_report.csv")
    df.to_csv(out, index=False)

    pd.set_option("display.width", 260, "display.max_columns", 40, "display.max_rows", 300)
    cols = ["test_stk_wk", "test_13_wk", "test_red_wk", "test_13_pct", "test_red_pct", "train_13_pct", "train_stk_wk"]
    for fam, (fn, grid, base) in FAMILIES.items():
        d = df[df.family == fam]
        pc = [g[0] for g in grid]
        print(f"\n===== {fam}: current setting (TEST period) =====")
        print(d[d.baseline][pc + cols].to_string(index=False))
        # TEST me kam se kam 2 stocks/hafta 13%+ dene wali, hafte me <= 60 stocks, train me bhi achhi (overfit nahi)
        ok = d[(d.test_13_wk >= 2) & (d.test_stk_wk <= 60) & (d.train_13_pct >= d.test_13_pct * 0.8) & (d.train_13_wk >= 1.5)]
        print(f"----- {fam}: best settings (hafte me >=2 stocks 13%+ dein, <=60 stocks/hafta, train me bhi achhi) -----")
        print(ok.sort_values(["test_13_pct", "test_red_pct"], ascending=False).head(12)[pc + cols].to_string(index=False))
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
