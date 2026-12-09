"""Regime / setup / note rules for the Market Situational Awareness monitor.

Aligned with rk_onkar / Stockbee SA framework (Traffic Signal Model 2.0 +
MR20xW20 Matrix + Think Three Days Ahead), calibrated for a mid-size NSE universe.
"""

SETUP = {
    "Oversold": "Bounce / dip setups (bottom fishing)",
    "Falling (3+ days)": "Reversal setups (naye long ruk ke)",
    "Danger": "Defensive / small size; capital protect karo",
    "Overextended": "Parabolic short / caution, fresh breakout nahi",
    "Overbought": "Caution, breakout chhota size, hold wale chalne do",
    "Chop": "SIIPS + Fades (breakout avoid)",
    "Trending": "Full size: Continuation + Quality Breakouts",
    "Caution": "Half size: selective trades, chase mat karo",
}
FRESH_SWING = "Fresh swing thrust: aggressive long / breakout"

# Thresholds taken straight from the rk_onkar SA notes (docx)
TREND_U4_MIN = 0       # doc says "U4 strong, roughly 90+" for its bigger universe; set 90 for the strict reading
TREND_D4_MAX = 40      # Trending: D4 controlled, roughly 20-40 (lower is fine)
FRESH_THRUST_U4 = 250  # Fresh swing thrust: U4 roughly 250-300 or more

# --- Doc thresholds (rk_onkar notes: Traffic Signal 2.0, MR20xW20 matrix, Think Three Days Ahead) ---
# Chop: MR20 up one day / down next, U4 & D4 moderate (no thrust), W20 not stretched
CHOP_FLIPS_MIN = 3     # direction flips across last 5 MR20 moves (max 4)
CHOP_U4_MAX = 100      # U4 above this = thrust day, not chop
CHOP_D4_MAX = 60       # D4 above this = selloff, not chop
CHOP_W20_MAX = 15      # doc: chop zone W20 5-15
CHOP_DRIFT_MAX = 3.0   # 2 flips + |5-day MR20 net move| <= this also counts as chop
# Danger: MR20 < 35, or MR20 > 80 with W20 > 15, or 2 days down with U4 falling + D4 rising
DANGER_MR20 = 35
# Trending follow-through: MR20 higher than 2 days ago (doc: 2-5 days follow-through)
# T3A signal mapping
T3A_BULL_MIN = 1       # score >= +1 Bullish
T3A_CAUT_MAX = -1      # score <= -1 Cautious; 0 = Neutral


def r5_zone(r5):
    """Zone tag for the 5-day U4:D4 ratio."""
    if r5 is None:
        return None
    if r5 >= 4.0:
        return "Thrust Exhaustion"
    if r5 >= 2.0:
        return "Strong Bull"
    if r5 >= 1.0:
        return "Healthy"
    if r5 >= 0.5:
        return "Bearish"
    return "Oversold"


# Backtest: T3A has edge only in the extreme regimes; elsewhere it is a coin flip (~52% up either way)
T3A_REGIMES = ("Oversold", "Overbought", "Overextended", "Falling (3+ days)")


def t3a_signal(score, regime=None):
    """Bullish / Neutral / Cautious label for a T3A score; "—" (no signal) outside T3A_REGIMES."""
    if regime is not None and regime not in T3A_REGIMES:
        return "—"
    return "Bullish" if score >= T3A_BULL_MIN else ("Cautious" if score <= T3A_CAUT_MAX else "Neutral")


def _sgn(x):
    return 1 if x > 0 else (-1 if x < 0 else 0)


def enrich(rows):
    """Return rows with change, streaks, regime, setup and note added."""
    out = []
    up = down = 0
    prev_regime = None

    for i, r in enumerate(rows):
        mr = r["MR20"]
        u4 = r["U4"]
        d4 = r["D4"]
        w20 = r["W20"]

        change = round(mr - rows[i - 1]["MR20"], 1) if i else 0.0
        if i and change > 0:
            up, down = up + 1, 0
        elif i and change < 0:
            up, down = 0, down + 1
        else:
            up = down = 0

        # Direction flips across last 5 MR20 moves + 5-day net drift
        flips = 0
        net5 = rows[i]["MR20"] - rows[i - 5]["MR20"] if i >= 5 else 0.0
        if i >= 5:
            moves = [rows[k]["MR20"] - rows[k - 1]["MR20"] for k in range(i - 4, i + 1)]
            d = [_sgn(x) for x in moves]
            flips = sum(1 for a, b in zip(d, d[1:]) if a != b)

        # Breadth dominance check (calibrated for your universe)
        # Clear dominance = one side is at least 2.5x the other (or strong thrust)
        bull_dom = (u4 >= 40) and (u4 >= max(d4, 1) * 2.5)
        bear_dom = (d4 >= 40) and (d4 >= max(u4, 1) * 2.0)
        no_clear_dom = not bull_dom and not bear_dom

        prev_u4 = rows[i - 1]["U4"] if i else u4
        prev_d4 = rows[i - 1]["D4"] if i else d4
        follow_up = i >= 2 and mr > rows[i - 2]["MR20"]          # 2-day follow-through up
        breadth_weak = down >= 2 and u4 < prev_u4 and d4 > prev_d4  # U4 falling, D4 rising, 2 days down

        chop_ok = (
            i >= 5
            and (flips >= CHOP_FLIPS_MIN or (flips >= 2 and abs(net5) <= CHOP_DRIFT_MAX))
            and u4 < CHOP_U4_MAX
            and d4 < CHOP_D4_MAX
            and w20 <= CHOP_W20_MAX
        )

        # --- 1. REGIME (Traffic Signal 2.0 + Matrix) ---
        if mr < 20:
            regime = "Oversold"                       # matrix: MR20 < 20 -> bottom / bounce zone
        elif mr >= 80 and w20 >= 15:
            regime = "Overextended"                   # Danger: MR20 > 80 with W20 > 15
        elif mr >= 80:
            regime = "Overbought"
        elif down >= 3:
            regime = "Falling (3+ days)"              # T3A: reversal setups
        elif mr < DANGER_MR20 or breadth_weak:
            regime = "Danger"                         # Danger: MR20 < 35 / U4 falling + D4 rising
        elif chop_ok:
            regime = "Chop"
        elif 50 <= mr < 80 and u4 >= TREND_U4_MIN and u4 > d4 and d4 <= TREND_D4_MAX and w20 <= 14 and follow_up:
            regime = "Trending"                       # MR20 50-80, W20 <= 14, U4 > D4, D4 <= 40, follow-through
        else:
            regime = "Caution"                        # MR20 35-50 / mixed / flat

        # --- 2. SETUP ---
        setup = SETUP[regime]
        if u4 >= FRESH_THRUST_U4:  # doc: fresh swing when U4 reaches ~250-300+
            setup = FRESH_SWING

        # --- 3. T3A (Think Three Days Ahead), straight from the doc ---
        # >= +1 Bullish, 0 Neutral, <= -1 Cautious
        t3a = 0
        # MR20 boundaries: < 20 heavily sold off -> bounce; > 80-85 stretched -> caution
        if mr < 20:
            t3a += 2
        elif mr >= 85:
            t3a -= 2
        elif mr >= 80:
            t3a -= 1

        # Streaks: 3-4 days down -> shorts unlikely to continue (more bullish);
        # 3+ days up -> another uninterrupted rise less likely (5 up days: only 45%)
        if down >= 4:
            t3a += 2
        elif down >= 3:
            t3a += 1
        if up >= 5:
            t3a -= 2
        elif up >= 3:
            t3a -= 1

        # Early swing (first 1-2 days of a new up-move with bull breadth) = best entry window
        if up in (1, 2) and 35 <= mr < 80 and bull_dom and w20 < 15:
            t3a += 1

        # W20 stretch: >= 20-25 many stocks already moved 20% -> pause likely
        if w20 >= 25:
            t3a -= 2
        elif w20 >= 20:
            t3a -= 1

        # --- 3b. U4:D4 RATIO (rolling 5 / 10 trading days) ---
        # None until the window is full; divisor floored at 1 to avoid zero-division
        if i >= 4:
            u5 = sum(rows[k]["U4"] for k in range(i - 4, i + 1))
            d5 = sum(rows[k]["D4"] for k in range(i - 4, i + 1))
            r5 = round(u5 / max(d5, 1), 2)
        else:
            r5 = None
        if i >= 9:
            u10 = sum(rows[k]["U4"] for k in range(i - 9, i + 1))
            d10 = sum(rows[k]["D4"] for k in range(i - 9, i + 1))
            r10 = round(u10 / max(d10, 1), 2)
        else:
            r10 = None

        # --- 4. NOTES ---
        notes = []
        if up >= 4:
            notes.append(f"MR20 {up} din se badh raha: fresh entry me caution")
        if w20 >= 20:
            notes.append("W20 high: market stretched")
        elif 15 <= w20 <= 19 and mr >= 50:
            notes.append("W20 late trend: partial profit / tight risk")
        if d4 >= 60:
            notes.append(f"D4 {d4}: sharp selloff")
        if u4 >= 100:
            notes.append(f"U4 {u4}: strong breadth")
        if i and prev_regime and regime != prev_regime:
            notes.append(f"Regime badla: {prev_regime} se {regime}")
        elif i and rows[i - 1].get("_up", 0) >= 3 and up == 0 and change < 0:
            notes.append("MR20 ki badhne ki streak tooti")
        prev_regime = regime

        row = dict(r)
        row.update(
            {
                "MR20_change": change,
                "up_streak": up,
                "down_streak": down,
                "regime": regime,
                "t3a": t3a,
                "t3a_sig": t3a_signal(t3a, regime),
                "setup": setup,
                "note": " | ".join(notes),
                "r5": r5,
                "r10": r10,
            }
        )
        rows[i]["_up"] = up
        out.append(row)

    for r in rows:
        r.pop("_up", None)
    return out
