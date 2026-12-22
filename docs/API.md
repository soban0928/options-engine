# API

A local calculation service for the dashboard. It also works on its own.

```bash
uv run optengine serve
```

It listens on `http://127.0.0.1:8000`, so only this computer can reach it. `--host` and `--port` change that; any other host prints a warning. There is no login, so do not put it on a public network.

## 1. Endpoints

| Endpoint | Request | Returns |
|---|---|---|
| `GET /` | | The dashboard |
| `GET /api/meta` | | Version, input limits, defaults, units, quote rules |
| `POST /api/price` | Contract, methods, steps, paths, seed | Prices, errors, intervals, bounds, parity gap, payoff curve |
| `POST /api/greeks` | Contract | Call and put Greeks in reporting and raw units |
| `POST /api/curve` | Contract, variable, range | Prices and Greeks against spot, volatility or expiry |
| `POST /api/convergence/tree` | Contract | Tree error against N, measured order |
| `POST /api/convergence/monte-carlo` | Contract, seed | Estimates and intervals against the number of paths |
| `POST /api/implied-volatility` | Contract, observed price | Volatility or a named status, with its uncertainty |
| `POST /api/scenarios` | Contract, quantity, shocks, grid | Full repricing, Greek attribution, residual, grid |
| `GET /api/smile/synthetic?instrument=SPX` | `SPX` or `SPY` | Smiles from invented quotes |
| `GET /api/smile/synthetic.csv?instrument=SPX` | `SPX` or `SPY` | The same invented quotes as a file, to try the upload |
| `POST /api/smile/csv` | CSV text, spot, time, rate | Smiles from quotes the user supplies |
| `GET /api/validation` | | The stored validation report |

There is no endpoint for live market data.

## 2. Contract fields

| Field | Unit | Range |
|---|---|---|
| `kind` | `call` or `put` | |
| `style` | `european` (default) or `american` | Only `/api/price` and `/api/scenarios` |
| `spot`, `strike` | currency | 0.01 to 1,000,000 |
| `expiry_days` | calendar days; 365 is one year | 0 to 10,950 |
| `volatility_pct` | % per year | 0 to 500 |
| `rate_pct`, `dividend_yield_pct` | % per year, continuously compounded | −20 to 100 |

`/api/greeks` and `/api/curve` return both option types, so they take no `kind`.

```bash
curl -s http://127.0.0.1:8000/api/price -H 'Content-Type: application/json' -d '{"kind":"put","style":"american","spot":100,"strike":100,"expiry_days":365,"volatility_pct":20,"rate_pct":5,"dividend_yield_pct":0}'
```

The American put above costs 6.0888 on the default 500-step tree.

## 3. Rules

- **Units are in the names.** `_pct` is percent, `_points` is percentage points and `_days` is calendar days. Conversion happens in `schemas.py` and `results.py` only.
- **Unavailable is `null`, never 0.** A reason or warning says why. NaN and infinity never appear.
- **Warnings are the engine's own words**, unchanged.
- **American options use the tree only.** Asking for Black–Scholes or Monte Carlo is refused with 422.
- **One failing method does not hide the others.** In `/api/price`, a tree with an invalid probability returns `null` and a reason beside the other prices.
- **Nothing is stored.** An uploaded chain stays in memory for one calculation. The browser sends its text, not its name or location.

## 4. Errors

Every error has the same shape:

```json
{"error": {"code": "invalid_input", "field": "spot", "message": "Input should be greater than or equal to 0.01"}}
```

| Status | When |
|---|---|
| 400 | The request used an unexpected host name |
| 404, 405 | No such address or method; or no validation report has been generated |
| 411, 413 | The request does not state its size, or is too large |
| 422 | A value is missing, not a finite number, out of range or not computable; or the CSV cannot be read |
| 500 | An unexpected fault. No internal details are returned |

An implied volatility that does not exist is a valid answer: status 200, a named status and `null`.

## 5. Limits

| Limit | Value |
|---|---|
| Tree steps | 5,000; 1,000 for convergence; 500 for scenario grids |
| Monte Carlo paths | 1,000,000, always even |
| Curve points | 201 |
| Scenario grid | 21 × 15 cells |
| CSV | 4,000,000 characters and 20,000 rows |
| Request size | 64 KB; 8 MB for CSV |

## 6. Browser protection

The page may load only its own files, because of its content security policy. Unknown host names are refused, which stops another website from reaching the service under its own name. FastAPI's documentation pages are off because they load scripts from the internet. The schema is at `/openapi.json`.
