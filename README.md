# SA Market Monitor (free, EOD)

Roz shaam ko NSE bhavcopy se MR20, U4, D4, W20 nikalta hai, regime/setup/note lagata hai, aur website par dikhata hai. Sab free: GitHub Actions (data) + GitHub Pages (site).

## Files

- `index.html` : website (data.json padhti hai)
- `data.json` : tumhari sheet ka poora history (2016 se 9 Oct 2026), roz naya din judta hai
- `screeners.py`, `screeners.html`, `sector_map.csv` : Sourav Strong Sector and Group Mover Finder (neeche dekho)
- `gann.py`, `gann.html` : Gann Price-to-Time aur 3-6-9 Cluster screener (neeche dekho)
- `update.py` : bhavcopy download + calculation
- `sa_logic.py` : regime / setup / note ke rules (Word prompt wale)
- `build_data.py` : sheet se data.json dobara banane ke liye (zaroorat nahi padegi)
- `.github/workflows/update.yml` : roz 7 PM IST par update.py chalata hai

## Setup (10 minute)

1. GitHub par naya **public** repo banao (e.g. `sa-monitor`) aur ye saari files upload karo (`.github` folder samet).
2. Repo me **Settings > Pages > Build and deployment**: Source = "Deploy from a branch", Branch = `main`, folder = `/ (root)`. Save.
3. **Actions** tab me "Daily EOD update" kholo aur **Run workflow** dabao. Pehli baar ye 12 Oct se aaj tak ka gap bharega aur EMA ke liye ~150 din ki history download karega (kuch minute lagenge).
4. Site `https://<tumhara-username>.github.io/sa-monitor/` par khulegi. Uske baad roz apne aap update hogi.

## Pehle din ye zaroor check karo

- **Chartink se milao.** Gap bharne ke baad 12 Oct se 30 Oct ke MR20/U4/D4/W20 apne Chartink ke numbers se compare karo. Agar thoda fark ho to `update.py` ke upar `AVG_TURNOVER_CR`, `MIN_PRICE`, `U4_PCT` aur U4/D4 ka volume condition tumhare scan jaisa kar do.
- Bhavcopy ka URL/columns NSE ne pehle badle hain. Agar Actions me "unexpected columns" ya "No new trading days" aaye to log dekho aur URL wali `URLS` list update karo.
- Raw bhavcopy unadjusted hota hai. Script split/bonus NSE ke `PrvsClsgPric` column se adjust karti hai. Ye assumption hai ki NSE ex-date par ye column adjust karta hai; kisi split wale din ek baar manually check kar lena.
- Regime logic tumhari sheet ke 2661 me se 2637 din se match karta hai. Chop ka rule sheet se calibrate hua hai: pichle 5 MR20 moves me 3+ baar direction badli.
- Agar repo kai hafte inactive rahe to GitHub scheduled workflow band kar sakta hai. Actions tab se dobara enable kar do.


## Sourav Strong Sector and Group Mover Finder (screeners.html)

Daily 4%, 20%/13% in 5 days, 50% in 14 days, 50% in 2 months aur weekly 13%/20% ke hits, sector/industry/subgroup ke group movers ke saath. Data `screener_data.json` me hai, jo `update.py` roz banata hai.

- **Daily** sirf 4% ke liye hai (cool-off nahi). Baaki screeners **Weekly** (pichle 7 din) aur **Monthly** (jaise 4 Oct se 4 Nov) window me dikhte hain.
- **Cool-off**: 5d = 5 trading days, 14d = 14, 2 month = 40, weekly = 1 completed week. Jis din stock pehli baar dikhta hai wahi se cool-off shuru hota hai.
- **Weekly screeners** sirf poore hue hafte (Friday) par check hote hain. Chalta hua hafta count nahi hota.
- **Naya IPO**: `sector_map.csv` me ek line jodein: `SYMBOL,Industry,Subgroup`. GitHub par file edit karke save karte hi workflow chalta hai aur `screener_data.json` naya ban jaata hai. Jo stock file me nahi hai wo page ke neeche "Sector file me nahi mile" me dikhta hai (CSV lines copy button ke saath).
- History ab ~3 saal (~750 trading din) rakhi jaati hai (weekly volume SMA(50) + Gann swing anchors ke liye). Pehla run lamba lagega (30-40 minute).
- Turnover (close x volume) NSE ke traded value column se liya hai. Chartink se ek baar numbers milao, fark ho to `screeners.py` ke upar ke constants badal do.

### IPO (last 1 year)

- Listing date NSE ki `EQUITY_L.csv` se roz `listing_dates.csv` me aati hai (NSE band ho to purani file chalti hai). Chaho to `sector_map.csv` me optional `Listing Date` column bhi de sakte ho, wo sabse upar maana jaayega.
- Jo stock last 365 din me listed hai wo page par "IPO" badge ke saath dikhta hai, aur apni normal Industry/Subgroup me bhi ginta hai. Har bar me IPO ka hissa alag rang me aur "(3 IPO)" likha aata hai.
- "Sirf IPO (last 1 year)" button se tiles, charts aur table sirf IPO stocks tak limit ho jaate hain.
- Naye IPO ke paas 50 din ka data nahi hota, isliye 4% screener me wo shuru ke ~50 din nahi aate (Chartink me bhi aisa hi hota hai). Chaho to `screeners.py` me `IPO_RELAX_SMA = True` kar do.

### Sector file kaise update karein

Naya IPO aaye to page ke neeche "Sector file me nahi mile" panel me dikhega. "CSV lines copy" dabao, GitHub par `sector_map.csv` kholo, pencil icon se lines neeche paste karo, industry aur subgroup bharo (spelling purani file jaisi), Commit karo. Workflow apne aap chal ke page update kar dega.

### Repo ka size

`history.csv.gz` ab repo me commit nahi hoti, GitHub Actions cache me rehti hai (roz chalne se cache zinda rehta hai). Kabhi cache hat jaye to agla run ~750 din ka data dobara download karega (30-40 min), kuch kharab nahi hota.


### Delayed EP, CT, Reversal (condition toggles)

- **Screener** dropdown me Breakout Retest B ke neeche: **Delayed EP** (`dep`), **CT** (`ct`), **Reversal** (`rev`). Daily, koi cool-off nahi, `screeners.py` me.
- Page par har screener ke upar **Conditions** panel hai: har condition ka on/off switch. OFF = Chartink jaisa "condition ignore". "ANY 1 of" group (jaise Liquidity) me ek leaf OFF karne par wo OR se hat jaata hai, poora group OFF karne par group ignore hota hai. Sab ON = bilkul Chartink query. "All on" se reset. Switches browser me yaad rehte hain.
- Jis hit me koi (OFF) condition fail hoti hai uske stock par amber **SKIPS ...** badge aata hai.
- JSON me in 3 screeners ki rows ke aakhir me ek bitmask hota hai (bit i = leaf i pass). `screeners.py` ka `TOGGLE_MAX_MISS = 1` matlab: wo rows bhi save hoti hain jo ek condition-group fail karti hain. Isliye ek group OFF karne par poora result milta hai; 2 groups OFF karoge to page warning dikhata hai (chaho to `TOGGLE_MAX_MISS = 2` kar do, JSON badi hogi).
- Leaf/group ka order `screeners.py` ke `toggle_screener(...)` aur `index.html` ke `CND` me same hona chahiye.
- CT me Chartink ki range-contraction wali "aaj YA (aaj AUR kal)" shart math me sirf "aaj" hi hai, isliye page par ek hi switch hai.
- Liquidity (teeno me): 20-din avg turnover > 20 cr YA aaj ka turnover > 10 cr.

### Gap Up Not Filled (`gnf`)

- **Screener** dropdown me Delayed EP ke baad. Daily, koi cool-off nahi. Logic `screeners.py` ke `open_gaps()` me.
- Stock tab dikhta hai jab kisi bhi din (poori ~3 saal ki history me) Open > pichla close x (1 + gap%) hua **aur** us gap din se aaj tak kisi bhi din ka Low us gap din ke pichle close ko touch nahi kiya. Gap din par hi Low level tak aa gaya to wo gap maana hi nahi jata.
- **Gap age** buttons (5D / 10D / 20D / 60D / All): gap kitne trading din purana ho sakta hai. Har button me count likha hai. **Minimum gap** buttons (2 / 3 / 5 / 8%). Dono browser me yaad rehte hain (`sm-gnf`).
- Conditions panel me 2 conditions: Open gap up (always on) aur Liquidity (20-din avg turnover > 20 cr YA aaj ka turnover > 10 cr, switch).
- Stock ke naam ke saath orange badge `GAP TODAY` / `GAP 5D AGO` (hover par gap ki date). **Gap** column = gap %.
- Ek stock me kai khule gaps ho sakte hain: row me sabse recent khula gap jaata hai. Isliye "Minimum gap 5%+" us stock ko tab hi dikhata hai jab sabse recent khula gap 5%+ ka ho (purana bada gap, naye chhote gap ke peeche chhup sakta hai).
- JSON row: `[date, "gnf", symbol, gap %, close, 50d turnover, mask, gap age (trading days), gap date, 20d turnover, today turnover]`.
- `GNF_MIN_GAP_PCT = 2` (`screeners.py` ke upar): isse chhote gaps JSON me nahi jaate. Gap "filled" ki definition: Low <= gap din ka pichla close.

## Mswings (Sector & Group Movers menu)

Mswing Homma (sakatas homma) ka Industry aur Subgroup ke hisaab se table. `mswings.py` roz `update.py` se chalta hai aur `mswings_data.json` banata hai (har stock ke daily / weekly Mswing, 1-3 hafte pehle ka weekly Mswing, 1 day aur 1 week change, IPO flag). Group ke % aur average columns `index.html` me bante hain, isliye "Criteria and thresholds" me 0 / 2.5 / 1 / 2.5 page par hi badal sakte ho.

- `Mswing = (C - C[20 ago])*100/C[20 ago]/20 + (C - C[50 ago])*100/C[50 ago]/50`. Daily candles par Daily Mswing, weekly candles par Weekly Mswing (chalta hafta latest close par). "N weeks ago" = N weekly candle pehle ka Weekly Mswing.
- Mswing average = group me Weekly Mswing ka average. Har % column = condition pass karne wale stocks x 100 / group ke saare stocks. 1 day / Week = group me 1 din / 1 hafte ke % change ka average.
- **IPO group:** last 365 din me list hue saare stocks ek alag group "IPO" ban jaate hain, Healthcare / FMCG / Auto jaisa. Industry view me bhi aur Subgroup view me bhi (Industry filter me "IPO" milega). Row kholne par IPO stocks apne asli Industry / Subgroup ke saath dikhte hain. Ye stocks apne normal Industry aur Subgroup me bhi ginte hain, group ke naam ke saath "(3 IPO)" aata hai.
- IPO ka weekly Mswing: `mswings.py` me `IPO_RELAX = True` (default) hone par 50-candle wala hissa listing-din ke close se nikalta hai, 20 weekly candle phir bhi chahiye (jinke nahi hue unka weekly "-"). `False` karne par Chartink jaisa strict: IPO ke weekly columns ek saal tak khaali. Purane stocks par is flag ka koi asar nahi.
- Universe `sector_map.csv` ke stocks hain. **Liquidity filter** table ke upar do toggle switches me dikhta hai ("Liquidity · any 1 of": 20-day average turnover above 20 cr, Today's turnover above 10 cr). Jo switch ON hai unme se koi 1 pass ho to stock rehta hai, dono OFF = saare stocks. Limits (10 / 20 cr) baaki screener pages ke saath shared hain (`sm-lq`). `mswings.py` ab har stock ka `td` (aaj ka Close x Volume, crore) aur `v20` (20-din avg) save karta hai, isliye limits page par hi badal jaati hain; `liq` flag sirf purani file ke liye fallback hai. `MIN_PRICE` / `MIN_TURNOVER_CR` alag se optional hain.
- **Date picker ("Results as of")**: Mswings page par bhi chalta hai. `mswings.py` pichle `MS_SNAP_DAYS` (100) trading din ke snapshots `mswings_history/YYYY-MM-DD.json` me banata hai (industry / subgroup latest file se judte hain), purane snapshots apne aap hat jaate hain. Date badalne par page wahi din ka Mswing dikhata hai. Date picker ki range `gann_history` ke dates se aati hai, isliye `MS_SNAP_DAYS` ko `gann.SNAP_DAYS` jitna rakho.

## Gann Screener (gann.html)

Pine script "price and time by sourav karhana" ke Module 1 (Price-to-Time) aur Module 2 (3-6-9 Time Cluster) ka screener. Data `gann_data.json` me hai, jo `update.py` roz banata hai.

- **Universe:** Weekly ya Monthly window ke **top 5 Industry + top 5 Subgroup** (screeners: 20% in 5 Days, 13% in 5 Days, 13% in a Week ke hits se) ke saare stocks. Liquidity: `SMA(close x volume, 20) > 3 crore` aur `close > 20`. "SCREENER" badge un stocks par jinhone khud screener hit diya.
- **Anchors:** har stock ka latest confirmed swing high (H) aur swing low (L), Pine ke `ta.pivothigh/pivotlow` jaisa. Strength 10 / 20 / 30 / 40 bars each side, page par select hota hai.
- **Price-to-Time:** aaj ka bar = anchor bar + round(base x i), i = 1..9.
- **3-6-9 Cluster:** aaj ka bar (ya Calendar-days mode me aaj ki date) = anchor + 30, 60, 90 ... 720. H aur L dono ki line ek din mile to Cluster. "1+ line" se sirf ek line wale bhi dikhte hain.
- Sirf **aaj ka din** dekha jaata hai (na past, na future). Prices split/bonus adjusted.
- `gann.py` ke upar constants: `STRENGTHS`, `CYCLES`, `GROUP_SCREENERS`, `TOP_N`, `LIQ_MIN`, `ONLY_SCREENER_HITS` (True karne par top groups ke sirf screener-hit wale stocks aayenge).
## Shravya Market Scanz UI

`index.html` अब Shravya Market Scanz का unified dashboard है। यह `data.json` से Market Monitor live data पढ़ता है और उपलब्ध होने पर `screener_data.json` का इस्तेमाल करता है। `screeners.html` और `gann.html` standalone pages के रूप में भी रखे गए हैं।


- `index.html` (aur uski copy `ShravyaMarketScanz.html`) ab `data.json`, `screener_data.json` aur `gann_data.json` teeno real padhti hai. Jo file repo me nahi hoti (workflow ek baar chale bina) uske liye "Demo" sample dikhta hai.

## Stock chart on hover (charts.py)

- Kisi bhi stock symbol par mouse le jao: 126 din ka candle chart aata hai (Swing Master v2 colours/markers). Symbol par click abhi bhi TradingView/Chartink kholta hai.
- Hover par chart card aata hai. Symbol ke saath wala ⤢ button ek click me seedha full-screen viewer kholta hai (Prev/Next ya ArrowLeft/ArrowRight se list me aage-peeche, Esc / X se band, ⛶ se browser fullscreen).
- Chart par neela vertical band = us din stock us screener me aaya tha (Gann/Gap Up pages par saare screeners). Halka laal band = 50 SMA downside extension.
- `charts.py` roz `gann.run()` se `gann_history/chart_data.json` banata hai (sirf screener hits + Gann + Gap Up stocks). File na ho to baaki site pehle jaisi chalti hai aur chart "Chart not available" dikhata hai.
- Workflow me koi badlav nahi chahiye (`git add -A gann_history` is file ko bhi commit kar deta hai).


## Charts (interactive, TradingView jaisa)

Files: `chart.html` (chart), `index.html` / `ShravyaMarketScanz.html` (dashboard: screener / strong groups me stock par hover, pin ya expand dabao to yahi chart khulta hai), `charts.py` (workflow me chart data banata hai).

1. Zip ki files repo me replace karo (`chart.html`, `index.html`, `ShravyaMarketScanz.html`, `charts.py`) aur push karo. `chart.html` `index.html` ke bagal me root me rahe.
2. Actions tab me "Update" workflow ek baar Run karo. Wo `gann_history/chart_data.json` aur `gann_history/h/*.json` (volume ke saath; ~750 trading days bhavcopy se + usse purani history free Yahoo se, listing tak) banata hai. Roz apne aap update hota hai.
3. Site kholo, kisi stock par hover karo. Chart me: scroll = zoom, drag = peeche/aage, EMA 10/20/50/100/200, Vol, Flags, A (auto-fit), L (log), Dark/Light.

Chart sirf un stocks ka banta hai jo us din screeners / Gann / Gap Up lists me hain. Site ko GitHub Pages / server se kholo (file:// se fetch nahi chalta).

### Purani (750 din se pehle ki) history
`charts.py` har stock ke liye Yahoo Finance (free, `yfinance`) se poori purani history leke 750-din wali series ke pehle jod deta hai (price split-adjusted, continuity ke liye scale). Yahoo na chale / rate-limit kare to chart sirf ~750 din ka banta hai, workflow fail nahi hota. Band karna ho to workflow me env `FULL_HISTORY=0` do.


## Max Return column (Price-to-Time, 3-6-9, Gap Up)

- Date picker me koi **purani date** (jaise 4 Nov) chuno to in teeno tables me Avg turnover ke bagal me **Max Return** aata hai: us din ke close se uske baad (aaj tak) ka sabse ooncha price kitna gaya.
- Neeche chhoti line: kis din peak bana aur **now** = aaj ka close us din ke close se kitna upar/neeche.
- Upar **Max by High** (intraday high, default) / **Max by Close** (sirf closing) toggle hai. Header par click karke sort bhi kar sakte ho.
- Latest date par column "—" dikhata hai (abhi koi "baad ka din" nahi hai).
- Data `gann_history/px.json` se aata hai (gann.py roz banata hai, split/bonus adjusted, last 80 trading days, Gann/Gap Up/BB stocks + saare screener hits). Workflow me koi badlav nahi chahiye (`git add -A gann_history` ise bhi commit karta hai).


## Market Monitor: Chartink CSV se (optional, recommended)

`Market_Monitor.csv` (Chartink Market Monitor ka export: Date, Mr 20, U4, D4, W20) repo ke root mein rakho.
- Is file mein jo dates hain (abhi 19 May 2025 se ab tak), unke MR20/U4/D4/W20 **seedhe Chartink wale** dikhte hain.
- Usse purani history (19 May 2025 se pehle) jaisi hai waisi rehti hai.
- Jis din ka data CSV mein nahi hai, uska number bhavcopy se calculate hota hai (fallback), to site kabhi ruki nahi rehti.
- Roz nayi CSV ko usi naam se upload (replace) karo. Upload hote hi workflow chalega aur site update ho jaayegi.
- CSV **market band hone ke baad** export karna. Market ke beech mein export karoge to aaj ki row intraday hogi, aur wo agle upload tak wahi rahegi.
- Screeners, Gann aur Setups pe iska asar nahi hai, wo ab bhi NSE bhavcopy se banenge.


## Swing 10, screener Max Return aur dots

- **Swing 10** ab Gann pages par Swing 20/30/40 ke saath hai (`STRENGTHS` in `gann.py`). Purane snapshots jinme Swing 10 nahi tha, pehle run me apne aap dobara ban jaate hain.
- **Max Return** ab Sector & Group Movers (screener) tables me bhi hai. Signal day = us row ki Date (hit ka din); us din ke close se aaj tak ka best price. Max by High / Max by Close toggle wahi hai. Header par click karke sort hota hai.
- **Dots** stock ke naam ke side me (IPO / F&O / circuit badge ke baad). Signal day = row ki date (screeners me hit date, Gann/Gap Up/BB me selected date). Move us din ke close se agle **trading days** ke best price (High; Max by Close chuno to Close) par naapa jaata hai:
  - orange = 13%+ in 5 days, red = 20%+ in 5 days (red aaye to orange nahi dikhta)
  - purple = 50%+ in 14 days, yellow = 50%+ in 40 days (14 din me 50% ho to dono dikhte hain)
  - dot tab dikhta hai jab aage ke prices aa chuke hon (aaj ki date par kuch nahi). Window poori na hui ho to ab tak ka move ginta hai.
- Sab `gann_history/px.json` se (ab 80 trading days; file pehle se bhari hui hai, size thoda badhega). Standalone `gann.html` / `screeners.html` me ye nahi hai, sirf `index.html` me.

## Upcoming hits (+1 / +2 days) aur stock search history

- **Upcoming:** Gann Price-to-Time aur 3-6-9 pages par naya toggle **Today / +1 day / +2 days / Today + next 2**. `gann.py` har stock ke liye dekhta hai ki hit agle 1 ya 2 trading din (bars) me aane wala hai (calendar-days mode me 1 ya 2 calendar din). Snapshot me `up` field aur top-level `fwd: [1,2]` aata hai; sirf upcoming wale stocks par `u: 1` lagta hai. Purane snapshots (bina `fwd`) pehle run me apne aap dobara ban jaate hain. Upcoming rows par dashed chip aur "+1d / +2d" tag hota hai.
- **Stock search history:** header search me stock chuno (click ya Enter) to ek card khulta hai: kis date par kis list me aaya (screener hits ~100 din, 369 / Price-to-Time / Gap Up / BB last 30 trading days). Isme se "Open chart" se chart khulta hai. Gann/Gap/BB wali history `gann_history/hist.json` se aati hai (gann.py roz banata hai, sirf aaj ke hits, upcoming nahi).

## MB screener aur "369 / P2T same day" filter

- **MB (Momentum Burst)** naya screener hai, menu me **Screener** dropdown me BB ke neeche (Sector & Group Movers me nahi, Bridge me bhi nahi) (daily, koi cool-off nahi), `screeners.py` me. Chartink query ke hisaab se:
  - Common: Range expansion = |Open-Close| / |1 candle ago Open-Close| x 100 >= 100; Close Range % = (Close-Low)/(High-Low) x 100 >= 80; 1 aur 2 din pehle % change <= 2; Close <= 5000; Close x Volume / 1 crore > 20.
  - Cash group (stock F&O me nahi): aaj % change >= 4 aur Volume >= kal ka Volume.
  - Futures group (stock F&O me): aaj % change >= 0.5.
  - Futures ka alag data nahi hai, isliye F&O stocks par bhi cash OHLC / volume use hota hai. F&O list `fo_list.csv` ki aaj ki list hai (purane din ke liye bhi wahi).
  - Screenshot me "fails all ... in futures segment" wala hissa collapsed tha; maine use "stock F&O me nahi hai" maana hai.
- **369 / P2T same day:** screener pages par naya toggle (All / Either / 369 / Price-to-Time). Sirf wahi hits dikhte hain jo us hit wale din 369 ya Price-to-Time me bhi the. Rows par `369` / `P2T` chhota tag bhi lagta hai. Data `gann_history/hist.json` se aata hai, isliye sirf last 30 trading days ke liye kaam karta hai. Ye toggle har screener par hai, sirf MB par nahi.


## All swings aur dot-priority

- **All swings:** Price-to-Time aur 3-6-9 pages par Swing 10/20/30/40 ke saath ab **All swings** button hai. Isme chaaron swings ke hits ek saath dikhte hain. Har chip par swing ka naam hota hai (jaise `S10 · H x3`, `S20 · L x2`) aur detail column me bhi. Jis stock me zyada swings ek saath hit karein wo upar aata hai (jab Dot stocks "Normal order" par ho).
- **Dot stocks:** Screener pages aur Gann pages par naya **Dots first / Normal order** toggle. "Dots first" me dot wale stocks sabse upar aate hain, order: red (20%+ in 5d), orange (13%+ in 5d), purple (50%+ in 14d), yellow (50%+ in 40d). Baaki stocks apne purane order me neeche. Dot sirf purani date ke liye bante hain (jab aage ke prices aa chuke ho), isliye latest day par toggle chhupa rehta hai.

## My stock list (CSV) + 369 + Price-to-Time together

- Screener menu now has a third page: **369 + Price-to-Time** (both lists in one row; "Both only" shows stocks that have both hits, they are listed first).
- On the 369, Price-to-Time and combined pages, **My stock list** lets you upload a CSV (only symbols, no OHLCV; see `my_stocks_sample.csv`) or paste symbols. Turn on **Show only my list**. The Top 5 groups / All stocks toggle still works on top of it. The list is saved in the browser (localStorage).
- A report under the list says how many symbols were found, how many have a hit, and which are not in the scan (below the 3 cr turnover / price 20 liquidity filter, too new, or misspelled).
- `gann.py`: `SNAP_DAYS = 100`, `PX_DAYS = 140`. Snapshots now also store `el` (the liquid stocks scanned). The first run after this update rebuilds the snapshots (about 70 new days), so it takes longer; the workflow timeout is raised to 180 minutes.
- **Keep only top 5 group stocks:** in My stock list choose Weekly or Monthly basis and click "Keep only top 5 group stocks". Every stock of your list outside the top 5 groups is removed (names are shown), and "Download CSV" saves the cleaned list. Snapshots now also store `top` (top group members for w and m).
- **Sector Mapping list me ETF / fund nahi aate:** `index.html` me `FUND_SET` + `isFund()` (suffix BEES / ETF / IETF / CASE / LIQUID). Naya ETF aaye to uska naam `FUND_SET` list me add kar do.


## PB, SG Babies aur "369 / P2T first" priority

- **PB** aur **SG Babies** naye daily screeners hain (MB / BB ke saath Screener menu me), `screeners.py` me, Chartink queries ke exact criteria se. Koi cool-off nahi. Dono me liquidity: Close x Volume > 20 cr YA SMA20(Close x Volume) > 20 cr. R = High - Low.
  - **PB:** Count(40, Close > EMA50) >= 30, aur (R - Min15(R)) x 5 < Max15(R) - Min5(R) (kal ki shart ke saath OR/AND wala tree bhi waisa hi).
  - **SG Babies:** Close >= 1.8 x Min(252, Low) YA Close >= 1.19 x Close[126 din pehle] YA Close >= 1.05 x Close[65 din pehle], aur (R - Min15(R)) x 5 < Max15(R) - Min15(R).
  - Chartink ke screenshot me "A OR (A AND B)" aata hai, jo logically sirf A ke barabar hai; code me wahi tree rakha hai.
  - Move % column me us din ka % change dikhta hai (negative bhi ho sakta hai).
- **Priority (369 / P2T first):** har screener page par Dots first ke bagal me naya toggle. On karne par jo hits usi din 369 aur Price-to-Time dono me the wo sabse upar, phir koi ek me wale, phir baaki. Ye Dots first se pehle lagta hai. Gann history sirf last 100 trading days ki hai.


## RB (Repeat Burst) screener

- Naya daily screener **RB**, Screener menu me SG Babies ke neeche (Sector & Group Movers me nahi). Koi cool-off nahi; date picker se purani date ki list bhi dikhti hai.
- Default: pichle ~2 saal (500 trading days) me **6 trading din me 25%+** ki rally kam se kam **3 baar** (2 rallies ke beech kam se kam 10 trading din), aur liquidity: Close x Volume > 20 cr YA SMA20(Close x Volume) > 20 cr.
- **Page par filter buttons:** Burst 20 / 25 / 30 / 40 / 50 %+, Min bursts 3+ / 4+ / 5+, Liquidity 10 / 20 / 50 cr. Default 25%, 3+, 20 cr. Har % option ki alag ginti `screener_data.json` me aati hai, isliye buttons turant kaam karte hain.
- Row me narangi tag: kitni bursts aur last burst kab thi (`3 BURSTS · LAST 15 JUL`). "Last burst" column us last rally ka 6-din ka %. Is column par sort karne par pehle bursts ki ginti, phir last burst ka size.
- Rally ginti split / bonus adjusted close par hoti hai (original Colab script raw close leti thi).
- Constants `screeners.py` ke upar: `RB_MIN_RETURN`, `RB_THRESHOLDS`, `RB_WINDOW`, `RB_MIN_BURSTS`, `RB_GAP_DAYS`, `RB_LOOKBACK`, `RB_LIQ_CR`, `RB_LIQ_BASE_CR` (json me 10 cr se upar ke stocks aate hain).
- Workflow me koi badlav nahi. `screener_data.json` thodi badi hogi (RB ke hits har din ke liye jude hain).

## Breakout Retest A / B

- **Screener** dropdown me RB ke neeche: **Breakout Retest A** aur **Breakout Retest B** (daily, koi cool-off nahi), `screeners.py` me (ids `bra`, `brb`).
- Common: Daily RSI(14) < 65, Weekly RSI(14) > 60, Monthly RSI(14) > 60 (chalta hua week/month bhi ginta hai, Chartink jaisa), liquidity (Close x Volume > 10 cr YA SMA20 > 10 cr), range contraction (PB jaisi, R = High - Low).
- **A** me extra: pichle 3 se 7 din me kisi ek din RSI(14) > 70 aur Close 320-din ka closing high.
- **B** = A bina breakout wali shart ke (isliye A, B ka subset hai).
- Chartink query me "7 days ago" wali line me `Max(320, 3 days ago Close)` likha hai, wahi literal rakha hai. Typo theek karna ho to `screeners.py` me `BR_A_FIX_7D = True`.

Breakout Retest A/B pages ab 369 jaise chalte hain: **Top 5 groups / All stocks / IPO only (last 1 year)**, **Weekly / Monthly** window (top 5 Industry + Subgroup, wahi 20% in 5 Days / 13% in 5 Days / 13% in a Week hits se jaise gann.py me), Dots first, Max by High / Close, F&O aur 2%/5% circuit filters. Stocks wo dikhte hain jo selected date par A / B me aaye.


## Badlav (Dec 2026)

**Hataye gaye:** CT, Breakout Retest A, Breakout Retest B, SG Babies, BB aur alag Price-to-Time / 3-6-9 Time Cluster pages. **"369 + Price-to-Time" page rakha gaya hai**, saath me "369 / P2T same day" aur "369 / P2T first" toggles bhi.

**Screener menu ab:** 369 + Price-to-Time, Gap Up, MB, PB, RB, Delayed EP, Reversal.

**Liquidity filter (har screener, Sector & Group Movers, Gap Up aur 369 + Price-to-Time par):** purane "Avg turnover (50-day)" ki jagah. Do options, koi bhi 1 pass ho to stock aata hai: aaj ka turnover > 10 cr, YA 20-din avg turnover > 20 cr. Dono ke tick aur values badal sakte ho (browser yaad rakhta hai). Tick hata do to wo option ignore hota hai.
Iske liye screener_data.json ki har row ke aakhir me 2 naye columns hain (20-din avg turnover, aaj ka turnover, crore me) aur `"liq": true`. Gann snapshot me `v` (20-din) aur `td` (aaj) hain, SNAP_VER = 3.

**Conditions panel (on/off switch):** ab D4 (4% Daily), MB, PB, Delayed EP aur Reversal par hai. Jo condition screener ko define karti hai (D4 me 4% gain, MB me move %) wo "always on" hai. Cool-off wale screeners (20%/13% in 5d, 50% in 14d, 50% in 2m, weekly) par conditions sirf padh sakte ho, switch nahi, kyunki cool-off ki wajah se ek condition band karne se baaki hits badal jaate hain. RB ke apne filter buttons hain.

**Month End window:** Weekly / Monthly ke saath ab "Month End" bhi. Ye pichle mahine ki aakhri date (30 / 28 / 31) se chuni hui date tak ka window hai. Monthly waise hi hai: pichle mahine ki usi date se. Gann snapshot ke top-5 groups ke liye `gann.py` me bhi `e` window hai.

`gann.py` abhi bhi BB / Price-to-Time / 369 ka data banata hai (Gap Up aur 369 + P2T ke liye zaroori), BB page website me nahi hai.

**IPO group (Group movers):** Industry aur Subgroup dono lists me sabse upar "IPO (last 1 year)" ki row hai. Isme us screener ke saare IPO stocks aate hain (top 5 groups ki limit ke bahar ke bhi). Row par click karo to sirf wahi IPO stocks dikhte hain. Wo apne Industry / Subgroup me bhi ginte rehte hain.

**Close < filter:** Close > ke saath ab Close < bhi hai, sab screener pages, Gap Up aur 369 + Price-to-Time par.

## Sector Rotation (Sector & Group Movers menu)

Naya page **Sector & Group Movers > Sector Rotation** (`#sector-rotation`). Ye batata hai ki strong stocks ab kis Industry / Subgroup se aa rahe hain aur pehle kis se aa rahe the, yani paisa kahan se kahan ja raha hai.

- Data wahi hai jo Group Movers me hota hai: `screener_data.json` ke **20% in 5 Days, 13% in 5 Days, 13% in a Week** hits (`GRPSC`) + `sector_map.csv`. Koi naya Python / workflow change nahi.
- Hafte-hafte ka heatmap (4 / 6 / 8 weeks, Industry ya Subgroup). Har number = us hafte us group ke unique movers; rang = us hafte ke saare movers me uska hissa.
- **Now** = pichhle 2 hafte, **Before** = usse pehle ke hafte. Share ka fark (pp) dekh kar status: **Rotating IN** (share +2.5 pp aur 30%+ upar; Subgroup me 1.5 pp), **Rotating OUT** (ulta), **New leader** (ab top 5, pehle top 10 me nahi), **Steady leader** (dono me top 5).
- Upar ek line me verdict aata hai ("money is moving out of X and into Y") aur total movers per week ka trend (market me momentum badh raha hai ya thanda ho raha hai).
- Row par click karo to us group ke recent stocks khulte hain (hover chart, expand viewer aur Copy tickers kaam karte hain). Date picker se purani date par bhi rotation dekh sakte ho.
- Liquidity filter (Group Movers wala) yahan bhi lagta hai. `screener_data.json` sirf ~100 din ke hits rakhta hai, isliye 8 weeks tak hi dekha ja sakta hai.
- Thresholds `index.html` me `srCalc()` ke andar hain (`MIN`, `DT`) aur Recent weeks ka size `SRR`.

## v12: NSE charts (TradingView Lightweight Charts)
Free TradingView embed NSE symbols support nahi karta (AAPL dikhata tha), isliye `chart.html` ab apne OHLCV se candle + volume chart banata hai (`lightweight-charts.js`, repo me hi rakha hai). `charts.py` roz `gann_history/h/SYMBOL.json` banati hai (screener hits + Gann / Gap Up / BB stocks, 400 din). Files: `chart.html`, `charts.py`, `lightweight-charts.js`, `update.py`. Update workflow ek baar run karo.


## Cap Performance (Tools menu): Large / Mid / Small me kaun chal raha hai

- Page: **Tools > Cap Performance**. Data `cap_data.json` me hai, jo `caps.py` roz `update.py` se banata hai.
- Buckets: **Large** = Nifty 100, **Mid** = Nifty Midcap 150, **Small** = Nifty Smallcap 250, **Mid + Small** = MidSmallcap 400, **Other** = baaki liquid stocks.
- `cap_map.csv` (`Symbol,Cap` with L / M / S) NSE ki index lists se `caps.py` khud banata hai (25 din se purani ho to dobara). NSE index list March / September me badalti hai. Download na chale to `cap_map.csv` haath se repo me daal do, workflow us file par bhi chalta hai.
- Page par: kaun lead kar raha hai (1 / 5 / 20 din), group-wise median return, % stocks 20 / 50 EMA ke upar, 4%+ up / down ginti, trend chart (return, % > 20 EMA, % > 50 EMA) aur har cap ke top 20-din stocks.
- Numbers median stock ke hain (liquid stocks: 10-din avg turnover 10 cr se upar, price 10 se upar), index level nahi.
- Constants `caps.py` ke upar: `N_DAYS`, `LIQ_CR`, `MIN_PRICE`, `TOP_N`, `REFRESH_DAYS`.

### Mswings me Cap view

- Mswings ke **Industry / Subgroup / Cap** toggle me teesra option **Cap** hai. Groups: Large cap, Mid cap, Small cap, **Mid + Small cap** (MidSmallcap 400) aur Other.
- Cap `cap_map.csv` se aata hai (upar Cap Performance wala section). `mswings.py` har stock ke record me aakhri field `cap` (L / M / S / O) likhta hai; purane date snapshots me cap latest file se judta hai.
- IPO stocks Cap view me apne cap group me hi ginte hain (alag IPO group nahi), IPO badge ke saath.


## Watchlist Rank (Screener menu): Bonde ka momentum watchlist + TTT tightness

- Page: **Screener > Watchlist Rank** (MB / PB ke saath, `index.html` me hi, data `watchlist_data.json`, `watchlist.py` roz `update.py` se chalta hai). Workflow me koi badlav nahi.
- Rank: 1M = close / avg(close, 25), 3M = close / avg(close, 66), 6M = close / avg(close, 126). Poore liquid universe (10-din avg turnover > 10 cr, price > 10) me rank hota hai, har list ke top 25 / 30 (page par 20 / 25 / 30 / 50).
- Tightness = **TTT** (Pine "TTT - 3 Day Avg Body %"): pichle 3 poore din ke |close - open| / open x 100 ka average. Default "tight" = TTT <= 1.5%. Slider ke neeche universe ka median / bottom-quarter TTT dikhta hai, usse threshold calibrate karo.
- Extra checks (on/off): TTT <= 0.6 x stock ka apna 50-din avg body, koi ek din ki body 2.5% se badi na ho, close 50 EMA ke upar.
- Tabs: **All** (default: jo stock 1M, 3M ya 6M ke top N me hai wo sab ek table me, teeno % aur teeno rank saath), **1M**, **3M**, **6M** (sirf us list ke top N, us list ke rank se). Default order: jo zyada lists me, phir best rank. TTT header par click karo: pehle sabse tight, dobara click karo to ulta. "Copy tickers" tight stocks ko `NSE:SYMBOL,...` format me copy karta hai (TradingView import).
- Pine me [1] aaj ka chalta bar chhodta hai; EOD file me aaj ka bar poora hota hai, isliye yaha aakhri 3 bars lete hain. Kal subah Pine ka TTT yehi value dikhayega.

- **Results as of (date picker):** upar ka date picker is page par bhi chalta hai. `watchlist.py` pichle 100 trading din ke snapshots `watchlist_data.json` me rakhta hai (sirf wahi stocks jo us din 1M / 3M / 6M me se kisi ke top 50 me the, isliye file ~1 MB). Date badalne par us din ke rank aur TTT dikhte hain. Purani (single-day) `watchlist_data.json` bhi page padh leta hai, par date picker tab hi chalega jab naya `watchlist.py` ek baar chal chuka ho. `DAYS` ko `gann.SNAP_DAYS` jitna rakho.
