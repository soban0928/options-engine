# Final review handoff: Milestones 0 to 6

- **Date:** 2026-12-22
- **State:** all milestones complete, **stopped for the final independent review**.
- **Repository:** local only, branch `main`, no remote. Nothing has been published.

## 1. Commits

| Commit | Contents |
|---|---|
| `5accd40` | M0: specification |
| `d75ab77`, `1f186bd` | M1: Black–Scholes and Greeks. M2: tree and Monte Carlo |
| `bef9ed3`, `72de6f9` | M1 and M2 handoff |
| `55b544a`, `0119276` | M3: implied volatility, market data, risk; and a warning fix |
| `a04b2f8`, `80f6cfd` | M4: validation report; and handoff |
| `93557de` | **M5: API and dashboard** |
| `e458b7a` | **M6: release preparation** |
| The commit containing this file | This handoff |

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
| CI configuration for Python 3.11 and 3.12 | Written, **never run on GitHub** |

## 4. Tests

| Check | Python 3.12.16 | Python 3.11.18 |
|---|---|---|
| Full suite | 455 passed | 455 passed |
| Fresh clone from the lockfile | 455 passed | 455 passed |
| Fresh clone: validation report | 31 of 31 checks | 31 of 31 checks |
| Fresh clone: dashboard starts | yes | yes |
| Ruff lint and format | pass | pass |
| Line and branch coverage | 99% | not measured |

- 329 tests are from M1 to M4 and still pass. M5 and M6 added 126, of which 19 drive a real browser.
- Seven statements are uncovered. They are error branches that the API's limits make unreachable or very unlikely, and the call that would contact Yahoo.
- The built package was installed in a separate environment, where the dashboard and stored report both work.
- **Planted bugs:** 29 were put into the API and dashboard code. The tests caught 26. Two misses were real gaps: one test could never fail, and one check looked in the wrong place. Both are fixed. The third changes nothing.

## 5. Numerical results

No pricing code changed in M5 or M6. Rerunning the report reproduced every stored number except run times.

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
| Personal details in commit records | **The author's name and university email, on every commit** |

- **Licences.** The project is MIT. ECharts 6.1.0 (Apache 2.0) and the Inter and IBM Plex Mono fonts (OFL 1.1) are bundled unmodified with their licence texts. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Market data.** All quotes are synthetic, including those in screenshots.
- **AI assistance** is acknowledged in the README and on the methodology page.

## 9. Decision before publishing

**Commit email.** Publishing makes the university email address public. To avoid that, the commits must be rewritten with a private address such as GitHub's no-reply one. That changes every commit hash, including those in this file, so it should be done once, after the review.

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

- CI has not run on GitHub. The first push will show whether it passes there.
- Permission from Yahoo has not been established, so the adapter stays locked and unverified.
- No known defects.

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

**Nothing will be published until this review is complete.**
