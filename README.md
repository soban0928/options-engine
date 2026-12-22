# Options Pricing and Risk Analytics Engine

An educational Python engine that prices options by the Black–Scholes–Merton formula, a binomial tree and Monte Carlo simulation, and measures how accurate and how costly each method is. It includes a local dashboard, implied volatility, volatility smiles and risk scenarios.

![Pricing page: three methods compared for a hypothetical call](docs/screenshots/1-pricing.png)

All contracts are hypothetical and all quotes in this repository are synthetic.

## Quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 if you do not have it.

```bash
uv sync --extra dev
```

```bash
uv run optengine serve
```

Open http://127.0.0.1:8000. The dashboard works offline and only this computer can reach it. Press Ctrl+C to stop it.

## What it does

- **Pricing.** European options by all three methods; American options on a Cox–Ross–Rubinstein tree. Defaults are 500 steps and 100,000 vectorised paths.
- **Uncertainty.** Standard errors, confidence intervals and antithetic variates for Monte Carlo.
- **Greeks.** Analytical Delta, Gamma, Vega, Theta and Rho, with stated units.
- **Implied volatility.** SciPy's Brent solver, with a named status when no answer exists and a warning when the price says little about volatility.
- **Volatility smiles.** By strike and expiry, from synthetic SPX, SPXW and SPY chains or your own CSV file, with quote checks and counts of rejected quotes.
- **Risk scenarios.** Full repricing, a Greek-based explanation and what the Greeks miss.
- **Honest limits.** Negative rates, expiry and zero volatility are handled. Where a method stops being reliable, it warns or refuses.

## Results

European call, S = K = 100, one year, r = 5%, no dividends, σ = 20%. The exact price is 10.450584.

| Method | Price | Error | Standard error | Median time |
|---|---|---|---|---|
| Binomial tree, 500 steps | 10.446585 | −0.0040 | none, deterministic | 0.77 ms |
| Monte Carlo, 100,000 paths | 10.366264 | −0.0843 | 0.0463 | 1.09 ms |
| Antithetic, 100,000 paths | 10.406039 | −0.0445 | 0.0326 | 0.88 ms |

- Measured convergence: tree error falls like N^−1.00, Monte Carlo error like n^−0.49. Theory says −1 and −0.5.
- For a European option, the formula is both the fastest and the most accurate. The tree is useful for American exercise, where no formula exists.
- Monte Carlo intervals are unreliable when payoffs are rare: nominal 95% intervals then covered the price in only 71% of runs, every one with a warning.

Times come from one laptop. The [validation report](docs/validation/REPORT.md) has every table, and one command regenerates it:

```bash
uv run optengine validate
```

## Dashboard

| Page | Shows |
|---|---|
| [Pricing](docs/screenshots/1-pricing.png) | Methods side by side, errors, intervals, bounds, payoff ([American put](docs/screenshots/1-pricing-american.png), [warning example](docs/screenshots/1-pricing-warning.png)) |
| [Greeks](docs/screenshots/2-greeks.png) | Values with units; curves against spot, volatility and time |
| [Convergence](docs/screenshots/3-convergence.png) | Error against work, coverage, run times, American validation |
| Implied vol and risk | [Solver](docs/screenshots/4-implied-volatility.png), smiles ([SPX](docs/screenshots/4-smiles-spx-synthetic.png), [SPY](docs/screenshots/4-smiles-spy-synthetic.png)), [scenarios](docs/screenshots/4-risk-scenarios.png) |
| [Methodology](docs/screenshots/5-methodology.png) | Equations, assumptions, the full validation report, limitations |

Every calculation runs in Python. The JavaScript only formats and draws.

## Use it from Python

```python
from optengine import Contract, ExerciseStyle, Market, OptionKind
from optengine import binomial, black_scholes, monte_carlo

market = Market(spot=100, rate=0.05, dividend_yield=0.0)
call = Contract(OptionKind.CALL, strike=100, expiry=1.0)  # years

black_scholes.price(call, market, 0.20)  # 10.4506
binomial.price(call, market, 0.20, steps=500)  # 10.4466
monte_carlo.price(call, market, 0.20, seed=20261222, paths=100_000, antithetic=True)
black_scholes.greeks(call, market, 0.20).to_reporting_units()

put = Contract(OptionKind.PUT, 100, 1.0, ExerciseStyle.AMERICAN)
binomial.price(put, market, 0.20)  # 6.0888, against 5.5735 for the European put
```

Rates, yields and volatility are decimals per year, and expiry is in years of 365 days.

## Use it from the command line

Print a smile from the synthetic SPX chain:

```bash
uv run optengine smile SPX
```

Use your own quotes (replace the file, price, time and rate with yours):

```bash
uv run optengine smile SPX --csv my_chain.csv --spot 5000 --as-of 2026-12-22T10:00:00-05:00 --rate 0.04
```

Serve on another port:

```bash
uv run optengine serve --port 8010
```

## Market data

**No live market data is used, and no result here is a calibration to a real market.** To use real quotes, supply a CSV file you are entitled to use. An optional yfinance adapter exists, but Yahoo's terms prohibit automated collection without its permission. It is locked, cannot be reached from the dashboard, API or command line, and has never been run against Yahoo. See [docs/MARKET_DATA.md](docs/MARKET_DATA.md).

SPY options are American. Their volatilities here come from a European model and are labelled as an approximation.

## Tests

```bash
uv run pytest
```

Browser tests need Google Chrome or Chromium and are skipped without it. Lint and format checks:

```bash
uv run ruff check . && uv run ruff format --check .
```

A GitHub Actions workflow is set up to run the same checks on Python 3.11 and 3.12.

## Documents

| Document | Contents |
|---|---|
| [Specification](docs/SPECIFICATION.md) | Scope, inputs, requirements, decisions |
| [Mathematics](docs/MATHEMATICS.md) | Assumptions, formulas, units, limits |
| [Architecture](docs/ARCHITECTURE.md) | Modules and design choices |
| [API](docs/API.md) | Endpoints, fields, errors, limits |
| [Validation](docs/VALIDATION.md) | Tests, tolerances, experiments |
| [Market data](docs/MARKET_DATA.md) | Instruments, quote rules, data terms |
| [Review handoff](REVIEW_HANDOFF.md) | State of the project and known limitations |

## Limitations

- The model assumes constant volatility and rates, a continuous dividend yield and frictionless trading. Real markets break all of these.
- The three methods share that model, so their agreement checks the arithmetic, not the realism.
- American Greeks and American implied volatility are not included.
- American prices have no exact benchmark. They are checked against an independent finite-difference solver.
- This is an educational project, not investment advice.

## AI assistance

This project was developed with substantial assistance from Anthropic's Claude, through Claude Code. Claude drafted the specification and documents, and wrote the code and tests. The owner set the scope and requirements, approved the design decisions and reviewed the milestone handoffs.

## Licence

[MIT](LICENSE). The bundled Apache ECharts library and the Inter and IBM Plex Mono fonts keep their own licences: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
