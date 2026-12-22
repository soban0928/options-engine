# Options Pricing and Risk Analytics Engine

An educational Python engine that prices the same option three ways, by the Black–Scholes–Merton formula, a binomial tree and Monte Carlo simulation, and measures how accurate and how costly each method is.

> **Status: in development.** The pricing engine, implied volatility, smiles, risk scenarios, validation report, local API and dashboard are implemented and tested.

## What works now

- European prices and analytical Greeks, with a continuous dividend yield
- European and American prices on a Cox–Ross–Rubinstein tree (500 steps by default)
- European Monte Carlo prices (100,000 vectorised paths by default) with standard errors, confidence intervals and antithetic variates
- Implied volatility with SciPy's Brent solver, explicit failure statuses and a warning when the price barely depends on volatility
- Volatility smiles by strike and expiry from a synthetic chain or your own CSV of SPX, SPXW or SPY quotes, with quote-quality checks
- Risk scenarios with full repricing, a Greek-based explanation and the unexplained residual
- Correct handling of expiry, zero volatility, negative rates and negative yields
- Errors or warnings where a method stops being reliable, instead of a plausible wrong number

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

Print a volatility smile from the built-in synthetic chain:

```bash
uv run optengine smile SPX
```

**Real quotes:** use a CSV file you are entitled to use. An optional yfinance adapter exists, but Yahoo's terms prohibit automated collection without its permission, so it stays locked until the caller states that permission has been obtained. See [docs/MARKET_DATA.md](docs/MARKET_DATA.md).

## Install and test

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
```

```bash
uv run pytest
```

## Validation report

```bash
uv run optengine validate
```

This reruns every accuracy, convergence, coverage and timing experiment and writes the [validation report](docs/validation/REPORT.md). It uses fixed seeds and lists unfavourable results first.

## Dashboard

```bash
uv run optengine serve
```

Then open http://127.0.0.1:8000. Every calculation runs in Python.

## Documents

| Document | Contents |
|---|---|
| [Specification](docs/SPECIFICATION.md) | Scope, inputs, requirements, milestone acceptance criteria |
| [Mathematics](docs/MATHEMATICS.md) | Assumptions, formulas, units, limits, failure conditions |
| [Architecture](docs/ARCHITECTURE.md) | Modules, interfaces, dependencies, API, dashboard |
| [Validation](docs/VALIDATION.md) | Reference values, tests, tolerances, experiments |
| [Market data](docs/MARKET_DATA.md) | Instruments, quote rules, data terms, SPY and SPX differences |
| [Review handoff](REVIEW_HANDOFF.md) | Current state and open decisions |

## Limitations

Contracts and results are hypothetical model outputs unless labelled as downloaded quotes. No market data is distributed with this project. The model assumes constant volatility and rates, a continuous dividend yield and frictionless trading. Agreement between the three methods checks the numerics, not the model's realism. This is not investment advice.

## AI assistance

This project is developed with substantial assistance from Anthropic's Claude, via Claude Code. So far Claude has drafted the specification and documents from the owner's brief, and written the pricing code and tests. The owner set the scope and requirements, and reviews each milestone. This section will be updated to describe who did what as the project progresses.
