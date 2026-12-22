# Review handoff: Milestones 1 and 2

- **Date:** 2026-12-22
- **State:** M1 and M2 complete, **stopped for combined review**. M3 has not started.
- **Repository:** local only, branch `main`, no remote. Nothing has been published.

| Commit | Contents |
|---|---|
| `5accd40` | Approved specification, with market data and volatility smiles |
| `d75ab77` | M1: inputs, bounds, Black–Scholes–Merton prices and Greeks |
| `1f186bd` | M2: binomial tree and Monte Carlo |
| The commit containing this file | This handoff, and one corrected digit in a test comment |

## 1. What was built

| Module | Contents |
|---|---|
| `inputs.py` | Immutable `Contract` and `Market`; validation errors that name the field |
| `bounds.py` | Discounting, zero-volatility and expiry values, no-arbitrage bounds |
| `black_scholes.py` | European prices; five Greeks in raw and reporting units |
| `binomial.py` | CRR tree, European and American, 500 steps by default |
| `monte_carlo.py` | Vectorised plain and antithetic estimators, 100,000 paths by default |

## 2. Headline results

S = K = 100, T = 1, r = 5%, q = 0, σ = 20%, European call. The exact price is 10.450584.

| Method | Price | Error | Uncertainty | Time |
|---|---|---|---|---|
| Tree, 500 steps | 10.446585 | −0.0040 | deterministic | 0.8 ms |
| Monte Carlo, 100,000 paths | 10.3663 | −0.0843 | SE 0.0463; 95% interval 10.2756 to 10.4570 | 1.1 ms |
| Antithetic, 100,000 paths | 10.4060 | −0.0445 | SE 0.0326; 95% interval 10.3421 to 10.4699 | 0.9 ms |

Times were measured on the matching put, which does the same work.

- **Benchmarks.** All 12 BSM reference prices match within 5 × 10⁻¹³.
- **Greeks.** The largest difference from finite differences is 2 × 10⁻⁶, for Rho. The pricing equation holds within 10⁻¹¹ on 1,000 random contracts.
- **Tree convergence.** First order: fitted slopes −0.999 (even N) and −1.001 (odd N). At 500 steps the largest error over the six cases is 0.0062.
- **American prices.** The put on the contract above is 6.0888 at 500 steps and 6.0900 at 2,000; an independent finite-difference solver gives 6.0893. All six comparison contracts agree within 0.5 cents at 2,000 steps.
- **Monte Carlo intervals.** 94.8% (plain) and 94.3% (antithetic) of nominal 95% intervals contained the price over 2,000 seeds.
- **Antithetic gain at equal work.** Variance falls 24 times deep in the money, 2 times at the money and not at all far out of the money.

**The default seed gives a result 1.8 standard errors low.** That is ordinary sampling error. The seed was set in the specification before any run, and I have not changed it to look better.

Full tables: [VALIDATION.md](docs/VALIDATION.md) section 6.

## 3. Tests

| Check | Python 3.12.16 | Python 3.11.18 |
|---|---|---|
| Tests | 220 passed | 220 passed |
| NumPy / SciPy | 2.5.5 / 1.18.1 | 2.4.6 / 1.17.1 |
| Line and branch coverage | 100% | 100% |
| Ruff lint and format | pass | same source |

- 101 tests cover M1 and 119 cover M2. The suite takes about 5 seconds. It also passes from a clean clone on both versions, installed from the lockfile.
- NumPy warnings are treated as errors.
- 36 deliberate bugs were planted in a scratch copy, and the tests caught all 36.
- Continuous integration is planned for M6 and has not run.

## 4. Specification changes

**Requested at approval:** SPY and SPX option chains with yfinance and pandas, quote checks, midpoints, volatility smiles by expiry, and offline fixtures. The rules are in [MARKET_DATA.md](docs/MARKET_DATA.md). The implied-volatility bracket is now described as a supported numerical domain. The Hull textbook reference was removed.

**Made during implementation:**

| Change | Reason |
|---|---|
| The American lower bound is the zero-volatility value | It holds for every volatility and uses one function for both purposes |
| Monte Carlo returns no standard error, as well as no interval, when all payoffs are identical | An error of exactly zero would mislead |
| New warning for calls at very high total volatility | The standard error itself is then too small. Checked: coverage was below 85% |
| Payoffs above 10¹⁴⁰ are refused | A test showed that their variance overflows |
| A finite-difference solver was added to the tests | It confirms American prices with a different algorithm, which was missing at M0 |

## 5. Is European S&P 500 data available?

**Yes.** yfinance serves SPX and SPXW chains under `^SPX`, with bids and asks. In one inspection during market hours, near-the-money quotes from about four weeks to one year satisfied put–call parity within the bid–ask half-spread. SPY quotes did not, which is expected in part because SPY options are American.

Three points shape M3:

1. One expiry can mix morning-settled `SPX` and afternoon-settled `SPXW` contracts. They must be kept apart.
2. Yahoo gives no timestamp for option quotes, only for the last trade.
3. The index level is delayed by 15 minutes, so the SPX forward will come from parity.

## 6. Decision needed before M3: Yahoo's terms

- Yahoo says its Finance data [must not be redistributed](https://help.yahoo.com/kb/SLN2310.html).
- Its [general terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) prohibit automated data collection without its permission. yfinance is an unofficial automated client.

**Recommendation:** build ingestion as specified: optional, off by default, one user-requested expiry at a time, nothing saved or committed, and only synthetic data in tests, screenshots and the README. The owner decides whether to run it live.

I made two short sets of requests to Yahoo while investigating, before reading these terms, and none since. No downloaded values are in the repository.

## 7. Known limits

- The methods share one model. Their agreement says nothing about real markets.
- Tree errors oscillate with N. No smoothing or extrapolation is applied.
- American prices have no exact benchmark. The finite-difference reference has its own error of up to about 0.2 cents.
- An American tree at very low volatility can fall slightly below the exact lower bound, because it exercises only at its own time steps.
- The Monte Carlo warnings use a simple threshold of 100 samples. They are guides, not guarantees.
- Seeded results repeat for the same library versions, not across NumPy versions.
- Run times come from one laptop.

## 8. Unresolved issues

- The Yahoo decision in section 6.
- No known defects in M1 or M2.

## 9. Remaining milestones

| Milestone | Scope |
|---|---|
| **M3** | Implied volatility with SciPy's Brent solver; chain ingestion and quote checks; smiles by strike and expiry; risk scenarios and attribution |
| **M4** | One-command validation report; convergence, variance-reduction and cost experiments |
| **M5** | FastAPI backend and five-page dashboard, including smiles |
| **M6** | Clean-checkout tests on both Python versions, CI file, notices for bundled ECharts and fonts, final documents |

No third-party files are bundled yet, so no notices are needed until M5.

## 10. Suggested review order

1. `bounds.py`, then `black_scholes.py` (about 220 lines together).
2. The two-step put in `tests/test_binomial.py`, then `binomial.py`.
3. `monte_carlo.py`, especially the antithetic standard error.
4. VALIDATION section 6.

**M3 will not start until this review is complete.**
