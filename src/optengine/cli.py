"""Command line: ``optengine serve``, ``optengine smile`` and ``optengine validate``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from optengine import __version__, synthetic
from optengine.inputs import InvalidInputError
from optengine.market_data import CsvProvider, Instrument, MarketDataError, clean
from optengine.smile import SmileSet, build_smiles


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    try:
        return options.run(options)
    except (InvalidInputError, MarketDataError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="optengine", description=__doc__)
    parser.add_argument("--version", action="version", version=f"optengine {__version__}")
    commands = parser.add_subparsers(required=True)

    serve = commands.add_parser("serve", help="start the local dashboard and API")
    serve.add_argument("--host", default="127.0.0.1", help="default: this computer only")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(run=_serve)

    smile = commands.add_parser("smile", help="print implied volatility by strike and expiry")
    smile.add_argument("instrument", choices=[item.name for item in Instrument])
    smile.add_argument("--csv", help="local quotes file; without it, a synthetic chain is used")
    smile.add_argument("--spot", type=float, help="underlying price (with --csv)")
    smile.add_argument(
        "--as-of",
        type=datetime.fromisoformat,
        help="time the quotes apply to, with offset, e.g. 2027-01-04T15:00:00-05:00 (with --csv)",
    )
    smile.add_argument("--rate", type=float, help="continuous annual rate as a decimal")
    smile.add_argument("--dividend-yield", type=float, help="decimal; required for SPY only")
    smile.set_defaults(run=_smile)

    validate = commands.add_parser("validate", help="run every experiment and write the report")
    validate.add_argument("--output", type=Path, default=Path("docs/validation"))
    validate.set_defaults(run=_validate)
    return parser


def _serve(options: argparse.Namespace) -> int:
    import uvicorn

    from optengine.api.app import LOCAL_HOSTS, create_app

    local = options.host in LOCAL_HOSTS
    if not local:
        print("Warning: other computers may be able to reach this server.", file=sys.stderr)
    print(f"Dashboard: http://{options.host}:{options.port}")
    app = create_app() if local else create_app(("*",))
    uvicorn.run(app, host=options.host, port=options.port, log_level="warning")
    return 0


def _smile(options: argparse.Namespace) -> int:
    instrument = Instrument[options.instrument]
    rate, dividend_yield = options.rate, options.dividend_yield
    if options.csv:
        for name in ("spot", "as_of", "rate"):
            if getattr(options, name) is None:
                raise InvalidInputError(name, "is required with --csv")
        snapshot = CsvProvider(options.csv, instrument, options.spot, options.as_of).load_all()
    else:
        snapshot = synthetic.chain(instrument)
        rate = synthetic.RATE if rate is None else rate
        if instrument is Instrument.SPY and dividend_yield is None:
            dividend_yield = synthetic.DIVIDEND_YIELD
    _print(build_smiles(clean(snapshot), rate, dividend_yield))
    return 0


def _validate(options: argparse.Namespace) -> int:
    from optengine.validation import report

    sections = report.run()
    for section in sections:
        for check in section.checks:
            status = "pass" if check.passed else "FAIL"
            print(f"{status}  {section.title}: {check.name} = {check.measured:.4g} ({check.limit})")
    markdown, data = report.write(sections, options.output)
    print(f"Wrote {markdown} and {data}")
    return 0 if report.all_passed(sections) else 1


def _print(result: SmileSet) -> None:
    chain = result.chain
    snapshot = chain.snapshot
    print(f"{snapshot.instrument.name}: {snapshot.source}")
    print(f"Valued at {snapshot.as_of.isoformat()}, spot {snapshot.spot:g}")
    times = snapshot.quote_times
    print(
        f"Quote times: {times[0].isoformat()} to {times[1].isoformat()}"
        if times
        else "Quote times: not supplied by the source"
    )
    print(f"Usable quotes: {len(chain.quotes)}. Rejected: {chain.rejection_counts or 'none'}")
    for smile in result.smiles:
        print(
            f"\n{smile.root} {smile.expiry} ({smile.settlement.value.upper()}-settled), "
            f"T = {smile.years:.4f} years, forward {smile.forward:.2f}"
        )
        for warning in smile.warnings:
            print(f"  Warning: {warning}")
        columns = ["strike", "kind", "moneyness", "mid", "volatility", "status"]
        print(smile.points[columns].to_string(index=False, float_format="%.4f"))
    for failure in result.failures:
        print(f"\n{failure.root} {failure.expiry}: no smile. {failure.reason}")
