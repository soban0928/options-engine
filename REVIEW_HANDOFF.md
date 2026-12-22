# Review handoff: Milestones 3 and 4

- **Date:** 2026-12-22
- **State:** M3 and M4 complete, **stopped for review**. M5 has not started.
- **Repository:** local only, branch `main`, no remote. Nothing has been published.

| Commit | Contents |
|---|---|
| `55b544a` | M3: implied volatility, option chains, smiles and risk scenarios |
| `0119276` | A fix to an M3 warning, found by the M4 experiments (section 3) |
| `a04b2f8` | M4: one-command validation report and experiments |
| The commit containing this file | This handoff |

Earlier milestones: `5accd40` specification, `d75ab77` M1, `1f186bd` M2.

## 1. What was built

| Module | Contents |
|---|---|
| `implied_vol.py` | Brent solver, six explicit statuses, uncertainty warning |
| `market_data.py` | SPX, SPXW and SPY identification, settlement times, quote checks, CSV provider, locked yfinance adapter |
| `smile.py` | Parity forward for SPX, volatility by strike and expiry |
| `scenarios.py` | Full repricing, Greek attribution, residual, spot and volatility grid |
| `synthetic.py` | Invented chains with a known smile |
| `validation/` | Experiments and the report behind `optengine validate` |

Two commands to try:

```bash
uv run optengine smile SPX
```

```bash
uv run optengine validate
```

## 2. Results

`optengine validate` passes all 31 checks in about eight seconds. The full tables are in the generated [validation report](docs/validation/REPORT.md). A second run gave the same numbers, apart from run times. All M1 and M2 benchmark values are unchanged.

### Pricing methods

European call, S = K = 100, T = 1, r = 5%, q = 0, σ = 20%. Exact price 10.450584.

| Method | Price | Error | Uncertainty | Median time |
|---|---|---|---|---|
| Tree, 500 steps | 10.446585 | −0.0040 | deterministic | 0.8 ms |
| Monte Carlo, 100,000 paths | 10.3663 | −0.0843 | SE 0.0463 | 1.1 ms |
| Antithetic, 100,000 paths | 10.4060 | −0.0445 | SE 0.0326 | 0.9 ms |

- **Reference prices** match within 5 × 10⁻¹³, and **Greeks** match finite differences within 2.2 × 10⁻⁶.
- **Tree:** the fitted order is −1.00 for even and odd N. The largest error at 500 steps over 12 contracts is 0.0062.
- **Monte Carlo:** the fitted order is −0.49 for both estimators (theory: −0.5).
- **American prices** agree with the finite-difference solver within 0.2 cents at 2,000 steps, and 0.51 cents at 500.

### Implied volatility

2,700 contracts across moneyness, expiry, volatility, rate and yield:

| Input price | Result |
|---|---|
| Exact, vega ≥ 1 | Largest error 6 × 10⁻¹⁴ |
| Exact, no measurable time value | 756 refused (28%); the grid includes many on purpose |
| Rounded to a cent, no warning | 1,594 solved; median error 0.012 points, largest 0.62 |
| Rounded to a cent, warned | 82 solved; largest error 44 points |

All six statuses occur when expected.

### Volatility smiles from synthetic quotes

| Chain | Usable quotes | Largest error | Largest error against the bid–ask effect |
|---|---|---|---|
| SPX and SPXW, 5 series | 381 | 0.09 points | 0.27 times |
| SPY, 3 series, European approximation | 229 | 0.62 points | 6.3 times |

The estimated SPX forwards are within 0.011 of the true value, on an index at 5,000.

### Risk scenarios

One long call as above, five days elapsed:

| Spot, volatility | Full repricing | Greek estimate | Residual |
|---|---|---|---|
| −1%, +1 point | −0.339 | −0.340 | +0.001 |
| −5%, +5 points | −1.149 | −1.161 | +0.012 |
| −20%, +20 points | −2.975 | −1.567 | −1.408 |

### Unfavourable results

- The default seed is unlucky: the average absolute z is 1.43, against about 0.8 expected. The seed has not been changed.
- Nominal 95% intervals contained the price in only 71% of runs with rare payoffs and 73% at 300% volatility. Every one of those runs carried a warning.
- The tree error grew in 7 of 60 comparisons with the next larger N.
- Antithetic sampling gives no gain far out of the money.
- The Greek estimate misses 47% of the result in the largest downward shock.
- If puts are quoted after the index has moved 0.2%, the forward is still accepted, and volatilities are wrong by up to 0.25 points.

## 3. A fault found and fixed

The M3 warning for poorly identified volatility used the slope at the solution. For prices within half a cent of their lower bound, that slope can look healthy: one contract with a true volatility of 2% solved to 8.9% **with no warning**.

The solver now also solves at both ends of the price range and reports the larger move. That bounds the error instead of estimating it. A solve takes about 0.07 ms instead of 0.03 ms. The volatilities themselves did not change. Three regression tests cover it.

## 4. Market data status

| Item | Status |
|---|---|
| CSV ingestion | Works from file to smile; tested with synthetic files |
| yfinance adapter | Written and tested against a fake. **Never run against Yahoo** |
| Requests to Yahoo in M3 and M4 | None |
| Downloaded data in the repository | None |

- **Permission.** The adapter refuses to start unless the caller passes `permission_confirmed=True`. This records a statement; it does not create permission. It is not available from the command line and will not be in the dashboard.
- **SPX forwards** come from put–call parity: the median over pairs with matching strike and settlement, within 5% of spot. At least five pairs are needed, and 80% must be consistent.
- **Timestamps.** The last-trade time is kept separate and never treated as a quote time. Smiles say when the quote time is unknown.
- **SPY** results are labelled as a European approximation and show the size of the early-exercise premium.

The rules are in [MARKET_DATA.md](docs/MARKET_DATA.md).

## 5. Tests

| Check | Python 3.12.16 | Python 3.11.18 |
|---|---|---|
| Full suite | 329 passed | 329 passed |
| Clean clone from the lockfile | 329 passed; report 31 of 31 | 329 passed; report 31 of 31 |
| Line and branch coverage | 99% | not measured |
| Ruff lint and format | pass | same source |

- One statement is not covered: the call that would contact Yahoo.
- **Planted bugs:** the tests caught 74 of 75, one of them only after I added a missing test. The other changed no result, because the check it removed was redundant; I deleted that check.
- **The report as a check:** nine bugs were planted, and all nine now make it fail. Two passed at first, so I added stricter checks. One of those exposed the fault in section 3.
- No test checks a run time. Continuous integration is planned for M6 and has not run.

## 6. Specification changes

| Change | Reason |
|---|---|
| Implied-volatility uncertainty is solved, not estimated from the slope | Section 3 |
| `validation/` is a package, not one `experiments.py` file | Experiments, references and report writing are separate jobs |
| Benchmark contracts and the finite-difference solver moved from `tests/` into the package | The report and the tests share one copy |
| Results are generated in `docs/validation/`, replacing hand-copied tables | They cannot go out of date unnoticed |
| `binomial.price_with_warnings` added in M3 | An American tree can fall below its exact lower bound; the API must pass this on |

**Your request on warnings.** ARCHITECTURE section 5 now requires every API response to carry the engine's warnings unchanged. This covers the Monte Carlo high-volatility warning and the American lower-bound warning. A missing standard error is `null`, never 0. M5 must implement and test this.

## 7. Known limitations

- All methods share one model. Their agreement says nothing about real markets.
- Smile recovery is measured on synthetic quotes that follow the model. Real quotes will be worse.
- Small timing mismatches between calls and puts cannot be detected from the quotes.
- SPX expiry times use the scheduled opening or close. Holidays and early closes are not modelled.
- American implied volatility is out of scope, so SPY volatilities are biased upwards.
- An American tree with few steps can fall well below its lower bound: by 2.25 in the worst one-step case found. It warns.
- American references carry their own error of up to about 0.2 cents.
- Run times come from one laptop.

## 8. Unresolved issues

- **Yahoo permission** has not been established, so the adapter stays locked and unverified.
- No known defects in M1 to M4.

## 9. Remaining work

**M5: API and dashboard**
- FastAPI on 127.0.0.1 with the endpoints in ARCHITECTURE section 5
- Five pages, with smiles on the implied-volatility page and the stored report on the methodology page
- Synthetic data by default; CSV upload kept in memory; no live download
- Warnings and data source shown beside every result; no pricing formulas in JavaScript
- API tests and a manual browser check at three widths

**M6: release preparation**
- CI on both Python versions, and licence notices for bundled ECharts and fonts
- Final documents, an updated AI acknowledgement, and screenshots from synthetic data only
- A check that private material is absent; publishing only after separate approval

## 10. Suggested review order

1. The findings at the top of the [validation report](docs/validation/REPORT.md)
2. `implied_vol.py`, with MATHEMATICS section 8
3. `estimate_forward` in `smile.py`, with MARKET_DATA section 6
4. `scenarios.py`, with MATHEMATICS section 9
5. `validation/experiments.py`, one experiment at a time

**M5 will not start until this review is complete.**
