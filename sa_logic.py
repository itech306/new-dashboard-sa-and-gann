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

        # Direction flips across last 5 MR20 moves
        flips = 0
        if i >= 5:
            moves = [rows[k]["MR20"] - rows[k - 1]["MR20"] for k in range(i - 4, i + 1)]
            d = [_sgn(x) for x in moves]
            flips = sum(1 for a, b in zip(d, d[1:]) if a != b)

        # Breadth dominance check (calibrated for your universe)
        # Clear dominance = one side is at least 2.5x the other (or strong thrust)
        bull_dom = (u4 >= 40) and (u4 >= max(d4, 1) * 2.5)
        bear_dom = (d4 >= 40) and (d4 >= max(u4, 1) * 2.0)
        no_clear_dom = not bull_dom and not bear_dom

        # --- 1. REGIME (Traffic Signal 2.0 + Matrix) ---
        if mr < 20:
            regime = "Oversold"
        elif mr >= 80 and w20 >= 15:
            regime = "Overextended"
        elif mr >= 80:
            regime = "Overbought"
        elif down >= 3:
            regime = "Falling (3+ days)"
        elif mr < 35 or (d4 >= 80 and bear_dom):
            regime = "Danger"
        elif flips >= 3 and no_clear_dom:
            regime = "Chop"
        elif 50 <= mr < 80 and bull_dom and w20 <= 14:
            regime = "Trending"
        else:
            regime = "Caution"

        # --- 2. SETUP ---
        setup = SETUP[regime]
        if u4 >= 100 and bull_dom and up <= 2 and mr >= 30:
            setup = FRESH_SWING

        # --- 3. T3A (Think Three Days Ahead) ---
        # >= +1 Bullish, 0 Neutral, <= -1 Cautious
        t3a = 0
        # Extreme MR20 zones only (50-80 is healthy, not auto-cautious)
        if mr < 20:
            t3a += 2
        elif mr >= 80:
            t3a -= 2

        # Streak probability (core T3A rule)
        if down >= 3:
            t3a += 1
        elif up >= 4:
            t3a -= 1
        elif up in (1, 2) and 35 <= mr < 80 and bull_dom and w20 < 15:
            # Fresh swing Day 1-2 = best entry window
            t3a += 1

        # W20 stretch / exhaustion
        if w20 >= 25:
            t3a -= 2
        elif w20 >= 20:
            t3a -= 1

        # Sharp selloff protection (avoid calling a crash day Bullish)
        if d4 >= 80 and change < 0 and mr >= 20:
            t3a -= 1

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
                "setup": setup,
                "note": " | ".join(notes),
            }
        )
        rows[i]["_up"] = up
        out.append(row)

    for r in rows:
        r.pop("_up", None)
    return out
