# Final review handoff: Milestones 0 to 6

- **Date:** 2026-12-22
- **State:** all milestones complete. The independent source review is done and its two defects are fixed. Published on 2026-12-22 with the owner's approval.
- **Repository:** [soban0928/options-engine](https://github.com/soban0928/options-engine), branch `main`.

## 1. Commits

| Commit | Contents |
|---|---|
| `07c14a2` | M0: specification |
| `8aeae62`, `521ef4a` | M1: Black–Scholes and Greeks. M2: tree and Monte Carlo |
| `7023476`, `0b9b3e2` | M1 and M2 handoff |
| `bed876a`, `81a5892` | M3: implied volatility, market data, risk; and a warning fix |
| `ba3579e`, `e09c107` | M4: validation report; and handoff |
| `e4e617b` | M5: API and dashboard |
| `46c6ff8`, `099cb7f` | M6: release preparation; and handoff |
| `2771c84` | **Fixes from the independent review** |
| `11c0d12` | Handoff after the independent review: the first published commit |
| `18517ff` | Records publication and the first CI result |
| The commit containing this file | Simplifies the AI attribution |

Every hash changed when the commit records were edited (section 9). Files, authors and dates did not. Older versions of this file quote hashes that no longer exist.

### Fixes from the independent review

The reviewer reproduced all 31 validation checks and the benchmark prices, and found two defects.

| Defect | Cause | Now |
|---|---|---|
| `POST /api/smile/csv` returned 500 if the file had a column named `root` | The engine adds columns with that name. `expiry`, `kind` and `symbol_strike` failed the same way | Columns the engine does not use are ignored. The smile is the same as without them |
| `POST /api/price` returned 500 for an expiry such as `1e-320` days | The tree's time step rounded to exactly zero, giving zero divided by zero. Tree convergence and scenarios failed the same way | The tree refuses and says why. In `/api/price` its price is null with the reason, and other methods still answer |

- **Tests:** 55 regression tests were added. Those for the reported failures were confirmed to fail on the old code.
- **Wider search:** reserved headers and extreme expiries and volatilities were tried against the calculation endpoints. There were 83 server errors before the fixes and none after.
- **Ordinary results:** 600 random tree prices and refusals are identical to the last bit before and after.

## 2. Install and run

```bash
uv sync --extra dev
```

```bash
uv run optengine serve
```

Open http://127.0.0.1:8000. Other commands:

| Task | Command |
|---|---|
| All tests | `uv run pytest` |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` |
| Validation report | `uv run optengine validate` |
| Synthetic smile | `uv run optengine smile SPX` |

## 3. What is complete

| Capability | State |
|---|---|
| Black–Scholes–Merton prices and five analytical Greeks | Done |
| European and American tree prices, 500 steps by default | Done |
| Vectorised Monte Carlo, 100,000 paths, intervals, antithetic variates | Done |
| Implied volatility with SciPy's Brent solver | Done |
| SPX, SPXW and SPY chains with pandas; smiles by strike and expiry | Done with synthetic data and CSV files |
| Live yfinance ingestion | Adapter written, **locked and never run against Yahoo** |
| Risk scenarios and attribution | Done |
| One-command validation report | Done |
| FastAPI service and five-page dashboard | Done |
| CI configuration for Python 3.11 and 3.12 | Done. The [first run](https://github.com/soban0928/options-engine/actions/runs/51182670591), on the commit that is now `11c0d12`, passed on both versions |

## 4. Tests

| Check | Python 3.12.16 | Python 3.11.18 |
|---|---|---|
| Full suite | 510 passed | 510 passed |
| Fresh clone from the lockfile | 510 passed | 510 passed |
| Fresh clone: validation report | 31 of 31 checks | 31 of 31 checks |
| Fresh clone: dashboard starts | yes | yes |
| Ruff lint and format | pass | pass |
| Line and branch coverage | 99% | not measured |

- 329 tests are from M1 to M4 and still pass. M5 and M6 added 126, of which 19 drive a real browser. The review fixes added 55.
- Five statements are uncovered: rarely reached error branches, and the call that would contact Yahoo.
- The built package was installed in a separate environment, where the dashboard and stored report both work.
- **Planted bugs:** 29 were put into the API and dashboard code. The tests caught 26. Two misses were real gaps: one test could never fail, and one check looked in the wrong place. Both are fixed. The third changes nothing.

## 5. Numerical results

The review fix changed the tree only where it used to crash. Rerunning the report on Python 3.12 reproduced every stored number except run times. On 3.11, which uses an older NumPy, a few values also differ by rounding, near 10⁻¹⁵.

European call, S = K = 100, one year, r = 5%, q = 0, σ = 20%. Exact price 10.450584.

| Method | Price | Error | Standard error | Median time |
|---|---|---|---|---|
| Tree, 500 steps | 10.446585 | −0.0040 | deterministic | 0.77 ms |
| Monte Carlo, 100,000 paths | 10.366264 | −0.0843 | 0.0463 | 1.09 ms |
| Antithetic, 100,000 paths | 10.406039 | −0.0445 | 0.0326 | 0.88 ms |

- **Greeks** match finite differences within 2.2 × 10⁻⁶.
- **Convergence order:** tree −1.00, Monte Carlo −0.49 (theory: −1 and −0.5).
- **American prices** are within 0.2 cents of an independent method at 2,000 steps, and 0.51 cents at 500.
- **Implied volatility:** exact prices recover it almost perfectly when the price depends clearly on volatility. With prices rounded to a cent, the largest error without a warning is 0.62 points.
- **Synthetic smiles:** largest error 0.09 points for SPX and SPXW, and 0.62 points for SPY's European approximation.

**Unfavourable results**
- Nominal 95% intervals covered the price in only 71% to 73% of runs with rare payoffs or 300% volatility. Every such run warned.
- The Greek estimate misses 47% of the loss when spot falls 20% and volatility rises 20 points.
- Puts quoted after a 0.2% index move are not detected, and volatilities are then wrong by up to 0.25 points.

## 6. API

Full reference: [docs/API.md](docs/API.md).

| Endpoint | Purpose |
|---|---|
| `GET /api/meta` | Limits, defaults, units |
| `POST /api/price` | All applicable methods, with errors and intervals |
| `POST /api/greeks`, `POST /api/curve` | Greeks at a point, and curves |
| `POST /api/convergence/tree`, `POST /api/convergence/monte-carlo` | Error against work |
| `POST /api/implied-volatility` | Volatility or a named status |
| `POST /api/scenarios` | Repricing, attribution, grid |
| `GET /api/smile/synthetic`, `GET /api/smile/synthetic.csv` | Invented chains as smiles, or as a file |
| `POST /api/smile/csv` | Smiles from an uploaded chain |
| `GET /api/validation` | Stored validation report |

- It listens on this computer only, stores nothing and has no live-data endpoint.
- The default price request takes about 6 ms, an American one 64 ms and an American grid about 130 ms, measured in process. The target was 200 ms for the pricing page.

## 7. Dashboard

Checked in Google Chrome at 1440, 1024, 768 and 390 px, automatically and by eye.

| Checked | Result |
|---|---|
| Console errors, missing files, outside requests | None |
| Page overflow, cut-off text, blank charts | None. Wide tables scroll inside their panels |
| Shown values against the API | Match |
| American exercise | Black–Scholes and Monte Carlo are switched off, with the reason |
| Warnings, undefined Greeks, refused trees, stopped server | Shown clearly |
| CSV upload | Valid file accepted; malformed file refused |

**Faults found by looking at screenshots, now fixed.** The chart library rounded reference lines to two decimals, so a benchmark of 0.0286 was drawn at 0.03. The numbers in the tables were always right. A clipped table, an overlapping label and a stray "null" were also fixed.

**Screenshots** are in [docs/screenshots](docs/screenshots/), all from synthetic data: [pricing](docs/screenshots/1-pricing.png), [American put](docs/screenshots/1-pricing-american.png), [warning](docs/screenshots/1-pricing-warning.png), [Greeks](docs/screenshots/2-greeks.png), [convergence](docs/screenshots/3-convergence.png), [implied volatility](docs/screenshots/4-implied-volatility.png), [SPX smiles](docs/screenshots/4-smiles-spx-synthetic.png), [SPY smiles](docs/screenshots/4-smiles-spy-synthetic.png), [scenarios](docs/screenshots/4-risk-scenarios.png), [methodology](docs/screenshots/5-methodology.png), [narrow screen](docs/screenshots/narrow-pricing.png).

## 8. Privacy and licence audit

Every version of every file in the Git history was searched, along with commit messages.

| Looked for | Found |
|---|---|
| Private study or career material | None |
| Passwords, keys, tokens | None |
| Local file paths, usernames, email addresses in files | None |
| Downloaded market data | None |
| Personal details in commit records | GitHub username and GitHub no-reply address only |
| Personal details in screenshot metadata | None |

- **Licences.** The project is MIT. ECharts 6.1.0 (Apache 2.0) and the Inter and IBM Plex Mono fonts (OFL 1.1) are bundled unmodified with their licence texts. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Market data.** All quotes are synthetic, including those in screenshots.
- **AI assistance.** Directed by me and developed with Slight AI assistance.

## 9. Commit records

Every commit now uses the owner's GitHub no-reply address, and this repository is set to use it for new commits. Automated co-author trailers were later removed from the commit messages. Each time, every rewritten commit was compared with the original: files, dates, names and the rest of each message are identical.

## 10. Differences from the approved specification

| Change | Reason |
|---|---|
| A method that cannot run returns `null` and a reason in `/api/price`, not an error | One failing method should not hide the others |
| Unreadable CSV files return 422, not 503 | The upload is at fault, not a service. No live source is exposed |
| Playwright added as a development dependency | You asked for automated browser tests. It is not needed to run the project |
| The antithetic colour is a darker green | The planned one failed a colour-blindness check |
| `GET /api/smile/synthetic.csv` added | Gives users a correct example file to try the upload |
| `api/results.py` added beside `app.py` and `schemas.py` | Keeps routes separate from building results |

## 11. Known limitations

- All methods share one model. Their agreement says nothing about real markets.
- **No live market calibration has been done.** Smile results are synthetic.
- SPY volatilities are a European approximation and tend to be too high.
- American Greeks and American implied volatility are out of scope.
- Holidays and early closes are not modelled in expiry times.
- An American tree with very few steps can fall below its exact lower bound. It warns.
- The dashboard was tested in Chrome only, not Safari or Firefox, and not with a screen reader.
- The service has no login. It must not be placed on a public network.
- Run times come from one laptop.

## 12. Unresolved

- Permission from Yahoo has not been established, so the adapter stays locked and unverified.
- No known defects. Both review findings are closed.

## 13. Repository structure

```
├── README.md, REVIEW_HANDOFF.md, LICENSE, THIRD_PARTY_NOTICES.md
├── pyproject.toml, uv.lock, .python-version
├── .github/workflows/ci.yml
├── docs/
│   ├── SPECIFICATION, MATHEMATICS, ARCHITECTURE, API, VALIDATION, MARKET_DATA (.md)
│   ├── validation/        REPORT.md, report.json (generated)
│   └── screenshots/
├── src/optengine/
│   ├── inputs.py, bounds.py
│   ├── black_scholes.py, binomial.py, monte_carlo.py, implied_vol.py
│   ├── market_data.py, synthetic.py, smile.py, scenarios.py
│   ├── cli.py
│   ├── validation/        references, finite_difference, experiments, report
│   └── api/               schemas, results, app, static/
└── tests/                 one file per module, plus test_api.py and test_browser.py
```

## 14. Suggested review order

1. Run the dashboard and try the American, warning and CSV cases.
2. `api/schemas.py`, then `api/results.py`: check the unit conversions.
3. `js/pages/pricing.js`: confirm it only displays.
4. The findings at the top of the [validation report](docs/validation/REPORT.md).
5. Sections 9 to 12 above.

**Published on 2026-12-22, after the independent review and the owner's approval.**
