"""Turns engine results into JSON-ready dictionaries.

Every number comes from the engine. This module selects inputs, converts to the units named
in each key, and passes engine warnings on unchanged. A value that is undefined or not
finite becomes None, and a reason or warning beside it says why.
"""

from __future__ import annotations

import io
import json
import math
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from optengine import __version__, binomial, black_scholes, monte_carlo, synthetic
from optengine.api import schemas as S
from optengine.bounds import price_bounds
from optengine.implied_vol import MAX_VOLATILITY, MIN_VOLATILITY, SolverStatus, solve
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    NumericalLimitError,
)
from optengine.market_data import (
    CsvProvider,
    Instrument,
    MarketDataError,
    QuoteFilter,
    Settlement,
    clean,
)
from optengine.scenarios import Shock, evaluate
from optengine.smile import Smile, SmileSet, build_smiles
from optengine.validation.experiments import fitted_order

GREEK_UNITS = {
    "delta": "per 1.00 of spot",
    "gamma": "Delta per 1.00 of spot",
    "vega": "per volatility point",
    "theta": "per calendar day",
    "rho": "per rate point",
}
RAW_UNITS = {
    "delta": "per 1.00 of spot",
    "gamma": "Delta per 1.00 of spot",
    "vega": "per 1.00 of volatility",
    "theta": "per year",
    "rho": "per 1.00 of rate",
}
AMERICAN_NOTE = (
    "Black-Scholes and terminal Monte Carlo price European exercise only, so they are not "
    "used here. No exact benchmark exists for this price."
)
CURVE_STEPS = 500  # American value curves need one tree per point


def number(value: float | None) -> float | None:
    """A finite float, or None. JSON has no NaN or infinity."""
    # Adding 0.0 turns -0.0 into 0.0, which would otherwise be displayed with a sign.
    return None if value is None or not math.isfinite(value) else float(value) + 0.0


def numbers(values: Iterable[float | None]) -> list[float | None]:
    return [number(value) for value in values]


def pct(value: float | None) -> float | None:
    return None if value is None else number(100 * value)


def attempt(calculate: Callable[[], Any]) -> tuple[Any, str | None]:
    """The result and no reason, or None and the reason a method cannot be used."""
    try:
        return calculate(), None
    except (NumericalLimitError, black_scholes.UndefinedGreeksError) as error:
        return None, str(error)


# --------------------------------------------------------------------------- metadata


def meta() -> dict[str, Any]:
    limits = {
        name: {"min": field[0], "max": field[1], "unit": field[2]}
        for name, field in {
            "spot": (0.01, 1_000_000, "currency"),
            "strike": (0.01, 1_000_000, "currency"),
            "expiry_days": (0, S.MAX_EXPIRY_DAYS, "calendar days, 365 per year"),
            "volatility_pct": (0, 500, "% per year"),
            "rate_pct": (-20, 100, "% per year, continuous"),
            "dividend_yield_pct": (-20, 100, "% per year, continuous"),
            "steps": (1, S.MAX_STEPS, "tree steps"),
            "paths": (1_000, S.MAX_PATHS, "payoff evaluations, even"),
            "seed": (0, 2**53 - 1, "integer"),
            "quantity": (-1_000_000, 1_000_000, "options, not zero"),
        }.items()
    }
    return {
        "version": __version__,
        "limits": limits,
        "defaults": {
            "kind": "call",
            "style": "european",
            "spot": 100.0,
            "strike": 100.0,
            "expiry_days": 365.0,
            "rate_pct": 5.0,
            "dividend_yield_pct": 0.0,
            "volatility_pct": 20.0,
            "steps": binomial.DEFAULT_STEPS,
            "paths": monte_carlo.DEFAULT_PATHS,
            "seed": S.DEFAULT_SEED,
            "confidence_pct": 95,
        },
        "implied_volatility_search_pct": [100 * MIN_VOLATILITY, 100 * MAX_VOLATILITY],
        "csv_limits": {"characters": S.MAX_CSV_CHARACTERS, "rows": S.MAX_CSV_ROWS},
        "greek_units": GREEK_UNITS,
        "quote_filter": {
            "max_relative_spread_pct": 100 * QuoteFilter().max_relative_spread,
            "min_strike_pct_of_spot": 100 * QuoteFilter().min_strike_ratio,
            "max_strike_pct_of_spot": 100 * QuoteFilter().max_strike_ratio,
        },
        "synthetic_chain": {
            "as_of": synthetic.AS_OF.isoformat(),
            "rate_pct": 100 * synthetic.RATE,
            "dividend_yield_pct": 100 * synthetic.DIVIDEND_YIELD,
            "spot": {item.name: value for item, value in synthetic.SPOT.items()},
        },
        "live_data": (
            "None. An optional yfinance adapter exists in the Python package, is locked until "
            "the caller states that permission has been obtained, and has never been run "
            "against Yahoo. It is not available through this API."
        ),
    }


# ---------------------------------------------------------------------------- pricing


def price(request: S.PriceRequest) -> dict[str, Any]:
    contract, market = request.option(request.kind, request.style), request.market
    volatility, selected = request.volatility, request.selected
    european = contract.style is ExerciseStyle.EUROPEAN
    twin = replace(contract, style=ExerciseStyle.EUROPEAN)
    lower, upper = price_bounds(contract, market)
    exact, exact_reason = attempt(lambda: black_scholes.price(twin, market, volatility))
    # Only a European price may be compared with the formula.
    benchmark = exact if european else None

    result: dict[str, Any] = {
        "style": request.style,
        "kind": request.kind,
        "bounds": {"lower": number(lower), "upper": number(upper)},
        "benchmark": number(benchmark),
        "black_scholes": None,
        "binomial": None,
        "monte_carlo": None,
        "american": None,
        "parity_gap": None,
        "warnings": [],
    }
    if european:
        gap, _ = attempt(lambda: black_scholes.parity_gap(contract, market, volatility))
        result["parity_gap"] = number(gap)
    if "black_scholes" in selected:
        result["black_scholes"] = {"price": number(exact), "reason": exact_reason}
    if "binomial" in selected:
        result["binomial"] = _tree(contract, market, volatility, request.steps, benchmark)
        result["warnings"] += result["binomial"]["warnings"]
    if "monte_carlo" in selected:
        result["monte_carlo"] = _monte_carlo(contract, request, benchmark)
        for name in ("plain", "antithetic"):
            result["warnings"] += result["monte_carlo"][name]["warnings"]
    if not european:
        result["american"] = _american(result["binomial"], twin, request, exact)
    result["warnings"] = list(dict.fromkeys(result["warnings"]))
    result["profile"] = _profile(contract, request)
    return result


def _errors(value: float | None, benchmark: float | None) -> dict[str, float | None]:
    if value is None or benchmark is None:
        return {"error": None, "error_pct": None}
    error = value - benchmark
    return {"error": number(error), "error_pct": pct(error / benchmark) if benchmark else None}


def _tree(
    contract: Contract, market: Market, volatility: float, steps: int, benchmark: float | None
) -> dict[str, Any]:
    result, reason = attempt(
        lambda: binomial.price_with_warnings(contract, market, volatility, steps)
    )
    value = None if result is None else result.price
    return {
        "price": number(value),
        "steps": steps,
        "reason": reason,
        **_errors(value, benchmark),
        "warnings": [] if result is None else list(result.warnings),
    }


def _monte_carlo(
    contract: Contract, request: S.PriceRequest, benchmark: float | None
) -> dict[str, Any]:
    plain, antithetic = (
        _simulation(
            contract, request, benchmark, request.paths, antithetic, request.confidence_pct / 100
        )
        for antithetic in (False, True)
    )
    errors = plain["standard_error"], antithetic["standard_error"]
    ratio = (errors[0] / errors[1]) ** 2 if all(errors) else None
    return {
        "plain": plain,
        "antithetic": antithetic,
        "confidence_pct": request.confidence_pct,
        "seed": request.seed,
        "variance_ratio": number(ratio),
    }


def _simulation(
    contract: Contract,
    request: S.PriceRequest | S.MonteCarloConvergenceRequest,
    benchmark: float | None,
    paths: int,
    antithetic: bool,
    confidence: float = 0.95,
) -> dict[str, Any]:
    result, reason = attempt(
        lambda: monte_carlo.price(
            contract,
            request.market,
            request.volatility,
            seed=request.seed,
            paths=paths,
            antithetic=antithetic,
            confidence=confidence,
        )
    )
    if result is None:
        empty = dict.fromkeys(
            ("price", "standard_error", "ci_low", "ci_high", "error_in_standard_errors")
        )
        return {
            **empty,
            **_errors(None, None),
            "interval_contains_benchmark": None,
            "paths": paths,
            "positive_payoffs": None,
            "reason": reason,
            "warnings": [],
        }
    interval, scale = result.confidence_interval, result.standard_error
    low, high = interval or (None, None)
    errors = _errors(result.price, benchmark)
    return {
        "price": number(result.price),
        "standard_error": number(scale),
        "ci_low": number(low),
        "ci_high": number(high),
        **errors,
        "error_in_standard_errors": (
            number(errors["error"] / scale) if scale and errors["error"] is not None else None
        ),
        "interval_contains_benchmark": (
            None if interval is None or benchmark is None else low <= benchmark <= high
        ),
        "paths": result.paths,
        "positive_payoffs": result.positive_payoffs,
        "reason": None,
        "warnings": list(result.warnings),
    }


def _american(
    tree: dict[str, Any], twin: Contract, request: S.PriceRequest, european: float | None
) -> dict[str, Any]:
    """The same tree without early exercise, so tree error largely cancels in the premium."""
    same_tree, _ = attempt(
        lambda: binomial.price(twin, request.market, request.volatility, request.steps)
    )
    premium = None if same_tree is None or tree["price"] is None else tree["price"] - same_tree
    return {
        "note": AMERICAN_NOTE,
        "european_black_scholes": number(european),
        "european_same_tree": number(same_tree),
        "early_exercise_premium": number(premium),
    }


def _profile(contract: Contract, request: S.PriceRequest) -> dict[str, Any]:
    """Payoff at expiry and value today against spot."""
    american = contract.style is ExerciseStyle.AMERICAN
    low, high = 0.5 * min(request.spot, request.strike), 1.5 * max(request.spot, request.strike)
    spots = np.linspace(low, high, 61 if american else 121)
    expired = replace(contract, expiry=0.0)
    steps = min(request.steps, CURVE_STEPS)

    def value(spot: float) -> float | None:
        market = replace(request.market, spot=float(spot))
        if american:
            return attempt(lambda: binomial.price(contract, market, request.volatility, steps))[0]
        return attempt(lambda: black_scholes.price(contract, market, request.volatility))[0]

    return {
        "spot": numbers(spots),
        "payoff_at_expiry": [
            black_scholes.price(
                replace(expired, style=ExerciseStyle.EUROPEAN),
                replace(request.market, spot=float(spot)),
                request.volatility,
            )
            for spot in spots
        ],
        "value_today": numbers(value(spot) for spot in spots),
        "value_method": f"binomial tree, {steps} steps" if american else "Black-Scholes",
    }


# ----------------------------------------------------------------------------- Greeks


def _greek_values(
    contract: Contract, market: Market, volatility: float
) -> tuple[dict[str, float | None], dict[str, float | None], str | None]:
    """Reporting values, raw values and the reason if they are undefined."""
    greeks, reason = attempt(lambda: black_scholes.greeks(contract, market, volatility))
    if greeks is None:
        empty = dict.fromkeys(GREEK_UNITS)
        return empty, dict(empty), reason
    shown = greeks.to_reporting_units()
    reporting = {
        "delta": shown.delta,
        "gamma": shown.gamma,
        "vega": shown.vega_per_point,
        "theta": shown.theta_per_day,
        "rho": shown.rho_per_point,
    }
    return (
        {name: number(value) for name, value in reporting.items()},
        {name: number(getattr(greeks, name)) for name in GREEK_UNITS},
        None,
    )


def greeks(request: S.GreeksRequest) -> dict[str, Any]:
    sides = {}
    for kind in ("call", "put"):
        contract = request.option(kind)
        value, price_reason = attempt(
            lambda contract=contract: black_scholes.price(
                contract, request.market, request.volatility
            )
        )
        reporting, raw, reason = _greek_values(contract, request.market, request.volatility)
        sides[kind] = {
            "price": number(value),
            "greeks": reporting,
            "raw": raw,
            "reason": reason or price_reason,
        }
    return {"style": "european", "units": GREEK_UNITS, "raw_units": RAW_UNITS, **sides}


def curve(request: S.CurveRequest) -> dict[str, Any]:
    xs = np.linspace(*request.interval, request.points)
    series = {kind: {name: [] for name in ("price", *GREEK_UNITS)} for kind in ("call", "put")}
    reasons: list[str] = []
    for x in xs:
        # Limits were checked for the whole range, so the copy needs no second validation.
        point = request.model_copy(update={request.variable: float(x)})
        for kind, columns in series.items():
            contract = point.option(kind)
            value, reason = attempt(
                lambda c=contract, p=point: black_scholes.price(c, p.market, p.volatility)
            )
            reporting, _, greek_reason = _greek_values(contract, point.market, point.volatility)
            columns["price"].append(number(value))
            for name in GREEK_UNITS:
                columns[name].append(reporting[name])
            reasons += [text for text in (reason, greek_reason) if text]
    return {
        "style": "european",
        "variable": request.variable,
        "x": numbers(xs),
        "units": {"price": "currency", **GREEK_UNITS},
        **series,
        "unavailable": list(dict.fromkeys(reasons)),
    }


# ------------------------------------------------------------------------ convergence


def tree_convergence(request: S.TreeConvergenceRequest) -> dict[str, Any]:
    contract, market, volatility = request.option(request.kind), request.market, request.volatility
    benchmark = black_scholes.price(contract, market, volatility)
    even = sorted({2 * round(n / 2) for n in np.geomspace(10, request.max_steps - 1, 22)})
    points, reasons = [], []
    for steps in sorted(even + [n + 1 for n in even]):
        value, reason = attempt(lambda n=steps: binomial.price(contract, market, volatility, n))
        if reason:
            reasons.append(reason)
        points.append(
            {
                "steps": steps,
                "parity": "odd" if steps % 2 else "even",
                "price": number(value),
                **_errors(value, benchmark),
            }
        )
    orders = {}
    for parity in ("even", "odd"):
        usable = [p for p in points if p["parity"] == parity and p["error"]]
        orders[parity] = (
            fitted_order([p["steps"] for p in usable], [p["error"] for p in usable])
            if len(usable) >= 5
            else None
        )
    scale = max((p["steps"] * abs(p["error"]) for p in points if p["error"]), default=None)
    return {
        "benchmark": number(benchmark),
        "points": points,
        "measured_order": orders,
        "theoretical_order": -1.0,
        # A line with the theoretical slope, moved up to touch the largest measured N x error.
        "envelope": [None if scale is None else scale / p["steps"] for p in points],
        "unavailable": reasons[-1:],
    }


def monte_carlo_convergence(request: S.MonteCarloConvergenceRequest) -> dict[str, Any]:
    contract = request.option(request.kind)
    benchmark = black_scholes.price(contract, request.market, request.volatility)
    sizes = []
    paths = 1_000
    while paths <= request.max_paths:
        sizes.append(paths)
        paths *= 2
    series = {
        name: [_simulation(contract, request, benchmark, n, antithetic) for n in sizes]
        for name, antithetic in (("plain", False), ("antithetic", True))
    }
    return {
        "benchmark": number(benchmark),
        "paths": sizes,
        "seed": request.seed,
        "confidence_pct": 95,
        **series,
        "warnings": list(
            dict.fromkeys(
                text for points in series.values() for p in points for text in p["warnings"]
            )
        ),
        "unavailable": list(
            dict.fromkeys(p["reason"] for points in series.values() for p in points if p["reason"])
        ),
    }


# ----------------------------------------------------------------- implied volatility


def implied_volatility(request: S.ImpliedVolatilityRequest) -> dict[str, Any]:
    result = solve(
        request.option(request.kind),
        request.market,
        request.observed_price,
        request.price_uncertainty,
    )
    spread = result.volatility_uncertainty
    return {
        "style": "european",
        "status": result.status.value,
        "message": result.message,
        "lower_bound": number(result.lower_bound),
        "upper_bound": number(result.upper_bound),
        "volatility_pct": pct(result.volatility),
        "volatility_uncertainty_points": pct(spread),
        "uncertainty_reason": (
            "The higher price has no solution in the supported range, so the uncertainty has "
            "no finite limit."
            if spread is not None and not math.isfinite(spread)
            else None
        ),
        "vega_per_point": None if result.vega is None else number(result.vega / 100),
        "repricing_error": number(result.repricing_error),
        "search_range_pct": [100 * MIN_VOLATILITY, 100 * MAX_VOLATILITY],
        "warnings": list(result.warnings),
    }


# -------------------------------------------------------------------------- scenarios


def scenarios(request: S.ScenarioRequest) -> dict[str, Any]:
    contract, market = request.option(request.kind, request.style), request.market

    def run(shock: Shock) -> Any:
        return evaluate(
            contract, market, request.volatility, request.quantity, shock, request.steps
        )

    result = run(request.shock())
    parts = result.attribution
    warnings = list(result.warnings)

    grid: dict[str, list[list[float | None]]] = {
        "full_repricing": [],
        "greek_estimate": [],
        "residual": [],
    }
    unavailable: list[str] = []
    for points in request.grid_volatility_changes_points:
        rows: dict[str, list[float | None]] = {name: [] for name in grid}
        for spot in request.grid_spot_changes_pct:
            try:
                cell = run(request.shock(spot, points))
            except (InvalidInputError, NumericalLimitError) as error:
                unavailable.append(str(error))
                values: tuple[float | None, ...] = (None, None, None)
            else:
                warnings += cell.warnings
                explained = cell.attribution
                values = (
                    cell.profit_and_loss,
                    explained.estimate if explained else None,
                    explained.residual if explained else None,
                )
            for name, value in zip(rows, values, strict=True):
                rows[name].append(number(value))
        for name in grid:
            grid[name].append(rows[name])
    return {
        "style": request.style,
        "quantity": request.quantity,
        "valuation": "Black-Scholes"
        if contract.style is ExerciseStyle.EUROPEAN
        else f"binomial tree, {request.steps} steps",
        "base_value": number(result.base_value),
        "shocked_value": number(result.shocked_value),
        "profit_and_loss": number(result.profit_and_loss),
        "attribution": None
        if parts is None
        else {**{k: number(v) for k, v in asdict(parts).items()}, "estimate": parts.estimate},
        "grid": {
            "spot_changes_pct": request.grid_spot_changes_pct,
            "volatility_changes_points": request.grid_volatility_changes_points,
            **grid,
            "unavailable": list(dict.fromkeys(unavailable)),
        },
        "warnings": list(dict.fromkeys(warnings)),
    }


# ----------------------------------------------------------------------------- smiles


@lru_cache(maxsize=2)
def synthetic_smile(instrument: str) -> dict[str, Any]:
    chosen = Instrument[instrument]
    dividend_yield = synthetic.DIVIDEND_YIELD if chosen is Instrument.SPY else None
    chain = clean(synthetic.chain(chosen))
    return _smiles(build_smiles(chain, synthetic.RATE, dividend_yield), synthetic.RATE)


def synthetic_csv(instrument: str) -> str:
    """The invented chain as a CSV file, so the upload can be tried without real quotes."""
    return synthetic.chain(Instrument[instrument]).quotes.to_csv(index=False)


def csv_smile(request: S.CsvSmileRequest) -> dict[str, Any]:
    if request.csv_text.count("\n") > S.MAX_CSV_ROWS + 1:
        raise MarketDataError(f"The file has more than {S.MAX_CSV_ROWS:,} rows.")
    snapshot = CsvProvider(
        io.StringIO(request.csv_text), Instrument[request.instrument], request.spot, request.moment
    ).load_all()
    rate = request.rate_pct / 100
    dividend_yield = (
        None if request.dividend_yield_pct is None else request.dividend_yield_pct / 100
    )
    return _smiles(build_smiles(clean(snapshot), rate, dividend_yield), rate)


def _smiles(result: SmileSet, rate: float) -> dict[str, Any]:
    chain, snapshot = result.chain, result.chain.snapshot
    times = snapshot.quote_times
    return {
        "instrument": snapshot.instrument.name,
        "exercise_style": snapshot.instrument.style.value,
        "source": snapshot.source,
        "is_synthetic": snapshot.is_synthetic,
        "as_of": snapshot.as_of.isoformat(),
        "quote_times": None if times is None else [moment.isoformat() for moment in times],
        "spot": snapshot.spot,
        "rate_pct": pct(rate),
        "quotes_total": len(snapshot.quotes),
        "quotes_usable": len(chain.quotes),
        "rejection_counts": chain.rejection_counts,
        "smiles": [_smile(smile) for smile in result.smiles],
        "failures": [
            {"root": f.root, "expiry": f.expiry.isoformat(), "reason": f.reason}
            for f in result.failures
        ],
        "warnings": list(dict.fromkeys(text for s in result.smiles for text in s.warnings)),
    }


def _smile(smile: Smile) -> dict[str, Any]:
    estimate = smile.forward_estimate
    points = [
        {
            "strike": row.strike,
            "kind": row.kind,
            "moneyness": number(row.moneyness),
            "mid": number(row.mid),
            "half_spread": number(row.half_spread),
            "status": row.status,
            "volatility_pct": pct(row.volatility),
            "volatility_uncertainty_points": pct(row.volatility_uncertainty),
            "poorly_identified": row.poorly_identified,
            "early_exercise_premium": number(row.early_exercise_premium),
        }
        for row in smile.points.astype(object).itertuples()
    ]
    solved = [p for p in points if p["status"] == SolverStatus.CONVERGED.value]
    return {
        "root": smile.root,
        "settlement": smile.settlement.value,
        "settlement_label": "AM-settled" if smile.settlement is Settlement.AM else "PM-settled",
        "expiry": smile.expiry.isoformat(),
        "days_to_expiry": number(smile.years * S.DAYS_PER_YEAR),
        "forward": number(smile.forward),
        "forward_estimate": None
        if estimate is None
        else {
            "pairs": estimate.pairs,
            "consistent_pct": pct(estimate.consistent_share),
            "uncertainty": number(estimate.uncertainty),
            "parity_rate_pct": pct(estimate.parity_rate),
        },
        "points": points,
        "unsolved": len(points) - len(solved),
        "poorly_identified": sum(p["poorly_identified"] for p in solved),
        "warnings": list(smile.warnings),
    }


# --------------------------------------------------------------------- stored report

_PACKAGE = Path(__file__).parents[1]
# An installed wheel carries a copy; a source checkout reads the generated file.
REPORT_LOCATIONS = (
    _PACKAGE / "validation" / "report.json",
    _PACKAGE.parents[1] / "docs" / "validation" / "report.json",
)


def stored_report() -> dict[str, Any] | None:
    """The report written by ``optengine validate``, with each cell also formatted as text."""
    path = next((p for p in REPORT_LOCATIONS if p.is_file()), None)
    if path is None:
        return None
    report = json.loads(path.read_text(encoding="utf-8"))
    for section in report["sections"]:
        for table in section["tables"]:
            table["display"] = [
                [
                    "n/a" if value is None else format(value, spec)
                    for value, spec in zip(row, table["formats"], strict=True)
                ]
                for row in table["rows"]
            ]
            if table["title"] == "RMS error":
                # The theoretical slope of -1/2, drawn from the first measured plain error.
                first_paths, first_error = table["rows"][0][:2]
                table["guide"] = [
                    first_error * math.sqrt(first_paths / row[0]) for row in table["rows"]
                ]
    return report
