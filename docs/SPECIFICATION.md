# Specification

**Status:** approved on 2026-12-22, including the market data additions made at approval, and implemented.

Related documents: [MATHEMATICS.md](MATHEMATICS.md) (formulas and conventions), [ARCHITECTURE.md](ARCHITECTURE.md) (modules and design), [API.md](API.md) (endpoints and limits), [VALIDATION.md](VALIDATION.md) (tests and tolerances), [MARKET_DATA.md](MARKET_DATA.md) (option chains and smiles). Decision numbers (D1, D2, …) are listed in section 8.

## 1. Purpose

An educational options pricing engine with a local dashboard. It prices the same contract by a closed formula, a binomial tree and Monte Carlo simulation, and measures how the numerical methods compare with the formula.

The question it answers: **how accurate is each method, at what computational cost, and when does each one stop being reliable?**

Contracts, prices and scenarios are hypothetical by default. Optional market quotes are labelled as such and kept apart from model output. Nothing is a forecast or trading advice.

## 2. Scope

| Capability | European | American |
|---|---|---|
| Black–Scholes–Merton (BSM) price, continuous dividend yield | Yes | No closed formula |
| Delta, Gamma, Vega, Theta, Rho | Yes, analytical | Out of scope (D5) |
| Cox–Ross–Rubinstein (CRR) tree price | Yes | Yes |
| Monte Carlo price, standard error, confidence interval, antithetic variates | Yes | Out of scope |
| Implied volatility | Yes | European approximation only, labelled (D6) |
| Scenario grid (full revaluation) | Yes, BSM | Yes, CRR |
| Greek-based profit-and-loss attribution | Yes | Out of scope |
| Convergence and timing experiments | Yes | Convergence in step count only |
| Option-chain ingestion and volatility smiles | SPX and SPXW | SPY, with stated limits |

**Mandatory configurations:** a 500-step tree and 100,000-path Monte Carlo are the defaults and have their own validation results.

**Out of scope:** exotic payoffs, stochastic or local volatility models, fitted volatility surfaces, discrete dividends, historical market data, streaming quotes, multi-leg portfolios, optimisation, trading, user accounts, databases and deployment.

## 3. Inputs and units

The engine uses decimals and years throughout. The dashboard shows percentages and days, and the API converts them; the engine never sees a percentage.

| Input | Symbol | Engine unit | Engine rule | API and dashboard range |
|---|---|---|---|---|
| Spot price | S | currency | finite, > 0 | 0.01 to 1,000,000 |
| Strike | K | currency | finite, > 0 | 0.01 to 1,000,000 |
| Time to expiry | T | years, 365 days per year | finite, ≥ 0 | 0 to 30 years |
| Volatility | σ | decimal per √year (0.20 = 20%) | finite, ≥ 0 | 0 to 5 |
| Risk-free rate | r | decimal, continuously compounded | finite, may be negative | −0.20 to 1 |
| Dividend yield | q | decimal, continuously compounded | finite, may be negative | −0.20 to 1 |
| Tree steps | N | integer | ≥ 1, plus section 6 of MATHEMATICS | 1 to 5,000, default 500 |
| Monte Carlo payoff evaluations | n | integer | ≥ 2; even and ≥ 4 if antithetic | 1,000 to 1,000,000, default 100,000 |
| Seed | | integer | ≥ 0, always explicit | default 20261222 |
| Confidence level | | decimal | strictly between 0 and 1 | 0.90, 0.95, 0.99 |
| Position quantity | | signed integer | non-zero | −1,000,000 to 1,000,000 |

A price is for one option on one unit of the underlying. Scenario results multiply by the quantity only; there is no hidden contract multiplier of 100.

**Invalid input** raises an error naming the field. Values are never clamped or silently corrected.

## 4. Functional requirements

- **F1. BSM.** Price European calls and puts, including the T = 0 and σ = 0 limits.
- **F2. Greeks.** Return all five as raw derivatives, and in the reporting units of MATHEMATICS section 4.
- **F3. Tree.** Price European and American options; refuse invalid probabilities and state the minimum valid step count.
- **F4. Monte Carlo.** Return the estimate, standard error, confidence interval, evaluation count, seed, method, count of positive payoffs and any reliability warning.
- **F5. Implied volatility.** Return a volatility with diagnostics, or a named failure status. Never return a number that the price does not identify without a warning.
- **F6. Scenarios.** Revalue a position in full under shocks to spot, volatility, rate and time. For European options, compare the result with the Greek approximation and show the unexplained residual.
- **F7. Experiments.** Measure tree error against N, Monte Carlo root-mean-square error against n, variance reduction, and run time against error.
- **F8. API and dashboard.** Expose F1 to F7 locally. JavaScript formats and draws; it calculates no financial quantity. F9 and F10 are also exposed.
- **F9. Market data.** Load an SPY or SPX chain from a local CSV file, or a synthetic chain by default; filter by expiry and strike, check quote quality, compute midpoints and implied volatilities, and draw smiles by expiry, under the rules of MARKET_DATA. An optional yfinance adapter exists but needs confirmed permission.
- **F10. Validation report.** One command regenerates the validation results shown in the documentation and on the methodology page.

## 5. Dashboard pages

| Page | Question it answers | Main content |
|---|---|---|
| 1. Pricing | What is this option worth, and do the methods agree? | Inputs; three method prices; difference from BSM; Monte Carlo interval; no-arbitrage bounds; parity check |
| 2. Greeks | How does the price respond to each input? | Five Greeks with units; a price or Greek curve against spot, volatility or time |
| 3. Convergence | How fast does each method approach the benchmark, and at what cost? | Tree error against N (odd and even); Monte Carlo error against n; plain and antithetic; error against run time |
| 4. Implied volatility and risk | What volatility do prices imply, and what could a position lose? | Solver result and status; smiles by expiry (synthetic by default, SPY or SPX from a CSV file) with quote-quality counts and timestamps; spot and volatility grid; attribution with residual |
| 5. Methodology | Why should I trust this? | Assumptions, equations, stored validation results, limitations, AI acknowledgement |

Every page carries the label **"Hypothetical contract. Model output, not market data."** The smile section replaces it with the source of the quotes, and shows the instrument and quote times beside the smile.

## 6. Quality requirements

- Python 3.11 and 3.12, with every test passing on both.
- Ruff lint and format clean; type hints on all public functions.
- No network access at run time; ECharts and fonts are bundled.
- Pricing calculator responses in under 200 ms at default settings on the owner's laptop. This is measured in M5, not a test assertion.
- Each algorithm readable in one sitting: one module per method, with equations referenced in docstrings.

## 7. Milestones and acceptance criteria

Each milestone ends with an updated `REVIEW_HANDOFF.md` and a stop for owner review.

| Milestone | Delivers | Accepted when |
|---|---|---|
| **M0** Specification | These documents | The owner approves or amends every decision in the handoff |
| **M1** BSM and Greeks | Package skeleton, inputs, bounds, BSM, Greeks | Validation groups A to D pass; invalid inputs are rejected by name |
| **M2** Tree and Monte Carlo | `binomial.py`, `monte_carlo.py` | Groups E and F pass; an invalid tree is refused with its minimum N; the antithetic standard error uses pair averages |
| **M3** Implied volatility, market data and risk | `implied_vol.py`, `market_data.py`, `smile.py`, `scenarios.py`, synthetic chain fixtures | Groups G, H and J pass; every solver status and quote-rejection reason has a test; the whole suite passes offline; SPY and SPX are never mixed; attribution terms and residual sum to the full revaluation |
| **M4** Validation experiments | `validation/` package, the `validate` command, results in `docs/validation/` | One command regenerates the report; observed convergence orders are reported with their fit range; timings name the machine and versions |
| **M5** API and dashboard | FastAPI app, five pages including volatility smiles | Group I passes; no pricing formula in JavaScript; pages usable at 1440, 1024 and 390 px; no console errors; works offline, with a clear message when market data is unavailable |
| **M6** Release preparation | Final documents, CI file, licence, notices | A clean checkout passes on both Python versions; every number in the README is reproducible; nothing published without separate approval |

## 8. Approved decisions

| # | Decision |
|---|---|
| D1 | Time is calendar days / 365 |
| D2 | Negative rates and dividend yields are allowed |
| D3 | Vega per volatility point, Theta per calendar day, Rho per percentage point; raw values also returned |
| D4 | Greeks are refused at T = 0 or σ = 0; the price is still returned |
| D5 | No Greeks for American options |
| D6 | No American implied volatility. SPY quotes use a labelled European approximation |
| D7 | An invalid tree probability is an error stating the minimum N |
| D8 | No contract multiplier; results are per unit of underlying, times quantity |
| D9 | QuantLib is not used; independent checks are built into the tests |
| D10 | Package `optengine`, MIT licence |
| D11 | Local Git repository, no remote until publication is approved |
| D12 | M1 and M2 are reviewed together, then M3 and M4 |
| D13 | Design tokens, fonts and ECharts are copied from the owner's volatility engine, with licences |
| D14 | Added at approval: SPY and SPX chain ingestion with pandas and yfinance-compatible columns, and smiles by expiry |
| D15 | Added before M3: CSV files are the main route for real quotes. The yfinance adapter requires a statement that permission has been obtained, and has not been run against Yahoo |
