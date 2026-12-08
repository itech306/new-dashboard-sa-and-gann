# Regime & T3A update (rk_onkar / Stockbee SA aligned)
Changed files: sa_logic.py, T3A_CHANGES.md, index.html, ShravyaMarketScanz.html (identical copies), data.json.
Regimes: Oversold, Falling (3+ days), Danger, Chop (flips >=3 + no breadth dominance), Trending (MR20 50-80 + bull dominance + W20 <=14), Caution, Overbought, Overextended.
T3A Score: MR20 extremes (<20 +2, >=80 -2), down streak >=3 +1, up streak >=4 -1, early swing (up 1-2 + bull dominance + W20 <15) +1, W20 stretch (>=20 -1, >=25 -2), sharp selloff (D4 >=80 & down) -1.
>= +1 Bullish, 0 Neutral, <= -1 Cautious. Predicts MR20 (breadth) direction over next 3 days.
