# Regime & T3A update (rk_onkar SA notes aligned, exact thresholds)
Changed files: sa_logic.py, T3A_CHANGES.md, index.html, ShravyaMarketScanz.html (identical copies), data.json.
Regimes: Oversold, Falling (3+ days), Danger, Chop (flips >=3 + no breadth dominance), Trending, Caution, Overbought, Overextended.
Trending (Traffic Signal 2.0 + quick reference, as per doc): MR20 50-80, W20 <= 14, U4 > D4, D4 <= 40. The doc also describes U4 as "roughly 90+" for its larger universe; that is the constant TREND_U4_MIN in sa_logic.py (0 = off, 90 = strict). Anything else in the 35-80 zone falls to Caution.
Fresh swing thrust setup: U4 >= 250 (doc: 250-300+).
T3A Score: MR20 extremes (<20 +2, >=80 -2), down streak >=3 +1, up streak >=4 -1, early swing (up 1-2 + bull dominance + W20 <15) +1, W20 stretch (>=20 -1, >=25 -2), sharp selloff (D4 >=80 & down) -1.
>= +1 Bullish, 0 Neutral, <= -1 Cautious. Predicts MR20 (breadth) direction over next 3 days.
Note: with TREND_U4_MIN = 90 Trending fired on only 7 of the last 375 days, so it is off by default. Fresh swing thrust still uses the absolute U4 >= 250.

## Regime fix (Chop)
- Chop ab: flips >= 3 (ya flips >= 2 aur 5-din MR20 net move <= 3) AND U4 < 100 AND D4 < 60. Dominance-ratio condition hata di (doc: "U4/D4 moderate range").
- Trending ke liye ab MR20 5-din slope >= 2 bhi chahiye (follow-through). Constants: CHOP_*, TREND_SLOPE_MIN in sa_logic.py.
- T3A score logic untouched.

## v7: logic seedha rk_onkar doc se (Traffic Signal 2.0 + Matrix + Think Three Days Ahead)
Regime order: Oversold (MR20<20) > Overextended (MR20>=80 & W20>=15) > Overbought (MR20>=80) > Falling (down>=3) > Danger (MR20<35, ya 2 din down + U4 girta + D4 badhta) > Chop > Trending > Caution.
- Chop: MR20 flips>=3 (ya flips>=2 aur 5-din drift<=3), U4<100, D4<60, W20<=15.
- Trending: MR20 50-80, W20<=14, U4>D4, D4<=40, MR20 2 din pehle se upar (follow-through).
T3A score: MR20<20 +2, >=80 -1, >=85 -2 | down>=3 +1, >=4 +2 | up>=3 -1, >=5 -2 | early swing +1 | W20>=20 -1, >=25 -2.
Signal: >=+1 Bullish, 0 Neutral, <=-1 Cautious.
Backtest (Jun25-Dec26, agle 3 din MR20): Bullish +2.3 (56% up), Neutral -0.6 (45%), Cautious -2.9 (38%).

## v8: T3A sirf extreme regimes me
- T3A signal sirf Oversold / Overbought / Overextended me dikhta hai; baaki regimes (Trending, Chop, Caution, Danger, Falling) me "—" (no signal).
- Backtest (2701 din): extreme me Bullish +10.8 (75% up), Cautious -6.0 (30% up); baaki me Bullish +0.2 / Cautious 0.0 (~52% up = coin flip). Streak bhi baaki regimes me edge nahi deta.
- data.json me naya field t3a_sig; score (t3a) same hai.

## v9: Falling (3+ days) me bhi T3A signal dikhta hai (user request). Backtest me wahan edge kamzor hai (~+0.3, 51% up), isliye ise halka tilt maano.
