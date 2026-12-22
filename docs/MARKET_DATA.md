# Market data

**Status:** implemented in `market_data.py`, `smile.py` and `synthetic.py`. The yfinance adapter has been tested only against a fake client. Section 4 records one manual inspection of the source on 2026-12-22 with yfinance 1.9.0. No downloaded values are stored in this repository.

## 1. Position

- **Synthetic data is the default.** Tests, documentation, screenshots and the dashboard's first view use synthetic fixtures and never need a network.
- **CSV files are the main route for real quotes.** The user supplies a file they are entitled to use. The full pipeline runs on it offline.
- **The yfinance adapter is optional and locked.** It refuses to start unless the caller passes `permission_confirmed=True`, and it is not reachable from the command line or dashboard.
- Synthetic and downloaded results carry different labels everywhere. A failed load is reported as a failure; synthetic data is never substituted for it.

## 2. Terms of use: read before using live ingestion

- Yahoo's [data provider page](https://help.yahoo.com/kb/SLN2310.html) says information from Yahoo Finance must not be redistributed. This project therefore commits **no** downloaded data, derived smile, or screenshot of one.
- Yahoo's [terms of service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) prohibit collecting data by automated means without its permission.
- yfinance is an unofficial client. Its [README](https://github.com/ranaroussi/yfinance) says it is not affiliated with Yahoo, is meant for research and education, and that the API is for personal use only.

**Starting a download by hand does not make it permitted.** Neither does this project's adapter, its `permission_confirmed` flag or the word "optional". The flag records a statement by the caller; it does not check or grant anything. This is a summary, not legal advice.

## 3. Instruments

| | SPY options | SPX and SPXW options |
|---|---|---|
| Underlying | SPDR S&P 500 ETF shares | S&P 500 index level |
| Exercise | **American** | **European** |
| Settlement | Physical delivery of shares | Cash |
| Expiry valuation | Close (PM) | `SPX`: opening prices (AM). `SPXW`: close (PM) |
| Dividends | Discrete quarterly payments | Index is a price index; constituents pay dividends |
| Yahoo symbol | `SPY` | `^SPX` |
| Fits the BSM model? | Approximately; see section 6 | Yes, for exercise style |

Contract facts: [Cboe SPX specifications](https://www.cboe.com/tradable_products/sp_500/spx_options/specifications/). `^GSPC` and `SPX` returned no option expiries, so neither is silently mapped to `^SPX`. An SPY request never falls back to SPX, or the reverse.

## 4. Is European S&P 500 data available from this source?

**Yes, through `^SPX`, with care.** In one inspection during market hours:

- It returned 53 expiries with bids and asks. All contracts carried the root `SPX` or `SPXW`.
- **Consistency test.** Put–call parity says `C − P` is linear in strike. For the four expiries from about four weeks to one year, every near-the-money midpoint pair fitted a line within its bid–ask half-spread. At one week, 13% of pairs did not.
- The same test on SPY left 29% to 57% of pairs outside the half-spread. American exercise makes parity inexact, and unsynchronised quotes may contribute. The two causes were not separated.
- **Mixed settlement.** The March 2027 expiry listed `SPX` (AM) and `SPXW` (PM) contracts together. They expire at different times and must be grouped by root.
- The index level was labelled 15 minutes delayed.

One inspection does not prove reliability over time. The source is unofficial and can change or fail without notice.

## 5. Processing rules

**CSV format.** Columns use yfinance names. `contractSymbol`, `strike`, `bid` and `ask` are required. `quoteTime`, `lastTradeDate`, `lastPrice`, `volume`, `openInterest`, `contractSize` and `currency` are optional. Any other column is ignored, including one that shares a name with a value the engine works out itself, such as `root` or `expiry`. The spot price and the time the quotes apply to are given separately, with a time zone.

```bash
uv run optengine smile SPX --csv quotes.csv --spot 5000 --rate 0.04 --as-of 2027-01-04T15:00:00-05:00
```

**Identity.** The root, expiry, type and strike are read from the contract symbol, for example `SPXW270319C05000000`. A strike column that disagrees with the symbol is rejected.

**Selection.** The user picks an instrument, one or more listed expiries, and a strike range as K/S (default 0.8 to 1.2). An unlisted expiry is an error, not a nearest match.

**Midpoint.** `mid = (bid + ask)/2`, only for a valid two-sided quote. The last traded price is never used as a quote or a fallback.

**Quality checks.** Each rejected row keeps its first failing reason, and the counts are displayed:

| Reason, in order | Rule |
|---|---|
| `malformed_symbol` | The contract symbol or its date cannot be read |
| `wrong_root` | Not `SPX` or `SPXW` for SPX; not `SPY` for SPY |
| `non_standard` | Contract size given and not `REGULAR`, or currency given and not USD |
| `missing_quote` | Bid, ask or strike missing, not a number or infinite |
| `strike_mismatch` | Strike column and symbol disagree |
| `duplicate` | Same root, expiry, type and strike more than once. Every copy is rejected, since none can be trusted |
| `expired` | No time remains to settlement |
| `no_bid` | Bid ≤ 0 |
| `crossed` | Ask < bid |
| `wide_spread` | (ask − bid)/mid > 0.25 (configurable) |
| `outside_strikes` | Outside the chosen range |

Missing volume or open interest is shown as missing, not as zero, and does not reject a quote. Prices that pass can still break a no-arbitrage bound; the solver then reports its own status.

**Time to expiry.** Measured from the stated quote time to settlement: 16:00 New York for SPY and SPXW, 09:30 for AM-settled SPX. Divided by 365 days. Early closes on half-day sessions are not modelled.

**Timestamps.** Each chain records the time it is valued at, the underlying's quote time and any delay reported by the source. Bid–ask times are reported only if the file has a `quoteTime` column; otherwise the output says they were not supplied. **Yahoo gives no timestamp for option bids and asks**, only the last trade time. A last trade can be days old while the quote is current, so it is shown as information and never presented as the quote's age.

**Unavailable data.** A missing file, an empty chain, missing columns, an unlisted expiry, a network failure and a rate limit each give a clear message. A closed market with zero bids shows up as `no_bid` counts. Pricing pages keep working.

## 6. From quotes to a smile

- **Implied volatility is recomputed** with this project's solver. Yahoo's own `impliedVolatility` column is not used.
- **Out-of-the-money quotes only:** puts below the forward, calls at or above it. They carry the most volatility information.
- **SPX forward.** Estimated from put–call parity, as described below.
- **SPY forward.** Parity does not hold exactly for American options, so r and q are both explicit user inputs.
- **Display.** Implied volatility against K/F, with each root and expiry plotted separately. Points are markers, not a fitted curve. Quotes without a solution are counted, not hidden.

### The parity forward

For European options with the same strike, expiry **and settlement**, `C − P = e^(−rT)(F − K)`, so every pair gives a forward: `F = K + e^(rT)(C − P)`.

1. Take one root and one expiry. SPX and SPXW are never combined.
2. Match calls and puts at the same strike, within 5% of the spot. Fewer than **5 pairs** is refused as insufficient.
3. Use the **median** of the pair forwards, which tolerates a few bad quotes.
4. Each pair has a range set by its two half-spreads. If fewer than **80%** of the ranges contain the median, the set is refused as inconsistent.
5. Report the forward, pair count, consistent share, typical half-width, and the rate implied by the slope of `C − P` across strikes. That rate is a diagnostic; the user's rate is used for discounting.

The 5%, 5-pair and 80% limits are judgements, not derived values.

The model needs only F and r: `S e^(−qT) = F e^(−rT)`. **The index level therefore does not affect the SPX volatilities**, apart from choosing which strikes are near the money, so its 15-minute delay does little harm.

**What can still go wrong:**

- **Calls and puts quoted at different times.** If the index moves between them, the forward shifts and the volatilities on the two sides of the smile move apart. A small shift stays inside the bid–ask ranges and is **not detected**.
- **A wrong rate.** The pair forwards then drift with the strike. A large error is refused; a small one is not noticed.
- **Midpoints.** The true price may be anywhere in the bid–ask range. Each point reports the effect of half the spread on its volatility.

### SPY BSM ignores early exercise and assumes a continuous yield. An American option is worth at least as much as a European one, so a BSM implied volatility from an SPY price is biased **upwards** if the other inputs are right. The effect is usually largest for in-the-money puts and for calls just before a dividend. Using out-of-the-money quotes reduces it. On this project's synthetic SPY chain, where the true volatility is known, the error reaches about 0.6 volatility points at nine months. The output labels these values "European approximation" and shows the tree's American minus European value at the solved volatility as a size guide.

A smile shows that the market does not price with one constant volatility. It describes quotes at one moment and is not a forecast.
