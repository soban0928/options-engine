from datetime import UTC, date, datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from optengine import InvalidInputError, synthetic
from optengine.market_data import (
    ChainSnapshot,
    CsvProvider,
    Instrument,
    MarketDataError,
    PermissionNotConfirmedError,
    QuoteFilter,
    Settlement,
    YFinanceProvider,
    clean,
    years_to_expiry,
)

AS_OF = datetime(2027, 1, 4, 20, 0, tzinfo=UTC)
GOOD = {
    "contractSymbol": "SPXW270319C05000000",
    "strike": 5000.0,
    "bid": 100.0,
    "ask": 102.0,
    "contractSize": "REGULAR",
    "currency": "USD",
}


def snapshot(rows, instrument=Instrument.SPX, **changes):
    options = {"spot": 5000.0, "as_of": AS_OF, "source": "test"} | changes
    return ChainSnapshot(instrument=instrument, quotes=pd.DataFrame(rows), **options)


def test_a_good_quote_gets_a_midpoint_and_its_identity():
    chain = clean(snapshot([GOOD]))
    row = chain.quotes.iloc[0]
    assert (row["root"], row["kind"], row["settlement"]) == ("SPXW", "call", Settlement.PM)
    assert row["expiry"].date() == date(2027, 3, 19)
    assert row["mid"] == 101
    assert row["half_spread"] == 1
    assert chain.rejection_counts == {}


BAD_ROWS = [
    ("malformed_symbol", {"contractSymbol": "not a symbol"}),
    ("malformed_symbol", {"contractSymbol": None}),
    ("malformed_symbol", {"contractSymbol": "SPXW271350C05000000"}),  # month 13
    ("wrong_root", {"contractSymbol": "SPY270319C05000000"}),
    ("non_standard", {"contractSize": "MINI"}),
    ("non_standard", {"currency": "EUR"}),
    ("missing_quote", {"bid": np.nan}),
    ("missing_quote", {"ask": "n/a"}),
    ("missing_quote", {"ask": np.inf}),
    ("missing_quote", {"strike": None}),
    ("strike_mismatch", {"strike": 5005.0}),
    ("expired", {"contractSymbol": "SPXW261231C05000000"}),
    ("no_bid", {"bid": 0.0}),
    ("no_bid", {"bid": -1.0}),
    ("crossed", {"bid": 103.0}),
    ("wide_spread", {"bid": 50.0}),
    ("outside_strikes", {"contractSymbol": "SPXW270319C07000000", "strike": 7000.0}),
]


@pytest.mark.parametrize(("reason", "change"), BAD_ROWS)
def test_each_problem_is_rejected_with_its_reason(reason, change):
    chain = clean(snapshot([GOOD, GOOD | {"contractSymbol": "SPXW270319P05000000"} | change]))
    assert chain.rejection_counts == {reason: 1}
    assert len(chain.quotes) == 1


def test_all_copies_of_a_duplicate_are_rejected():
    chain = clean(snapshot([GOOD, GOOD | {"bid": 90.0, "ask": 91.0}]))
    assert chain.rejection_counts == {"duplicate": 2}
    assert chain.quotes.empty


def test_no_row_is_lost():
    rows = [GOOD | change for _, change in BAD_ROWS]
    chain = clean(snapshot(rows))
    assert len(chain.quotes) + len(chain.rejected) == len(rows)
    assert sum(chain.rejection_counts.values()) == len(chain.rejected)


DERIVED = ["root", "expiry", "kind", "symbol_strike", "settlement", "years", "mid"]
DERIVED += ["half_spread", "reason"]


@pytest.mark.parametrize("name", [*DERIVED, "impliedVolatility", "an unknown column"])
@pytest.mark.parametrize("value", ["SPY", 1.0, None])
def test_extra_columns_are_ignored_even_if_they_share_an_internal_name(name, value):
    rows = [GOOD, GOOD | {"contractSymbol": "rubbish"}]
    expected = clean(snapshot(rows))
    chain = clean(snapshot([row | {name: value} for row in rows]))
    pd.testing.assert_frame_equal(chain.quotes, expected.quotes)
    pd.testing.assert_frame_equal(chain.rejected, expected.rejected)


def test_last_price_and_volume_never_affect_a_quote():
    odd = GOOD | {"lastPrice": 5.0, "volume": np.nan, "lastTradeDate": "2026-12-01T15:00:00Z"}
    chain = clean(snapshot([odd]))
    assert chain.quotes["mid"].tolist() == [101]
    assert pd.isna(chain.quotes["volume"].iloc[0])
    # A quote without a bid stays rejected even though a last price exists.
    assert clean(snapshot([odd | {"bid": 0.0}])).quotes.empty


def test_last_trade_time_is_never_reported_as_a_quote_time():
    traded = GOOD | {"lastTradeDate": "2026-12-01T15:00:00Z"}
    assert snapshot([traded]).quote_times is None
    quoted = snapshot([traded | {"quoteTime": "2027-01-04T19:59:00Z"}])
    assert quoted.quote_times[0] == datetime(2027, 1, 4, 19, 59, tzinfo=UTC)
    assert snapshot([traded | {"quoteTime": "unknown"}]).quote_times is None


def test_locked_quotes_and_adjustable_rules():
    assert len(clean(snapshot([GOOD | {"ask": 100.0}])).quotes) == 1
    strict = QuoteFilter(max_relative_spread=0.01)
    assert clean(snapshot([GOOD]), strict).rejection_counts == {"wide_spread": 1}


def test_settlement_times():
    """In winter New York is UTC-5, in summer UTC-4."""
    expiry = date(2027, 1, 15)
    am = years_to_expiry(expiry, Settlement.AM, datetime(2027, 1, 15, 13, 30, tzinfo=UTC))
    assert am == pytest.approx(1 / (24 * 365))
    pm = years_to_expiry(expiry, Settlement.PM, datetime(2027, 1, 15, 20, 0, tzinfo=UTC))
    assert pm == pytest.approx(1 / (24 * 365))
    summer = years_to_expiry(
        date(2027, 7, 16), Settlement.PM, datetime(2027, 7, 16, 19, 0, tzinfo=UTC)
    )
    assert summer == pytest.approx(1 / (24 * 365))


def test_spx_and_spxw_at_one_expiry_have_different_times():
    chain = clean(snapshot([GOOD, GOOD | {"contractSymbol": "SPX270319C05000000"}]))
    years = chain.quotes.set_index("root")["years"]
    assert (years["SPXW"] - years["SPX"]) * 365 * 24 == pytest.approx(6.5)


def test_snapshot_validation():
    with pytest.raises(InvalidInputError, match="as_of"):
        snapshot([GOOD], as_of=datetime(2027, 1, 4))
    with pytest.raises(InvalidInputError, match="spot"):
        snapshot([GOOD], spot=0)
    with pytest.raises(MarketDataError, match="bid"):
        snapshot([{k: v for k, v in GOOD.items() if k != "bid"}])
    with pytest.raises(MarketDataError, match="no contracts"):
        ChainSnapshot(Instrument.SPX, pd.DataFrame(columns=list(GOOD)), 5000, AS_OF, "test")


# --- CSV ---------------------------------------------------------------------------------


def test_csv_round_trip(tmp_path):
    original = synthetic.chain(Instrument.SPX)
    path = tmp_path / "chain.csv"
    original.quotes.to_csv(path, index=False)
    provider = CsvProvider(path, Instrument.SPX, original.spot, original.as_of)
    assert provider.expiries() == [date(2027, 1, 15), date(2027, 3, 19), date(2027, 9, 17)]

    everything = clean(provider.load_all())
    expected = clean(original)
    pd.testing.assert_frame_equal(
        everything.quotes[["root", "strike", "mid"]], expected.quotes[["root", "strike", "mid"]]
    )
    assert not everything.snapshot.is_synthetic
    assert everything.snapshot.source == "CSV file chain.csv"

    one = clean(provider.load(date(2027, 9, 17)))
    assert set(one.quotes["root"]) == {"SPX"}
    with pytest.raises(MarketDataError, match="No contracts expire"):
        provider.load(date(2027, 1, 16))


def test_unreadable_csv_files(tmp_path):
    def load(text):
        path = tmp_path / "bad.csv"
        path.write_text(text)
        return CsvProvider(path, Instrument.SPX, 5000, AS_OF)

    with pytest.raises(MarketDataError, match="Could not read"):
        CsvProvider(tmp_path / "missing.csv", Instrument.SPX, 5000, AS_OF)
    with pytest.raises(MarketDataError, match="Could not read"):
        load("")
    with pytest.raises(MarketDataError, match="contractSymbol"):
        load("strike,bid,ask\n1,2,3\n")
    with pytest.raises(MarketDataError, match="no contracts"):
        load("contractSymbol,strike,bid,ask\n")


def test_csv_with_malformed_rows_keeps_the_good_ones(tmp_path):
    path = tmp_path / "mixed.csv"
    path.write_text(
        "contractSymbol,strike,bid,ask\n"
        "SPXW270319C05000000,5000,100,102\n"
        "SPXW270319P05000000,5000,abc,102\n"
        "garbage,5000,100,102\n"
    )
    chain = clean(CsvProvider(path, Instrument.SPX, 5000, AS_OF).load_all())
    assert len(chain.quotes) == 1
    assert chain.rejection_counts == {"missing_quote": 1, "malformed_symbol": 1}


# --- yfinance adapter, always with a fake client --------------------------------------------


class FakeTicker:
    def __init__(self, symbol):
        self.symbol = symbol
        self.options = ("2027-03-19",)
        self.underlying = {
            "regularMarketPrice": 5000.0,
            "regularMarketTime": 1_799_092_800,
            "exchangeDataDelayedBy": 15,
        }

    def option_chain(self, expiry):
        calls = pd.DataFrame([GOOD])
        puts = pd.DataFrame([GOOD | {"contractSymbol": "SPXW270319P05000000"}])
        return SimpleNamespace(calls=calls, puts=puts, underlying=self.underlying)


def fake_provider(ticker_class=FakeTicker, instrument=Instrument.SPX):
    return YFinanceProvider(instrument, permission_confirmed=True, ticker_factory=ticker_class)


@pytest.mark.parametrize("value", [False, None, "yes", 1])
def test_permission_must_be_stated_explicitly(value):
    with pytest.raises(PermissionNotConfirmedError, match="without its permission"):
        YFinanceProvider(Instrument.SPX, permission_confirmed=value, ticker_factory=FakeTicker)
    with pytest.raises(PermissionNotConfirmedError):
        YFinanceProvider(Instrument.SPX)


def test_adapter_builds_a_labelled_snapshot():
    provider = fake_provider()
    loaded = provider.load(provider.expiries()[0])
    assert loaded.instrument is Instrument.SPX
    assert "unofficial" in loaded.source
    assert not loaded.is_synthetic
    assert loaded.delay_minutes == 15
    assert loaded.spot_time.tzinfo is not None
    assert loaded.quote_times is None
    assert set(clean(loaded).quotes["kind"]) == {"call", "put"}


def test_adapter_asks_for_the_requested_instrument_only():
    asked = []

    class Recorder(FakeTicker):
        def __init__(self, symbol):
            asked.append(symbol)
            super().__init__(symbol)

    fake_provider(Recorder, Instrument.SPY).expiries()
    fake_provider(Recorder, Instrument.SPX).expiries()
    assert asked == ["SPY", "^SPX"]


def test_adapter_failures_are_reported_and_never_replaced_by_synthetic_data():
    class NoExpiries(FakeTicker):
        def __init__(self, symbol):
            super().__init__(symbol)
            self.options = ()

    class NoSpot(FakeTicker):
        def __init__(self, symbol):
            super().__init__(symbol)
            self.underlying = {}

    class RateLimited(FakeTicker):
        def option_chain(self, expiry):
            raise RuntimeError("too many requests")

    with pytest.raises(MarketDataError, match="no option expiries"):
        fake_provider(NoExpiries).expiries()
    with pytest.raises(MarketDataError, match="no price for the underlying"):
        fake_provider(NoSpot).load(date(2027, 3, 19))
    with pytest.raises(MarketDataError, match="too many requests"):
        fake_provider(RateLimited).load(date(2027, 3, 19))
    with pytest.raises(MarketDataError, match="No contracts expire"):
        fake_provider().load(date(2027, 3, 20))


def test_missing_yfinance_is_explained(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "yfinance", None)
    provider = YFinanceProvider(Instrument.SPX, permission_confirmed=True)
    with pytest.raises(MarketDataError, match="'market' extra"):
        provider.expiries()
