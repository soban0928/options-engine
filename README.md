# Options Pricing and Risk Analytics Engine

An educational Python engine that prices the same option three ways, by the Black–Scholes–Merton formula, a binomial tree and Monte Carlo simulation, and measures how accurate and how costly each method is.

> **Status: in development.** Black–Scholes–Merton prices and Greeks are implemented and tested. The rest of the list below is planned.

## Planned features

- European prices and analytical Greeks, with a continuous dividend yield
- European and American prices on a Cox–Ross–Rubinstein tree
- European Monte Carlo prices with standard errors, confidence intervals and antithetic variates
- Implied volatility with explicit failure conditions
- Optional SPY and SPX option chains through yfinance, with quote checks and volatility smiles by expiry
- Hypothetical risk scenarios, with full revaluation compared against the Greek approximation
- Convergence and cost comparisons against the closed formula
- A local five-page dashboard; every calculation runs in Python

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

This project is developed with substantial assistance from Anthropic's Claude, via Claude Code. So far Claude has drafted the specification, mathematical conventions, architecture and validation plan from the owner's brief, and run the scratch calculations behind the reference values. The owner set the scope and requirements, and reviews each milestone. This section will be updated to describe who did what as the project progresses.
