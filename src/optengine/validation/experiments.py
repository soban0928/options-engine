"""Numerical experiments. Each function returns one section of the validation report.

Seeds are fixed here and are not chosen by result. Checks hold for any correct engine;
run times are reported and never checked.
"""

from __future__ import annotations

import math
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd

from optengine import binomial, black_scholes, monte_carlo, synthetic
from optengine.implied_vol import SolverStatus, solve
from optengine.inputs import Contract, Market
from optengine.market_data import CleanChain, Instrument, clean
from optengine.scenarios import Shock, evaluate
from optengine.smile import ForwardEstimationError, Smile, build_smiles, estimate_forward
from optengine.validation.finite_difference import american_price
from optengine.validation.references import AMERICAN_CASES, BY_NAME, CALL, CASES, EUROPEAN, PUT

SEED = 20261222  # the project default, set in the specification before any run
RMSE_FIRST_SEED = 1000
KINDS = (CALL, PUT)
B1 = BY_NAME["B1"]


@dataclass(frozen=True)
class Settings:
    """Sample sizes. The defaults are the published ones; tests use smaller values."""

    rmse_seeds: int = 200
    coverage_runs: int = 2000
    timing_repeats: int = 25


@dataclass(frozen=True)
class Table:
    title: str
    columns: tuple[str, ...]
    formats: tuple[str, ...]  # one format specification per column
    rows: list[tuple[Any, ...]]


@dataclass(frozen=True)
class Check:
    name: str
    measured: float
    limit: str
    passed: bool


@dataclass
class Section:
    title: str
    method: str
    tables: list[Table] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    # Results that are poor, surprising or easy to misread.
    findings: list[str] = field(default_factory=list)

    def at_most(self, name: str, measured: float, limit: float) -> None:
        self.checks.append(Check(name, float(measured), f"<= {limit:g}", bool(measured <= limit)))

    def between(self, name: str, measured: float, low: float, high: float) -> None:
        passed = bool(low <= measured <= high)
        self.checks.append(Check(name, float(measured), f"{low:g} to {high:g}", passed))


def bsm_accuracy(_: Settings) -> Section:
    section = Section(
        "Black-Scholes reference accuracy",
        "Engine prices against stored prices from 50-digit arithmetic, which were confirmed by "
        "numerical integration of the payoff.",
    )
    rows = []
    for case in CASES:
        for kind in KINDS:
            value = black_scholes.price(case.contract(kind), case.market, case.volatility)
            rows.append((f"{case.name} {kind}", case.value(kind), value, value - case.value(kind)))
    section.tables.append(
        Table(
            "Prices",
            ("Contract", "Reference", "Engine", "Error"),
            ("", ".12f", ".12f", "+.1e"),
            rows,
        )
    )
    section.at_most("Largest absolute error", max(abs(row[3]) for row in rows), 1e-10)
    return section


def finite_difference_greeks(
    contract: Contract, market: Market, volatility: float
) -> dict[str, float]:
    """Central differences of the price, independent of the Greek formulas.

    Steps balance truncation error, about h^2, against rounding error, about eps/h for a
    first derivative and eps/h^2 for Gamma, which therefore needs a larger step.
    """
    s, r = market.spot, market.rate
    t = contract.expiry

    def value(
        spot: float = s, rate: float = r, expiry: float = t, vol: float = volatility
    ) -> float:
        return black_scholes.price(
            replace(contract, expiry=expiry), replace(market, spot=spot, rate=rate), vol
        )

    h, ds, dg = 1e-4, 1e-4 * s, 1e-3 * s
    return {
        "delta": (value(spot=s + ds) - value(spot=s - ds)) / (2 * ds),
        "gamma": (value(spot=s + dg) - 2 * value() + value(spot=s - dg)) / dg**2,
        "vega": (value(vol=volatility + h) - value(vol=volatility - h)) / (2 * h),
        "theta": -(value(expiry=t + h) - value(expiry=t - h)) / (2 * h),
        "rho": (value(rate=r + h) - value(rate=r - h)) / (2 * h),
    }


def greeks_accuracy(_: Settings) -> Section:
    section = Section(
        "Analytical Greeks",
        "Raw Greeks against central finite differences of the price, for six contracts, calls and "
        "puts. The pricing-equation residual is "
        "Theta + 0.5 sigma^2 S^2 Gamma + (r - q) S Delta - r V.",
    )
    names = ("delta", "gamma", "vega", "theta", "rho")
    worst = dict.fromkeys(names, 0.0)
    rows, residuals = [], []
    for case in CASES:
        for kind in KINDS:
            contract, market, vol = case.contract(kind), case.market, case.volatility
            greeks = black_scholes.greeks(contract, market, vol)
            for name, value in finite_difference_greeks(contract, market, vol).items():
                worst[name] = max(worst[name], abs(getattr(greeks, name) - value))
            rows.append((f"{case.name} {kind}", *(getattr(greeks, name) for name in names)))
            residuals.append(
                greeks.theta
                + 0.5 * vol**2 * market.spot**2 * greeks.gamma
                + (market.rate - market.dividend_yield) * market.spot * greeks.delta
                - market.rate * black_scholes.price(contract, market, vol)
            )
    columns = tuple(name.capitalize() for name in names)
    section.tables += [
        Table("Raw Greeks", ("Contract", *columns), ("", *[".6f"] * 5), rows),
        Table(
            "Largest difference from finite differences",
            columns,
            (".1e",) * 5,
            [tuple(worst.values())],
        ),
    ]
    section.at_most("Largest difference, any Greek", max(worst.values()), 1e-5)
    section.at_most("Largest pricing-equation residual", max(map(abs, residuals)), 1e-11)
    return section


def tree_error(case, kind, steps: int) -> float:
    contract = case.contract(kind)
    return binomial.price(contract, case.market, case.volatility, steps) - case.value(kind)


def fitted_order(sizes: Sequence[float], errors: Sequence[float]) -> float:
    """Slope of log|error| against log(size)."""
    return float(np.polyfit(np.log(sizes), np.log(np.abs(errors)), 1)[0])


def tree_convergence(_: Settings) -> Section:
    section = Section(
        "Binomial convergence",
        "European call error, tree minus Black-Scholes. Even and odd step counts are fitted "
        "separately because the error oscillates between them.",
    )
    steps = (50, 51, 100, 101, 200, 201, 500, 501, 1000, 1001, 2000, 2001)
    errors = {case.name: [tree_error(case, CALL, n) for n in steps] for case in CASES}
    section.tables.append(
        Table(
            "Signed error by step count",
            ("N", *errors),
            ("d", *["+.6f"] * len(errors)),
            [(n, *(errors[name][i] for name in errors)) for i, n in enumerate(steps)],
        )
    )
    rows = []
    for name, values in errors.items():
        scaled = [n * abs(e) for n, e in zip(steps, values, strict=True)]
        rows.append((name, max(scaled), steps[int(np.argmax(scaled))]))
    section.tables.append(
        Table("Largest N x absolute error", ("Contract", "Value", "At N"), ("", ".3f", "d"), rows)
    )
    section.at_most("Largest N x absolute error, any contract", max(row[1] for row in rows), 5)

    for parity, first in (("even", 0), ("odd", 1)):
        slope = fitted_order(steps[first::2], errors["B1"][first::2])
        section.between(f"B1 fitted order, {parity} N", slope, -1.05, -0.95)
    rising = sum(
        abs(values[i + 2]) > abs(values[i])
        for values in errors.values()
        for i in range(len(steps) - 2)
    )
    comparisons = len(errors) * (len(steps) - 2)
    section.findings.append(
        f"More steps do not always help: the error grew in {rising} of {comparisons} comparisons "
        "with the next larger N of the same parity. Only the 1/N envelope is reliable away from "
        "the money."
    )
    return section


def tree_500(_: Settings) -> Section:
    section = Section("Tree with 500 steps", "European contracts against the stored references.")
    rows = []
    for case in CASES:
        for kind in KINDS:
            error = tree_error(case, kind, 500)
            rows.append((f"{case.name} {kind}", case.value(kind), case.value(kind) + error, error))
    section.tables.append(
        Table(
            "N = 500",
            ("Contract", "Black-Scholes", "Tree", "Error"),
            ("", ".6f", ".6f", "+.6f"),
            rows,
        )
    )
    section.at_most("Largest absolute error", max(abs(row[3]) for row in rows), 0.01)
    return section


def simulate(case, kind, seed: int, paths: int, antithetic: bool, confidence: float = 0.95):
    return monte_carlo.price(
        case.contract(kind),
        case.market,
        case.volatility,
        seed=seed,
        paths=paths,
        antithetic=antithetic,
        confidence=confidence,
    )


def monte_carlo_convergence(settings: Settings) -> Section:
    section = Section(
        "Monte Carlo convergence",
        f"Root-mean-square error of the B1 call over {settings.rmse_seeds} independent seeds, "
        f"starting at {RMSE_FIRST_SEED}. Each figure carries a sampling error of about "
        f"{1 / math.sqrt(2 * settings.rmse_seeds):.0%}.",
    )
    sizes = (1_000, 4_000, 16_000, 64_000, 100_000, 256_000)
    rows = []
    for paths in sizes:
        errors = []
        for antithetic in (False, True):
            squared = [
                (simulate(B1, CALL, RMSE_FIRST_SEED + i, paths, antithetic).price - B1.call) ** 2
                for i in range(settings.rmse_seeds)
            ]
            errors.append(math.sqrt(statistics.fmean(squared)))
        rows.append((paths, *errors))
    section.tables.append(
        Table("RMS error", ("Paths", "Plain", "Antithetic"), (",d", ".4f", ".4f"), rows)
    )
    for column, name in ((1, "plain"), (2, "antithetic")):
        slope = fitted_order(sizes, [row[column] for row in rows])
        section.between(f"Fitted order, {name}", slope, -0.6, -0.4)
    return section


def monte_carlo_100k(_: Settings) -> Section:
    section = Section(
        "Monte Carlo with 100,000 paths",
        f"One run per contract with the project's default seed, {SEED}. z is the error divided by "
        "the reported standard error.",
    )
    rows = []
    for case in CASES:
        for kind in KINDS:
            for antithetic in (False, True):
                result = simulate(case, kind, SEED, 100_000, antithetic)
                low, high = result.confidence_interval
                rows.append(
                    (
                        f"{case.name} {kind}",
                        "antithetic" if antithetic else "plain",
                        case.value(kind),
                        result.price,
                        result.standard_error,
                        low,
                        high,
                        (result.price - case.value(kind)) / result.standard_error,
                        "warned" if result.warnings else "",
                    )
                )
    section.tables.append(
        Table(
            "Results",
            ("Contract", "Method", "Exact", "Estimate", "SE", "95% low", "95% high", "z", "Note"),
            ("", "", ".6f", ".6f", ".6f", ".4f", ".4f", "+.2f", ""),
            rows,
        )
    )
    scores = [row[7] for row in rows]
    section.at_most("Largest absolute z", max(map(abs, scores)), 4)
    missed = sum(not row[5] <= row[2] <= row[6] for row in rows)
    section.findings.append(
        f"The average absolute z is {statistics.fmean(map(abs, scores)):.2f}; about 0.80 is "
        "typical, and a larger value means an unlucky seed. Every contract reuses the same "
        "draws, so the errors move together "
        f"and are not {len(rows)} independent results. {missed} of {len(rows)} intervals miss the "
        "exact price. The seed was fixed before any run and has been kept."
    )
    return section


def coverage(settings: Settings) -> Section:
    runs = settings.coverage_runs
    section = Section(
        "Confidence interval coverage",
        f"Share of nominal intervals containing the exact price over seeds 0 to {runs - 1}, with "
        f"10,000 paths. At 95% the sampling error of the share is about "
        f"{math.sqrt(0.95 * 0.05 / runs):.1%}.",
    )

    def share(contract, market, vol, exact, antithetic, confidence):
        hits = warned = 0
        for seed in range(runs):
            result = monte_carlo.price(
                contract,
                market,
                vol,
                seed=seed,
                paths=10_000,
                antithetic=antithetic,
                confidence=confidence,
            )
            interval = result.confidence_interval
            hits += interval is not None and interval[0] <= exact <= interval[1]
            warned += bool(result.warnings)
        return hits / runs, warned / runs

    b5, tail = BY_NAME["B5"], Contract(CALL, 100, 1)
    flat = Market(100, 0.0)
    cases = (
        ("B1 call", B1.contract(CALL), B1.market, 0.20, B1.call, False, 0.95),
        ("B1 call", B1.contract(CALL), B1.market, 0.20, B1.call, True, 0.95),
        ("B1 call", B1.contract(CALL), B1.market, 0.20, B1.call, False, 0.99),
        ("B5 call, rare payoffs", b5.contract(CALL), b5.market, 0.15, b5.call, False, 0.95),
        ("Volatility 300%", tail, flat, 3.0, black_scholes.price(tail, flat, 3.0), False, 0.95),
    )
    rows = []
    for name, contract, market, vol, exact, antithetic, confidence in cases:
        found, warned = share(contract, market, vol, exact, antithetic, confidence)
        method = "antithetic" if antithetic else "plain"
        rows.append((name, method, confidence, found, warned))
    section.tables.append(
        Table(
            "Coverage",
            ("Contract", "Method", "Nominal", "Actual", "Runs with a warning"),
            ("", "", ".0%", ".2%", ".1%"),
            rows,
        )
    )
    for row in rows[:3]:
        margin = 4 * math.sqrt(row[2] * (1 - row[2]) / runs)
        section.between(
            f"{row[0]}, {row[1]}, {row[2]:.0%}", row[3], row[2] - margin, row[2] + margin
        )
    section.at_most("Unreliable cases without a warning", 1 - min(rows[3][4], rows[4][4]), 0)
    section.findings.append(
        f"Intervals are unreliable in two known situations: coverage is {rows[3][3]:.1%} when "
        f"payoffs are rare and {rows[4][3]:.1%} at 300% volatility, against a nominal 95%. "
        f"A warning accompanied {min(rows[3][4], rows[4][4]):.0%} of those runs."
    )
    return section


def antithetic_gain(settings: Settings) -> Section:
    section = Section(
        "Antithetic variance reduction",
        "Variance of the estimate, plain over antithetic, at 400,000 payoff evaluations each. "
        "The last column also divides by run time. S = 100, T = 1, r = 5%, q = 0, sigma = 20%.",
    )
    market = Market(100, 0.05)
    rows = []
    for strike in (60, 80, 100, 120, 150):
        contract = Contract(CALL, strike, 1)
        plain, paired = (
            monte_carlo.price(
                contract, market, 0.2, seed=seed, paths=400_000, antithetic=antithetic
            )
            for seed, antithetic in ((3, False), (4, True))
        )
        times = [
            median_time(
                lambda a=a, c=contract: monte_carlo.price(
                    c, market, 0.2, seed=3, paths=400_000, antithetic=a
                ),
                max(3, settings.timing_repeats // 5),
            )[0]
            for a in (False, True)
        ]
        ratio = (plain.standard_error / paired.standard_error) ** 2
        rows.append(
            (
                strike,
                plain.standard_error,
                paired.standard_error,
                ratio,
                ratio * times[0] / times[1],
            )
        )
    section.tables.append(
        Table(
            "By strike",
            (
                "Strike",
                "SE plain",
                "SE antithetic",
                "Ratio, equal evaluations",
                "Ratio, equal time",
            ),
            ("d", ".5f", ".5f", ".2f", ".2f"),
            rows,
        )
    )
    # A monotone payoff cannot do worse in theory; 0.9 allows for sampling error.
    section.between("Smallest ratio", min(row[3] for row in rows), 0.9, math.inf)
    section.between("Ratio at the money", rows[2][3], 1.8, 2.2)
    section.findings.append(
        f"The gain depends on moneyness: the ratio is {rows[0][3]:.1f} at strike 60 and "
        f"{rows[-1][3]:.2f} at strike 150, where 1 means no gain."
    )
    return section


def american_accuracy(_: Settings) -> Section:
    section = Section(
        "American prices against an independent method",
        "The tree against an implicit finite-difference solution of the pricing equation. The "
        "reference has its own grid error of up to about 0.2 cents.",
    )
    rows = []
    for name, contract, market, vol in AMERICAN_CASES:
        reference = american_price(contract, market, vol)
        european = black_scholes.price(replace(contract, style=EUROPEAN), market, vol)
        trees = [binomial.price(contract, market, vol, steps) for steps in (500, 2000)]
        rows.append((name, european, *trees, reference, *(tree - reference for tree in trees)))
    section.tables.append(
        Table(
            "Prices",
            (
                "Contract",
                "European",
                "N = 500",
                "N = 2,000",
                "Reference",
                "Diff. 500",
                "Diff. 2,000",
            ),
            ("", ".4f", ".4f", ".4f", ".4f", "+.4f", "+.4f"),
            rows,
        )
    )
    section.at_most("Largest difference, N = 500", max(abs(row[5]) for row in rows), 0.01)
    section.at_most("Largest difference, N = 2,000", max(abs(row[6]) for row in rows), 0.005)
    return section


def implied_volatility_recovery(_: Settings) -> Section:
    section = Section(
        "Implied volatility recovery",
        "Price with a known volatility, then solve for it, over a grid of moneyness, expiry, "
        "volatility, rate, yield and option type. Each price is solved exactly and again after "
        "rounding to a cent, which is what a real quote would allow. This tests the solver, not "
        "the model.",
    )
    groups = {name: [] for name in ("vega >= 1", "0.01 <= vega < 1", "vega < 0.01")}
    refused = silent = total = 0
    rounded_errors = {True: [], False: []}  # keyed by whether the solver warned
    for ratio in (0.5, 0.7, 0.9, 1.0, 1.1, 1.4):
        for expiry in (0.02, 0.1, 0.5, 1.0, 3.0):
            for vol in (0.02, 0.05, 0.2, 0.5, 1.5):
                for rate in (-0.02, 0.0, 0.05):
                    for dividend_yield in (-0.02, 0.0, 0.06):
                        for kind in KINDS:
                            total += 1
                            contract = Contract(kind, 100 * ratio, expiry)
                            market = Market(100, rate, dividend_yield)
                            value = black_scholes.price(contract, market, vol)
                            result = solve(contract, market, value)
                            if result.status is not SolverStatus.CONVERGED:
                                refused += 1
                                continue
                            error = abs(result.volatility - vol)
                            silent += error > 0.001 and not result.warnings
                            rounded = solve(contract, market, round(value, 2))
                            if rounded.status is SolverStatus.CONVERGED:
                                rounded_errors[bool(rounded.warnings)].append(
                                    abs(rounded.volatility - vol)
                                )
                            index = 0 if result.vega >= 1 else 1 if result.vega >= 0.01 else 2
                            list(groups.values())[index].append((error, bool(result.warnings)))
    rows = [
        (name, len(items), max(e for e, _ in items), sum(w for _, w in items) / len(items))
        for name, items in groups.items()
    ]
    section.tables.append(
        Table(
            f"{total:,} contracts",
            ("Group", "Solved", "Largest error", "Share warned"),
            ("", ",d", ".1e", ".0%"),
            rows,
        )
    )
    section.tables.append(
        Table(
            "After rounding prices to a cent, errors in volatility points",
            ("Solver warning", "Solved", "Median error", "Largest error"),
            ("", ",d", ".4f", ".2f"),
            [
                (label, len(items), 100 * statistics.median(items), 100 * max(items))
                for label, items in (
                    ("none", rounded_errors[False]),
                    ("poorly identified", rounded_errors[True]),
                )
            ],
        )
    )
    section.at_most("Largest error where vega >= 1", rows[0][2], 1e-8)
    # The solver must warn above one point, so any larger error here is a missed warning.
    section.at_most(
        "Largest rounded-price error without a warning, points",
        100 * max(rounded_errors[False]),
        1,
    )
    section.at_most("Errors above 0.1 points without a warning", silent, 0)
    section.findings.append(
        f"{refused:,} of {total:,} prices ({refused / total:.0%}) were refused because they "
        "contain no measurable time value. The grid deliberately includes many such contracts."
    )

    market = Market(100, 0.05)
    call = Contract(CALL, 100, 1)
    short = Contract(CALL, 100, 0.01)
    examples = (
        ("At the money, exact price", call, 10.450583572186, SolverStatus.CONVERGED),
        ("Below the lower bound", call, 4.0, SolverStatus.BELOW_LOWER_BOUND),
        (
            "Deep in the money, no time value",
            Contract(CALL, 50, 0.1),
            50.24937604036588,
            SolverStatus.AT_LOWER_BOUND,
        ),
        ("Price equal to spot", call, 100.0, SolverStatus.AT_OR_ABOVE_UPPER_BOUND),
        (
            "Needs 800% volatility",
            short,
            black_scholes.price(short, market, 8.0),
            SolverStatus.OUTSIDE_SEARCH_RANGE,
        ),
        ("Expired", Contract(CALL, 90, 0), 10.0, SolverStatus.EXPIRED),
    )
    rows = [
        (name, value, solve(contract, market, value).status.value, expected.value)
        for name, contract, value, expected in examples
    ]
    section.tables.append(
        Table("Failure cases", ("Case", "Price", "Status", "Expected"), ("", ".4f", "", ""), rows)
    )
    section.at_most("Unexpected statuses", sum(row[2] != row[3] for row in rows), 0)
    return section


def smile_errors(smile: Smile, instrument: Instrument) -> pd.Series:
    """Solved minus true volatility at each strike of a synthetic smile."""
    forward = synthetic.true_forward(instrument, smile.years)
    truth = [synthetic.true_volatility(k, forward, smile.years) for k in smile.points["strike"]]
    return smile.points["volatility"].astype(float) - np.array(truth)


def smile_recovery(_: Settings) -> Section:
    section = Section(
        "Synthetic smile recovery",
        "Bids and asks are created from a known smile, rounded to a price grid, then sent through "
        "the full pipeline: cleaning, forward, solver. Errors are in volatility points. SPX "
        "prices are European. SPY prices are American, and the European model is applied to them "
        "on purpose.",
    )
    rows = []
    for instrument, dividend_yield in (
        (Instrument.SPX, None),
        (Instrument.SPY, synthetic.DIVIDEND_YIELD),
    ):
        chain = clean(synthetic.chain(instrument))
        for smile in build_smiles(chain, synthetic.RATE, dividend_yield).smiles:
            errors = smile_errors(smile, instrument)
            rows.append(
                (
                    f"{smile.root} {smile.expiry} ({smile.settlement.value.upper()})",
                    len(errors),
                    smile.forward - synthetic.true_forward(instrument, smile.years),
                    100 * errors.mean(),
                    100 * errors.abs().max(),
                    float((errors.abs() / smile.points["volatility_uncertainty"]).max()),
                )
            )
    section.tables.append(
        Table(
            "Recovery",
            (
                "Series",
                "Strikes",
                "Forward error",
                "Mean error",
                "Largest error",
                "Largest error / half-spread effect",
            ),
            ("", "d", "+.4f", "+.3f", ".3f", ".2f"),
            rows,
        )
    )
    spx = [row for row in rows if row[0].startswith("SPX")]
    spy = [row for row in rows if row[0].startswith("SPY")]
    # Two midpoints, each within half a tick of 0.05, then compounded forward.
    section.at_most("SPX largest forward error", max(abs(row[2]) for row in spx), 0.055)
    section.at_most("SPX largest error / half-spread effect", max(row[5] for row in spx), 1)
    section.at_most("SPX largest error in points", max(row[4] for row in spx), 0.2)
    section.findings.append(
        f"On SPY the European approximation is wrong by up to {max(r[4] for r in spy):.2f} points, "
        f"or {max(r[5] for r in spy):.1f} times the bid-ask effect. Ignoring early exercise "
        "overstates volatility."
    )
    section.between(
        "SPY smallest mean error in points (bias is upwards)", min(r[3] for r in spy), 0, 1
    )

    section.tables.append(_asynchronous_quotes())
    undetected = [row for row in section.tables[-1].rows if row[3] == "accepted"]
    section.findings.append(
        "Calls and puts quoted at different moments are often not detected. With the index "
        f"{undetected[-1][0]:.2%} higher when the puts were quoted, the forward was accepted and "
        f"volatilities were wrong by up to {undetected[-1][4]:.2f} points."
    )
    return section


def _asynchronous_quotes() -> Table:
    """Reprice only the puts after an index move, as if they were quoted later."""
    chain = clean(synthetic.chain(Instrument.SPX))
    quotes = chain.quotes
    series = quotes[(quotes["root"] == "SPX") & (quotes["expiry"] == "2027-03-19")]
    years = float(series["years"].iloc[0])
    spot = synthetic.SPOT[Instrument.SPX]
    forward = synthetic.true_forward(Instrument.SPX, years)
    rows = []
    for move in (0.0, 0.0002, 0.0005, 0.001, 0.002, 0.005):
        shifted = series.copy()
        for index in shifted.index[shifted["kind"] == "put"]:
            strike = float(shifted.at[index, "strike"])
            put, vol = (
                Contract(PUT, strike, years),
                synthetic.true_volatility(strike, forward, years),
            )
            before, after = (
                black_scholes.price(put, Market(s, synthetic.RATE, synthetic.DIVIDEND_YIELD), vol)
                for s in (spot, spot * (1 + move))
            )
            shifted.at[index, "mid"] += after - before
        try:
            estimate = estimate_forward(shifted, spot, synthetic.RATE, years)
        except ForwardEstimationError:
            rows.append((move, None, None, "refused", None))
            continue
        smiles = build_smiles(
            CleanChain(chain.snapshot, shifted, chain.rejected), synthetic.RATE
        ).smiles
        errors = smile_errors(smiles[0], Instrument.SPX)
        rows.append(
            (
                move,
                estimate.forward - forward,
                estimate.consistent_share,
                "accepted",
                100 * float(errors.abs().max()),
            )
        )
    return Table(
        "Puts quoted after the index has moved (SPX, March 2027)",
        ("Index move", "Forward error", "Consistent pairs", "Outcome", "Largest error, points"),
        (".2%", "+.2f", ".0%", "", ".2f"),
        rows,
    )


def quote_filtering(_: Settings) -> Section:
    section = Section(
        "Quote filtering and malformed data",
        "Known defects are inserted into the synthetic SPX chain. Each must be rejected for the "
        "right reason, and the remaining smiles must not change.",
    )
    original = synthetic.chain(Instrument.SPX)
    before = clean(original)
    good = {
        "contractSymbol": "SPXW270917C05000000",
        "strike": 5000.0,
        "bid": 100.0,
        "ask": 101.0,
        "contractSize": "REGULAR",
        "currency": "USD",
    }
    defects = {
        "malformed_symbol": {"contractSymbol": "???"},
        "wrong_root": {"contractSymbol": "SPY270917C05000000"},
        "non_standard": {"contractSize": "MINI"},
        "missing_quote": {"bid": "n/a"},
        "strike_mismatch": {"strike": 5001.0},
        "expired": {"contractSymbol": "SPXW261221C05000000"},
        "no_bid": {"contractSymbol": "SPXW270917C05010000", "strike": 5010.0, "bid": 0.0},
        "crossed": {"contractSymbol": "SPXW270917C05020000", "strike": 5020.0, "bid": 102.0},
        "wide_spread": {"contractSymbol": "SPXW270917C05030000", "strike": 5030.0, "bid": 10.0},
        "outside_strikes": {"contractSymbol": "SPXW270917C09000000", "strike": 9000.0},
    }
    bad = [good | change for change in defects.values()]
    copy = good | {"contractSymbol": "SPXW270917P05000000"}
    bad += [copy, copy | {"bid": 99.0}]
    dirty = replace(
        original, quotes=pd.concat([original.quotes, pd.DataFrame(bad)], ignore_index=True)
    )
    after = clean(dirty)
    expected = dict.fromkeys(defects, 1) | {"duplicate": 2}
    rows = [
        (
            reason,
            count,
            after.rejection_counts.get(reason, 0) - before.rejection_counts.get(reason, 0),
        )
        for reason, count in expected.items()
    ]
    section.tables.append(
        Table("Inserted defects", ("Reason", "Inserted", "Rejected"), ("", "d", "d"), rows)
    )
    section.at_most("Reasons with a wrong count", sum(row[1] != row[2] for row in rows), 0)
    lost = len(dirty.quotes) - len(after.quotes) - len(after.rejected)
    section.at_most("Rows not accounted for", abs(lost), 0)
    changes = [
        float((a.points["volatility"] - b.points["volatility"]).abs().max())
        for a, b in zip(
            build_smiles(before, synthetic.RATE).smiles,
            build_smiles(after, synthetic.RATE).smiles,
            strict=True,
        )
    ]
    section.at_most("Largest change in any recovered volatility", max(changes), 0)
    return section


def attribution_accuracy(_: Settings) -> Section:
    section = Section(
        "Risk scenario attribution",
        "Profit or loss on one long B1 call, S = K = 100, by full repricing and by the Greek "
        "estimate, with five days elapsed.",
    )
    contract, market = B1.contract(CALL), B1.market
    rows, gaps = [], []
    for spot, vol in (
        (0.01, 0.0),
        (-0.01, 0.01),
        (-0.05, 0.05),
        (-0.10, 0.10),
        (-0.20, 0.20),
        (0.20, -0.05),
    ):
        result = evaluate(contract, market, B1.volatility, 1, Shock(spot, vol, 0.0, 5 / 365))
        parts = result.attribution
        gaps.append(abs(parts.estimate + parts.residual - result.profit_and_loss))
        rows.append((spot, 100 * vol, result.profit_and_loss, parts.estimate, parts.residual))
    section.tables.append(
        Table(
            "Scenarios",
            ("Spot", "Volatility, points", "Full repricing", "Greek estimate", "Residual"),
            ("+.0%", "+.0f", "+.4f", "+.4f", "+.4f"),
            rows,
        )
    )
    section.at_most("Largest gap in estimate + residual = full", max(gaps), 1e-12)
    small, half = (
        evaluate(contract, market, B1.volatility, 1, Shock(x)).attribution.residual
        for x in (0.02, 0.01)
    )
    section.between(
        "Residual ratio when a spot shock is halved (theory: 8)", small / half, 7.6, 8.4
    )
    worst = max(rows, key=lambda row: abs(row[4] / row[2]))
    section.findings.append(
        f"The Greek estimate is least reliable for spot {worst[0]:+.0%} and volatility "
        f"{worst[1]:+.0f} points: it gives {worst[3]:+.2f} against {worst[2]:+.2f}, so the "
        f"residual is {abs(worst[4] / worst[2]):.0%} of the result."
    )
    return section


def median_time(
    action: Callable[[], Any], repeats: int, inner: int = 1
) -> tuple[float, float, float]:
    """Median, fastest and slowest time per call in milliseconds, after one warm-up call."""
    action()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        for _ in range(inner):
            action()
        samples.append(1000 * (time.perf_counter() - start) / inner)
    return statistics.median(samples), min(samples), max(samples)


def performance(settings: Settings) -> Section:
    repeats = settings.timing_repeats
    section = Section(
        "Run time and accuracy",
        f"Median of {repeats} repeats after a warm-up. Times depend on this machine and its load, "
        "and are not checked.",
    )
    contract, market, vol = B1.contract(CALL), B1.market, B1.volatility
    put = AMERICAN_CASES[0][1]
    timings = {
        "Black-Scholes price": (lambda: black_scholes.price(contract, market, vol), 200),
        "Five Greeks": (lambda: black_scholes.greeks(contract, market, vol), 200),
        "Implied volatility": (lambda: solve(contract, market, B1.call), 20),
        "Tree, 500 steps, European": (lambda: binomial.price(contract, market, vol, 500), 1),
        "Tree, 500 steps, American": (lambda: binomial.price(put, market, vol, 500), 1),
        "Monte Carlo, 100,000 paths": (lambda: simulate(B1, CALL, SEED, 100_000, False), 1),
        "Monte Carlo, 100,000 paths, antithetic": (
            lambda: simulate(B1, CALL, SEED, 100_000, True),
            1,
        ),
    }
    section.tables.append(
        Table(
            "Run times, ms",
            ("Calculation", "Median", "Fastest", "Slowest"),
            ("", ".4f", ".4f", ".4f"),
            [(name, *median_time(run, repeats, inner)) for name, (run, inner) in timings.items()],
        )
    )

    rows: list[tuple[Any, ...]] = [
        ("Black-Scholes", "", median_time(timings["Black-Scholes price"][0], repeats, 200)[0], 0.0)
    ]
    for steps in (50, 200, 500, 1000, 2000):
        elapsed = median_time(lambda n=steps: binomial.price(contract, market, vol, n), repeats)[0]
        rows.append(("Tree", f"{steps:,} steps", elapsed, abs(tree_error(B1, CALL, steps))))
    for antithetic, label in ((False, "Monte Carlo"), (True, "Antithetic")):
        for paths in (10_000, 100_000, 1_000_000):
            run = lambda n=paths, a=antithetic: simulate(B1, CALL, SEED, n, a)  # noqa: E731
            rows.append(
                (label, f"{paths:,} paths", median_time(run, repeats)[0], run().standard_error)
            )
    section.tables.append(
        Table(
            "Cost and accuracy, B1 call",
            ("Method", "Size", "Median ms", "Error (Monte Carlo: SE)"),
            ("", "", ".4f", ".6f"),
            rows,
        )
    )
    section.findings.append(
        "For a European option the closed formula is both the fastest and the most accurate "
        "method. The tree is useful for American exercise, where no formula exists. "
        "Monte Carlo has no "
        "advantage on this one-dimensional problem."
    )
    return section


ALL = (
    bsm_accuracy,
    greeks_accuracy,
    tree_convergence,
    tree_500,
    monte_carlo_convergence,
    monte_carlo_100k,
    coverage,
    antithetic_gain,
    american_accuracy,
    implied_volatility_recovery,
    smile_recovery,
    quote_filtering,
    attribution_accuracy,
    performance,
)
