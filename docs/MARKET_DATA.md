# Market data (planned for M3)

**Status:** approved scope, not implemented. The source was inspected on 2026-12-22 with yfinance 1.9.0. No downloaded values are stored in this repository.

## 1. Position

- **Synthetic data is the default.** Tests, documentation, screenshots and the dashboard's first view use synthetic fixtures and never need a network.
- **Live ingestion is optional.** It runs only when the user asks for it, one expiry at a time, and needs the `market` extra to be installed.
- Synthetic and downloaded results carry different labels everywhere. A failed download is reported as a failure; synthetic data is never substituted for it.

## 2. Terms of use: read before using live ingestion

- Yahoo's [data provider page](https://help.yahoo.com/kb/SLN2310.html) says information from Yahoo Finance must not be redistributed. This project therefore commits **no** downloaded data, derived smile, or screenshot of one.
- Yahoo's [terms of service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) prohibit collecting data by automated means without its permission.
- yfinance is an unofficial client. Its [README](https://github.com/ranaroussi/yfinance) says it is not affiliated with Yahoo, is meant for research and education, and that the API is for personal use only.

Whether a particular use is permitted is for the user to judge. This is a summary, not legal advice.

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

**Selection.** The user picks an instrument, one or more listed expiries, and a strike range as K/S (default 0.8 to 1.2). An unlisted expiry is an error, not a nearest match.

**Midpoint.** `mid = (bid + ask)/2`, only for a valid two-sided quote. The last traded price is never used as a quote or a fallback.

**Quality checks.** Each rejected row keeps its first failing reason, and the counts are displayed:

| Reason | Rule |
|---|---|
| `missing_quote` | Bid, ask or strike is missing or not finite |
| `no_bid` | Bid ≤ 0 |
| `crossed` | Ask < bid |
| `wide_spread` | (ask − bid)/mid > 0.25 (configurable) |
| `non_standard` | Contract size is not `REGULAR`, or an unexpected root or currency |
| `duplicate` | Repeated root, expiry, strike and type |
| `expired` | No time remains |
| `outside_strikes` | Outside the chosen range |

Missing volume or open interest is shown as missing, not as zero, and does not reject a quote. Prices that pass can still break a no-arbitrage bound; the solver then reports its own status.

**Time to expiry.** Measured from retrieval to the settlement time: 16:00 New York for SPY and SPXW, 09:30 for AM-settled SPX. Divided by 365 days.

**Timestamps.** Each chain records its retrieval time (UTC), the underlying's quote time and the delay reported by the source. **Yahoo gives no timestamp for option bids and asks**, only the last trade time. A last trade can be days old while the quote is current, so it is shown as information and never presented as the quote's age.

**Unavailable data.** No network, a rate limit, an unknown symbol, an empty chain, changed columns and a closed market with zero quotes each give a clear message. Pricing pages keep working.

## 6. From quotes to a smile

- **Implied volatility is recomputed** with this project's solver. Yahoo's own `impliedVolatility` column is not used.
- **Out-of-the-money quotes only:** puts below the forward, calls at or above it. They carry the most volatility information.
- **SPX forward.** The rate r is an explicit user input. The forward comes from near-the-money parity, `F = K + e^(rT)(C − P)`, using the median across strikes. The implied yield `q = r − ln(F/S)/T` then goes into the normal pricing functions. This limits the effect of the delayed index level.
- **SPY forward.** Parity does not hold exactly for American options, so r and q are both explicit user inputs.
- **Display.** Implied volatility against K/F, one colour per expiry, with each root plotted separately. Points are markers, not a fitted curve. Quotes without a solution are counted, not hidden.

**Limits for SPY.** BSM ignores early exercise and assumes a continuous yield. An American option is worth at least as much as a European one, so a BSM implied volatility from an SPY price is biased **upwards** if the other inputs are right. The effect is usually largest for in-the-money puts and for calls just before a dividend. Using out-of-the-money quotes reduces it. The dashboard labels these values "European approximation" and shows the tree's American minus European value at the solved volatility as a size guide.

A smile shows that the market does not price with one constant volatility. It describes quotes at one moment and is not a forecast.
