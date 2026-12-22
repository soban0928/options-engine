# Architecture

**Status:** approved. Modules are built milestone by milestone; SPECIFICATION section 7 says which.

## 1. Overview

```
browser (vanilla JS + bundled ECharts)     formats and draws only
        │  JSON over localhost
        ▼
api/app.py + api/schemas.py                percent ↔ decimal, days ↔ years, limits, error mapping
        ▼
validation/   smile.py   scenarios.py      combine the pricing methods
        ▼          (smile.py also reads cleaned quotes from market_data.py)
        ▼
black_scholes.py  binomial.py  monte_carlo.py  implied_vol.py
        ▼
inputs.py   bounds.py                      validated inputs, no-arbitrage limits
```

Imports go downwards only. The engine does not import the API, and a test enforces it. There is no database, cache, background worker or build step.

## 2. Modules

```
options-engine/
├── pyproject.toml, uv.lock, .python-version
├── README.md, REVIEW_HANDOFF.md, LICENSE, THIRD_PARTY_NOTICES.md
├── docs/                      SPECIFICATION, MATHEMATICS, ARCHITECTURE, VALIDATION, MARKET_DATA
├── src/optengine/
│   ├── inputs.py              Contract, Market, enums, validation
│   ├── bounds.py              discounting, zero-volatility limits, no-arbitrage bounds
│   ├── black_scholes.py       price, greeks
│   ├── binomial.py            CRR price, minimum valid N
│   ├── monte_carlo.py         plain and antithetic estimators
│   ├── implied_vol.py         bracketed solver, statuses, diagnostics
│   ├── market_data.py         chain download (yfinance), cleaning and midpoints (pandas)
│   ├── synthetic.py           invented chains with a known smile; the default data
│   ├── smile.py               parity forwards, implied volatility by strike and expiry
│   ├── scenarios.py           shocks, grid, attribution
│   ├── validation/
│   │   ├── references.py      benchmark contracts and stored prices, shared with the tests
│   │   ├── finite_difference.py   independent American prices, shared with the tests
│   │   ├── experiments.py     one function per report section
│   │   └── report.py          writes docs/validation/REPORT.md and report.json
│   ├── cli.py                 optengine smile | validate (serve in M5)
│   └── api/
│       ├── app.py, schemas.py
│       └── static/            index.html, css/, js/, vendor/echarts-6.1.0/, fonts/
└── tests/                     one file per module, plus test_api.py
```

## 3. Core interfaces

```python
class OptionKind(StrEnum):    CALL = "call"; PUT = "put"
class ExerciseStyle(StrEnum): EUROPEAN = "european"; AMERICAN = "american"

@dataclass(frozen=True, slots=True)
class Contract:
    kind: OptionKind
    strike: float
    expiry: float            # years
    style: ExerciseStyle = ExerciseStyle.EUROPEAN

@dataclass(frozen=True, slots=True)
class Market:
    spot: float
    rate: float              # continuous, decimal
    dividend_yield: float = 0.0

# Signatures only
black_scholes.price(contract, market, volatility) -> float
black_scholes.greeks(contract, market, volatility) -> Greeks
binomial.price(contract, market, volatility, steps=500) -> float
monte_carlo.price(contract, market, volatility, *, seed, paths=100_000, antithetic=False, confidence=0.95) -> MonteCarloResult
binomial.price_with_warnings(contract, market, volatility, steps=500) -> TreeResult
implied_vol.solve(contract, market, observed_price, price_uncertainty=0.005) -> ImpliedVolResult
market_data.clean(snapshot, rules=None) -> CleanChain
smile.build_smiles(chain, rate, dividend_yield=None) -> SmileSet
scenarios.evaluate(contract, market, volatility, quantity, shock, steps=500) -> ScenarioResult
```

**Why volatility is a separate argument.** It is the unknown in the implied-volatility problem, so it does not belong in `Market`.

**Why plain functions.** Three methods do not need a class hierarchy, a registry or a strategy pattern.

**Why the seed is required.** A caller must choose it, so no result can be accidentally unrepeatable. `paths` counts payoff evaluations, so plain and antithetic runs with the same `paths` do equal work.

**Why scalar pricing.** One option per call keeps the code close to the equations. NumPy is used where the arrays are large: across tree nodes and Monte Carlo draws. A scratch prototype priced 1,000 BSM options in about 0.5 ms with a loop, which is ample for curves and grids.

**Errors.** `InvalidInputError(field, message)` covers bad values and `NumericalLimitError` covers invalid tree probabilities and overflow, and `UndefinedGreeksError` covers Greeks at expiry or zero volatility. All derive from `ValueError`. An implied-volatility failure is an expected outcome, so it is a returned status, not an exception.

## 4. Dependencies

| Package | Use | Reason |
|---|---|---|
| numpy ≥ 1.26 | Trees, random numbers | Core requirement |
| scipy ≥ 1.13 | `special.ndtr`, `optimize.brentq` | Accurate normal tails; a proven root finder |
| fastapi ≥ 0.115, pydantic ≥ 2.7,<3, uvicorn ≥ 0.30 | Local API | Required; same bounds as the volatility engine |
| pandas (M3) | Option-chain tables | Required; used only by `market_data.py` and `smile.py` |
| yfinance (M3, optional extra `market`) | Chain download | Imported only inside the adapter, so everything else works without it. The adapter refuses to run unless the caller states that permission has been obtained |
| tzdata (Windows only) | New York settlement times | Other systems include time zone data |
| **Development:** pytest, pytest-cov, ruff, httpx | Tests, lint, API test client | Same as the volatility engine |

- **Not used:** matplotlib, QuantLib, numba, Playwright. QuantLib would be a good outside benchmark, but it adds a heavy dependency; VALIDATION explains the independent checks used instead (D9).
- **Build:** hatchling, `requires-python = ">=3.11"`, `uv.lock` committed. Python 3.12 is the default and 3.11 is also tested.
- **Resolution check, 2026-12-22.** These bounds resolve on both versions, with different NumPy (2.4.6 and 2.5.5) and SciPy (1.17.1 and 1.18.1) releases. No test may depend on exact random values.

## 5. API

Local only, bound to 127.0.0.1. Calculations use POST with a JSON body. They are stateless: the same request gives the same response.

| Endpoint | Returns |
|---|---|
| `GET /api/meta` | Version, input limits, units and defaults, so that the frontend hard-codes none |
| `POST /api/price` | BSM, tree and Monte Carlo prices as applicable; differences; bounds; parity gap |
| `POST /api/greeks` | Raw and reporting values with units, or a reason they are undefined |
| `POST /api/curve` | A price or Greek against spot, volatility or expiry (at most 201 points) |
| `POST /api/convergence/tree` | Error against N, odd and even labelled |
| `POST /api/convergence/monte-carlo` | Error and standard error against n, plain and antithetic |
| `POST /api/implied-volatility` | Volatility, status, diagnostics, warnings |
| `POST /api/scenarios` | Spot and volatility grid, plus attribution for European options |
| `GET /api/smile/synthetic` | The default synthetic smile |
| `POST /api/smile/csv` | Smiles from a CSV file the user supplies, with rejection counts, timestamps, source and warnings |
| `GET /api/validation` | The stored `report.json`, with machine and versions |

- **Units.** Requests carry percentages and days in fields that say so (`volatility_pct`, `expiry_days`). Conversion happens once, in `schemas.py`.
- **Errors.** Invalid fields and numerical limits return 422 with the field and a plain message. An unsolvable implied volatility returns 200 with its status, because it is a valid answer.
- **Warnings are part of the result.** Every response that contains a price, volatility or scenario has a `warnings` list, passed on unchanged from the engine, and the page shows it beside the number. This covers rare payoffs and heavy tails in Monte Carlo, an American tree below its lower bound (`price_with_warnings`, not `price`), poorly identified implied volatility and the SPY approximation. A missing standard error is `null`, never 0.
- **Market data failures** return 503 with a cause and never synthetic data in its place.
- **No live endpoint.** The yfinance adapter is not exposed through the API or dashboard while permission is unresolved. Uploaded quotes stay in memory and are not written to disk.
- **JSON.** NaN and infinity are never sent. Undefined values are `null` with a reason. This includes an implied-volatility uncertainty with no finite limit.
- **Work limits.** N ≤ 5,000, n ≤ 1,000,000 and at most 21 × 15 grid cells. Grid trees are limited to 500 steps. A convergence request is limited to N ≤ 1,000 and total work of 5,000,000 payoffs.

**Scratch timings that set these limits** (early prototype, single runs). The engine is faster: the validation report has current figures for 500 steps and 100,000 paths.

| Calculation | Time |
|---|---|
| American tree, N = 500 / 1,000 / 5,000 | 3.0 / 7.1 / 75.8 ms |
| Monte Carlo, n = 1,000,000, plain / antithetic | 10.7 / 9.1 ms |
| American grid, 21 × 15 cells, N = 500 | 0.93 s |

The dashboard therefore recalculates on a button press, not on each keystroke.

**Stored and live results.** Convergence plots are computed live from a seed. **Run times are stored only**: they depend on the machine and its load, so the page shows the report's values with their environment.

## 6. Dashboard

One HTML page with five hash routes and native ES modules. It follows the volatility engine's design system so the two projects look related.

**Reused by copying, with licences:** colour, type and spacing tokens; Inter and IBM Plex Mono fonts; ECharts 6.1.0. Small generic helpers may be adapted, and the handoff will list them. The volatility engine repository is only read.

**Colours keep one meaning on every page:**

| Series | Colour | Line |
|---|---|---|
| BSM (benchmark) | `#DCE2EA` | solid |
| Binomial tree | `#2F86E0` | solid; odd N dashed |
| Monte Carlo, plain | `#E8742A` | solid |
| Monte Carlo, antithetic | `#3CC3A0` | solid |
| Profit / loss grid | diverging, neutral at zero | the value printed in every cell |

Line style, markers and labels back up colour, so no series relies on colour alone. The accent blue `#5B9BD5` is for controls and focus, never data.

**Behaviour.** Each value has its unit beside it. Changing an input marks results as out of date until recalculated. Loading, error and "not defined" states are explicit. Contract inputs persist across pages. The layout has two columns on desktop and one below about 900 px.

**No finance in JavaScript.** Scripts may round, format, sort and position. They may not contain exponentials, logarithms, normal distribution functions, discounting or Greek unit scaling. A test scans the scripts for such calls, and code review covers what a scan cannot catch. ECharts may use its own logarithmic axes.

## 7. Conventions carried over

From the volatility engine: `src/` layout, hatchling, 100-character lines, Ruff rules E, W, F, I, B, UP, SIM and RUF, warnings treated as errors in pytest, dependencies added only when first needed, offline assets with notices, one handoff per milestone, and an openly stated AI contribution.

**Deliberately not carried over:** configuration hashing, artifact manifests, snapshots and holdout governance. They protected a research result; this project has no research data to protect.
