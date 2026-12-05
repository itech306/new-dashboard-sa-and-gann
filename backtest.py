"""Backtest: kaun sa screener kam stocks deta hai aur 13% / 20%+ ka hit rate zyada deta hai.

Chalane ka tareeka:  python backtest.py            (history.csv.gz isi folder me honi chahiye)
GitHub par: Actions > "Backtest screeners" > Run workflow, phir run ke Artifacts se backtest_report.csv download karo.

Entry  = signal wale din ka close (split/bonus adjusted).
Dots   = page ke dots wahi: signal-day close se best High  13%+ / 20%+ in 5d, 50%+ in 14d, 50%+ in 40d.
Signal = screener us din us stock par aaya (cool-off wale screeners me cool-off ke baad ka pehla din).
Har dot ki % sirf un signals par jinke baad utne din ka data ho (40d wale ke liye 40 din).
"""
import os
import sys

import numpy as np
import pandas as pd

import screeners as S

HERE = os.path.dirname(os.path.abspath(__file__))
# toggle wale screeners ke condition-groups (screeners.py ke toggle_screener se same order, leaf bit numbers)
GROUPS = {"dep": [[0], [1], [2, 3]], "ct": [[0], [1, 2], [3], [4, 5]], "rev": [[0], [1], [2], [3], [4, 5]]}
GNAME = {"dep": ["Gap up", "Volume 3x", "Liquidity"],
         "ct": ["65d +5%", "Liquidity", "Range contraction", "Turnover surge"],
         "rev": ["RSI D<55", "RSI W>60", "RSI M>60", "Close<=5000", "Liquidity"]}


def group_pass(mask, leaves):
    ok = pd.DataFrame(False, index=mask.index, columns=mask.columns)
    for b in leaves:
        ok |= ((mask // (1 << b)) % 2) == 1
    return ok


def adjusted(hist):
    hist = hist.sort_values(["date", "symbol"])
    P = {c: hist.pivot(index="date", columns="symbol", values=c).sort_index() for c in ["high", "close", "prev_close"]}
    ratio = (P["prev_close"] / P["close"].shift(1)).fillna(1.0)
    ratio = ratio.where((ratio - 1).abs() > 0.003, 1.0)
    factor = ratio.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    return P["high"] * factor, P["close"] * factor


def fwd_ret(aH, aC, h):
    """Signal-day close se agle h trading din ka best High, % me (page ke dots jaisa, Max by High)."""
    fwd = aH[::-1].rolling(h, min_periods=h).max()[::-1].shift(-1)
    return (fwd / aC - 1) * 100


def stats(name, sig, R5, R14, R40, ndays):
    """sig = bool DataFrame (date x symbol). Dots = page ke dots: 13%+/20%+ in 5d, 50%+ in 14d, 50%+ in 40d."""
    n_all = int(sig.values.sum())
    row = {"screener": name, "signals": n_all, "per_day": round(n_all / max(ndays, 1), 1)}

    def rate(R, t):
        v = sig & R.notna()
        n = int(v.values.sum())
        return (int(((R >= t) & v).values.sum()), n)
    o, n5 = rate(R5, 13)
    r, _ = rate(R5, 20)
    p, n14 = rate(R14, 50)
    y, n40 = rate(R40, 50)
    pc = lambda a, n: round(a / n * 100, 1) if n else None
    row["orange 13%+ in 5d %"] = pc(o, n5)
    row["red 20%+ in 5d %"] = pc(r, n5)
    row["purple 50%+ in 14d %"] = pc(p, n14)
    row["yellow 50%+ in 40d %"] = pc(y, n40)
    # kam se kam ek dot (red/orange/purple/yellow) wale signals ka %, sirf un signals par jinka poora 40 din ka data ho
    anyd = ((R5 >= 13) | (R14 >= 50) | (R40 >= 50)) & sig & R40.notna()
    v40 = sig & R40.notna()
    row["any dot %"] = pc(int(anyd.values.sum()), int(v40.values.sum()))
    row["dot stocks per day"] = round(float(anyd.values.sum()) / max(ndays, 1), 2)
    row["orange+ per day"] = round(float(((R5 >= 13) & sig & R5.notna()).values.sum()) / max(ndays, 1), 2)
    return row


def main():
    path = os.path.join(HERE, "history.csv.gz")
    if not os.path.exists(path):
        sys.exit("history.csv.gz nahi mili. GitHub Actions me chalao (wahan cache me hoti hai).")
    hist = pd.read_csv(path)
    fo = S.load_fo(os.path.join(HERE, "fo_list.csv"))
    res, dates, extra = S.compute_hits(hist, fo)
    aH, aC = adjusted(hist)
    R5, R14, R40 = fwd_ret(aH, aC, 5), fwd_ret(aH, aC, 14), fwd_ret(aH, aC, 40)
    rows = []
    for sc in S.SCREENERS:
        sid = sc["id"]
        if sid not in res:
            continue
        shown = res[sid][0]
        if sid in GROUPS:                                   # sirf "sab conditions ON" wali rows
            m = extra["masks"][sid]
            allp = pd.DataFrame(True, index=m.index, columns=m.columns)
            for g in GROUPS[sid]:
                allp &= group_pass(m, g)
            shown = shown & allp
            sig = shown.reindex(index=aC.index, columns=aC.columns, fill_value=False)
            rows.append(stats(sc["name"], sig, R5, R14, R40, len(aC)))
            for gi, gn in enumerate(GNAME[sid]):            # ek group OFF karke
                ok = pd.DataFrame(True, index=m.index, columns=m.columns)
                for k, g in enumerate(GROUPS[sid]):
                    if k != gi:
                        ok &= group_pass(m, g)
                cand = res[sid][0] & ok
                rows.append(stats(f"{sc['name']} (without {gn})", cand.reindex(index=aC.index, columns=aC.columns, fill_value=False), R5, R14, R40, len(aC)))
            continue
        if sc["kind"] == "week":                            # weekly screeners ki index Friday hoti hai
            shown = shown.reindex(index=aC.index, columns=aC.columns, fill_value=False)
        rows.append(stats(sc["name"], shown.reindex(index=aC.index, columns=aC.columns, fill_value=False), R5, R14, R40, len(aC)))
    df = pd.DataFrame(rows)
    # score: hit rate (20% in 10d) ko prefer, signals/day jitne kam utna behtar -> dono dikhate hain, sort hit13_10d se
    df = df.sort_values(["any dot %", "orange 13%+ in 5d %"], ascending=False)
    out = os.path.join(HERE, "backtest_report.csv")
    df.to_csv(out, index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)
    print(df.to_string(index=False))
    print(f"\nSaved: {out}   (history: {len(aC)} trading days, {aC.shape[1]} stocks)")


if __name__ == "__main__":
    main()
