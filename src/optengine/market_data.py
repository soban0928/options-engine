"""Option chains: instruments, providers and quote-quality checks.

Tables use yfinance column names, so a CSV file, a synthetic chain and the optional
yfinance adapter all pass through the same code. See docs/MARKET_DATA.md, in particular
section 2 on terms of use, before collecting any data.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, TextIO
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from optengine.inputs import ExerciseStyle, InvalidInputError, positive

NEW_YORK = ZoneInfo("America/New_York")
SECONDS_PER_YEAR = 365.0 * 86_400.0

REQUIRED_COLUMNS = ("contractSymbol", "strike", "bid", "ask")
OPTIONAL_COLUMNS = (
    "lastPrice",
    "lastTradeDate",
    "quoteTime",
    "volume",
    "openInterest",
    "contractSize",
    "currency",
)
# Root, expiry as YYMMDD, C or P, then the strike in thousandths of a dollar.
SYMBOL_PATTERN = r"^([A-Z]+[0-9]?)(\d{6})([CP])(\d{8})$"


class MarketDataError(Exception):
    """A chain could not be loaded or read. Synthetic data is never used instead."""


class PermissionNotConfirmedError(MarketDataError):
    """The caller has not stated that they may collect data from this provider."""


class Settlement(StrEnum):
    AM = "am"  # opening prices on the expiry date
    PM = "pm"  # closing prices on the expiry date


SETTLEMENT_TIME = {Settlement.AM: time(9, 30), Settlement.PM: time(16, 0)}


class Instrument(StrEnum):
    """The value is the Yahoo symbol of the underlying."""

    SPX = "^SPX"
    SPY = "SPY"

    @property
    def roots(self) -> dict[str, Settlement]:
        """Accepted option roots and how each one settles."""
        if self is Instrument.SPX:
            return {"SPX": Settlement.AM, "SPXW": Settlement.PM}
        return {"SPY": Settlement.PM}

    @property
    def style(self) -> ExerciseStyle:
        return ExerciseStyle.EUROPEAN if self is Instrument.SPX else ExerciseStyle.AMERICAN


@dataclass(frozen=True)
class ChainSnapshot:
    """Raw quotes for one instrument, valued at one moment."""

    instrument: Instrument
    quotes: pd.DataFrame
    spot: float
    as_of: datetime  # when the quotes are taken to apply; drives time to expiry
    source: str
    is_synthetic: bool = False
    spot_time: datetime | None = None
    delay_minutes: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "spot", positive("spot", self.spot))
        if self.as_of.tzinfo is None:
            raise InvalidInputError("as_of", "must include a time zone")
        missing = [name for name in REQUIRED_COLUMNS if name not in self.quotes.columns]
        if missing:
            raise MarketDataError(f"The chain has no column named {', '.join(missing)}.")
        if self.quotes.empty:
            raise MarketDataError("The chain contains no contracts.")

    @property
    def quote_times(self) -> tuple[datetime, datetime] | None:
        """Earliest and latest bid-ask timestamps, or None if the source gives none.

        A last-trade time is not a quote time and is never returned here.
        """
        if "quoteTime" not in self.quotes.columns:
            return None
        times = pd.to_datetime(self.quotes["quoteTime"], utc=True, errors="coerce").dropna()
        return None if times.empty else (times.min(), times.max())


@dataclass(frozen=True)
class QuoteFilter:
    max_relative_spread: float = 0.25  # (ask - bid) / midpoint
    min_strike_ratio: float = 0.8  # strike / spot
    max_strike_ratio: float = 1.2


@dataclass(frozen=True)
class CleanChain:
    """Usable quotes with midpoints, and every rejected row with its first failure."""

    snapshot: ChainSnapshot
    quotes: pd.DataFrame
    rejected: pd.DataFrame

    @property
    def rejection_counts(self) -> dict[str, int]:
        return {str(k): int(v) for k, v in self.rejected["reason"].value_counts().items()}


def years_to_expiry(expiry: date, settlement: Settlement, as_of: datetime) -> float:
    """Time from ``as_of`` to settlement in years of 365 days. Negative if in the past."""
    settles_at = datetime.combine(expiry, SETTLEMENT_TIME[settlement], tzinfo=NEW_YORK)
    return (settles_at.astimezone(UTC) - as_of.astimezone(UTC)).total_seconds() / SECONDS_PER_YEAR


def parse_symbols(symbols: pd.Series) -> pd.DataFrame:
    """Split contract symbols into root, expiry, kind and strike. Bad symbols give NaN."""
    text = symbols.astype("string").str.replace(" ", "", regex=False)
    parts = text.str.extract(SYMBOL_PATTERN)
    return pd.DataFrame(
        {
            "root": parts[0],
            "expiry": pd.to_datetime(parts[1], format="%y%m%d", errors="coerce"),
            "kind": parts[2].map({"C": "call", "P": "put"}),
            "symbol_strike": pd.to_numeric(parts[3], errors="coerce").astype("float64") / 1000.0,
        }
    )


def clean(snapshot: ChainSnapshot, rules: QuoteFilter | None = None) -> CleanChain:
    """Add midpoints and split the chain into usable and rejected quotes."""
    rules = rules or QuoteFilter()
    # Other columns are dropped. One named "root", say, would clash with the root read from
    # the contract symbol below.
    known = [n for n in REQUIRED_COLUMNS + OPTIONAL_COLUMNS if n in snapshot.quotes.columns]
    table = snapshot.quotes[known].reset_index(drop=True)
    for name in OPTIONAL_COLUMNS:
        if name not in table.columns:
            table[name] = pd.NA
    table = pd.concat([table, parse_symbols(table["contractSymbol"])], axis=1)
    for name in ("strike", "bid", "ask"):
        table[name] = pd.to_numeric(table[name], errors="coerce").astype("float64")
        table[name] = table[name].where(np.isfinite(table[name]))

    roots = snapshot.instrument.roots
    table["settlement"] = table["root"].map(roots)
    table["years"] = [
        years_to_expiry(expiry.date(), roots[root], snapshot.as_of)
        if root in roots and pd.notna(expiry)
        else np.nan
        for root, expiry in zip(table["root"], table["expiry"], strict=True)
    ]
    table["mid"] = (table["bid"] + table["ask"]) / 2.0
    table["half_spread"] = (table["ask"] - table["bid"]) / 2.0

    malformed = table[["root", "expiry", "kind", "symbol_strike"]].isna().any(axis=1)
    size, currency = table["contractSize"], table["currency"]
    ratio = table["strike"] / snapshot.spot
    # Ordered: each row keeps the first reason that applies.
    failures = (
        ("malformed_symbol", malformed),
        ("wrong_root", ~table["root"].isin(list(roots))),
        ("non_standard", _differs(size, "REGULAR") | _differs(currency, "USD")),
        ("missing_quote", table[["strike", "bid", "ask"]].isna().any(axis=1)),
        ("strike_mismatch", (table["strike"] - table["symbol_strike"]).abs() > 5e-4),
        # Every copy goes: there is no way to tell which one is right.
        ("duplicate", table.duplicated(["root", "expiry", "kind", "strike"], keep=False)),
        ("expired", ~(table["years"] > 0)),
        ("no_bid", ~(table["bid"] > 0)),
        ("crossed", table["ask"] < table["bid"]),
        ("wide_spread", 2 * table["half_spread"] > rules.max_relative_spread * table["mid"]),
        (
            "outside_strikes",
            (ratio < rules.min_strike_ratio) | (ratio > rules.max_strike_ratio),
        ),
    )
    reason = pd.Series(pd.NA, index=table.index, dtype="string")
    for name, failed in failures:
        reason = reason.mask(reason.isna() & failed.fillna(True).astype(bool), name)
    table["reason"] = reason

    usable = table[reason.isna()].drop(columns="reason")
    order = ["expiry", "root", "strike", "kind"]
    return CleanChain(
        snapshot=snapshot,
        quotes=usable.sort_values(order).reset_index(drop=True),
        rejected=table[reason.notna()].reset_index(drop=True),
    )


def _differs(column: pd.Series, expected: str) -> pd.Series:
    """True where a value is present and is not ``expected``."""
    return column.notna() & (column.astype("string") != expected).fillna(False)


class ChainProvider(Protocol):
    """Anything that can list expiries and load one of them."""

    def expiries(self) -> list[date]: ...

    def load(self, expiry: date) -> ChainSnapshot: ...


class CsvProvider:
    """Reads a local file, or open text, of quotes that the user is entitled to use.

    ``as_of`` is the time the quotes apply to. A file cannot supply it reliably, so the
    caller must state it.
    """

    def __init__(
        self,
        source: str | Path | TextIO,
        instrument: Instrument,
        spot: float,
        as_of: datetime,
        spot_time: datetime | None = None,
    ) -> None:
        # Only the file name is ever shown, never its folder.
        name = Path(source).name if isinstance(source, str | Path) else "supplied as text"
        try:
            table = pd.read_csv(source, dtype={"contractSymbol": "string"})
        except (OSError, ValueError) as error:  # pandas parsing errors are ValueErrors
            detail = error.strerror if isinstance(error, OSError) else str(error).strip()
            raise MarketDataError(f"Could not read CSV file {name}: {detail}") from error
        self._snapshot = ChainSnapshot(
            instrument=instrument,
            quotes=table,
            spot=spot,
            as_of=as_of,
            source=f"CSV file {name}",
            spot_time=spot_time,
        )
        self._expiry = parse_symbols(table["contractSymbol"])["expiry"]

    def expiries(self) -> list[date]:
        return sorted({value.date() for value in self._expiry.dropna()})

    def load(self, expiry: date) -> ChainSnapshot:
        _require_listed(expiry, self.expiries())
        return _with_quotes(self._snapshot, self._snapshot.quotes[self._expiry.dt.date == expiry])

    def load_all(self) -> ChainSnapshot:
        """Every row, including rows whose symbol cannot be read, so none go uncounted."""
        return self._snapshot


class YFinanceProvider:
    """Optional adapter for yfinance, an unofficial client for Yahoo Finance.

    Yahoo's terms prohibit automated collection without its permission and prohibit
    redistribution. Asking for data does not create that permission, so the caller must
    state that it has been obtained. This class makes no request until a method is called.
    """

    def __init__(
        self,
        instrument: Instrument,
        *,
        permission_confirmed: bool = False,
        ticker_factory: Callable[[str], Any] | None = None,
    ) -> None:
        if permission_confirmed is not True:
            raise PermissionNotConfirmedError(
                "Yahoo's terms prohibit automated data collection without its permission. "
                "Set permission_confirmed=True only if you have obtained that permission. "
                "Otherwise load a CSV file you are entitled to use."
            )
        self._instrument = instrument
        self._ticker_factory = ticker_factory or _yfinance_ticker
        self._ticker: Any = None

    def expiries(self) -> list[date]:
        listed = self._request(lambda ticker: ticker.options)
        if not listed:
            raise MarketDataError(f"Yahoo lists no option expiries for {self._instrument}.")
        return [date.fromisoformat(text) for text in listed]

    def load(self, expiry: date) -> ChainSnapshot:
        _require_listed(expiry, self.expiries())
        chain = self._request(lambda ticker: ticker.option_chain(expiry.isoformat()))
        underlying = chain.underlying or {}
        spot, spot_seconds = (
            underlying.get("regularMarketPrice"),
            underlying.get("regularMarketTime"),
        )
        if not spot:
            raise MarketDataError("Yahoo returned no price for the underlying.")
        return ChainSnapshot(
            instrument=self._instrument,
            quotes=pd.concat([chain.calls, chain.puts], ignore_index=True),
            spot=spot,
            as_of=datetime.now(UTC),
            source="Yahoo Finance via yfinance (unofficial)",
            spot_time=datetime.fromtimestamp(spot_seconds, UTC) if spot_seconds else None,
            delay_minutes=underlying.get("exchangeDataDelayedBy"),
        )

    def _request(self, action: Callable[[Any], Any]) -> Any:
        try:
            if self._ticker is None:
                self._ticker = self._ticker_factory(self._instrument.value)
            return action(self._ticker)
        except MarketDataError:
            raise
        except Exception as error:
            # An unofficial client can fail in any way: network, rate limit, new format.
            raise MarketDataError(
                f"Yahoo data is unavailable ({type(error).__name__}: {error})."
            ) from error


def _yfinance_ticker(symbol: str) -> Any:
    try:
        import yfinance
    except ImportError as error:
        raise MarketDataError(
            "yfinance is not installed. Install the optional 'market' extra."
        ) from error
    return yfinance.Ticker(symbol)


def _require_listed(expiry: date, listed: list[date]) -> None:
    if expiry not in listed:
        raise MarketDataError(f"No contracts expire on {expiry.isoformat()}.")


def _with_quotes(snapshot: ChainSnapshot, quotes: pd.DataFrame) -> ChainSnapshot:
    return replace(snapshot, quotes=quotes.reset_index(drop=True))
