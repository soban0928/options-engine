"""The API must return exactly what the engine returns, in the units its field names state."""

import json
import math
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from optengine import binomial, black_scholes, cli, monte_carlo, synthetic
from optengine.api import schemas
from optengine.api.app import MAX_BODY_BYTES, MAX_CSV_BODY_BYTES, STATIC, create_app
from optengine.bounds import price_bounds
from optengine.implied_vol import solve
from optengine.inputs import Contract, ExerciseStyle, Market, OptionKind
from optengine.market_data import Instrument, QuoteFilter, clean
from optengine.scenarios import Shock, evaluate
from optengine.smile import build_smiles

INPUTS = {
    "kind": "call",
    "spot": 100,
    "strike": 105,
    "expiry_days": 146,
    "volatility_pct": 25,
    "rate_pct": 3,
    "dividend_yield_pct": 1,
}
MARKET_INPUTS = {k: v for k, v in INPUTS.items() if k != "kind"}  # both types at once
YEARS = 146 / 365
MARKET = Market(100, 0.03, 0.01)


def option(kind="call", style="european"):
    return Contract(OptionKind(kind), 105, YEARS, ExerciseStyle(style))


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def refused(response, status=422, field=None):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert set(error) == {"code", "field", "message"} and error["message"]
    if field:
        assert error["field"] == field
    return error["message"]


def close(value):
    return pytest.approx(value, rel=1e-12, abs=1e-14)


# ------------------------------------------------------------------ values match the engine


@pytest.mark.parametrize("kind", ["call", "put"])
def test_european_prices_are_the_engine_values(client, kind):
    data = ok(client.post("/api/price", json={**INPUTS, "kind": kind, "seed": 7}))
    exact = black_scholes.price(option(kind), MARKET, 0.25)
    assert data["black_scholes"]["price"] == data["benchmark"] == close(exact)
    tree = binomial.price(option(kind), MARKET, 0.25, 500)
    assert data["binomial"]["price"] == close(tree)
    assert data["binomial"]["error"] == close(tree - exact)
    assert data["binomial"]["error_pct"] == close(100 * (tree - exact) / exact)
    for name, antithetic in (("plain", False), ("antithetic", True)):
        direct = monte_carlo.price(
            option(kind), MARKET, 0.25, paths=100_000, seed=7, antithetic=antithetic
        )
        shown = data["monte_carlo"][name]
        assert shown["price"] == close(direct.price)
        assert shown["standard_error"] == close(direct.standard_error)
        assert [shown["ci_low"], shown["ci_high"]] == close(list(direct.confidence_interval))
        assert shown["paths"] == 100_000
    lower, upper = price_bounds(option(kind), MARKET)
    assert data["bounds"] == {"lower": close(lower), "upper": close(upper)}


def test_american_price_uses_only_the_tree(client):
    data = ok(client.post("/api/price", json={**INPUTS, "kind": "put", "style": "american"}))
    assert data["black_scholes"] is None and data["monte_carlo"] is None
    assert data["benchmark"] is None and data["binomial"]["error"] is None
    american = binomial.price(option("put", "american"), MARKET, 0.25, 500)
    european = binomial.price(option("put"), MARKET, 0.25, 500)
    assert data["binomial"]["price"] == close(american)
    assert data["american"]["early_exercise_premium"] == close(american - european)
    assert data["profile"]["value_method"] != "Black-Scholes"


@pytest.mark.parametrize("method", ["black_scholes", "monte_carlo"])
def test_european_methods_are_refused_for_american_options(client, method):
    body = {**INPUTS, "style": "american", "methods": [method]}
    refused(client.post("/api/price", json=body), field="methods")


def test_greeks_and_their_units(client):
    data = ok(client.post("/api/greeks", json=MARKET_INPUTS))
    for kind in ("call", "put"):
        direct = black_scholes.greeks(option(kind), MARKET, 0.25)
        shown, raw = data[kind]["greeks"], data[kind]["raw"]
        assert shown["delta"] == raw["delta"] == close(direct.delta)
        assert shown["gamma"] == raw["gamma"] == close(direct.gamma)
        assert (raw["vega"], shown["vega"]) == (close(direct.vega), close(direct.vega / 100))
        assert (raw["theta"], shown["theta"]) == (close(direct.theta), close(direct.theta / 365))
        assert (raw["rho"], shown["rho"]) == (close(direct.rho), close(direct.rho / 100))
    assert data["units"]["vega"] == "per volatility point"


@pytest.mark.parametrize("change", [{"expiry_days": 0}, {"volatility_pct": 0}])
def test_undefined_greeks_are_null_with_a_reason(client, change):
    data = ok(client.post("/api/greeks", json={**MARKET_INPUTS, **change}))
    assert data["call"]["price"] is not None
    assert set(data["call"]["greeks"].values()) == {None}
    assert data["call"]["reason"]


@pytest.mark.parametrize("variable", ["spot", "volatility_pct", "expiry_days"])
def test_curves_agree_with_single_calculations(client, variable):
    data = ok(client.post("/api/curve", json={**MARKET_INPUTS, "variable": variable, "points": 5}))
    middle = data["x"][2]
    single = ok(client.post("/api/greeks", json={**MARKET_INPUTS, variable: middle}))
    assert data["put"]["price"][2] == close(single["put"]["price"])
    assert data["put"]["theta"][2] == close(single["put"]["greeks"]["theta"])


def test_curve_has_gaps_where_greeks_are_undefined(client):
    body = {**MARKET_INPUTS, "variable": "volatility_pct", "low": 0, "high": 40, "points": 5}
    data = ok(client.post("/api/curve", json=body))
    assert data["call"]["delta"][0] is None and data["call"]["delta"][1] is not None
    assert data["call"]["price"][0] is not None and data["unavailable"]


def test_tree_convergence_is_first_order(client):
    data = ok(client.post("/api/convergence/tree", json=INPUTS))
    point = data["points"][-1]
    assert point["price"] == close(binomial.price(option(), MARKET, 0.25, point["steps"]))
    assert data["theoretical_order"] == -1
    # The guide has slope -1 and touches the errors from above.
    products = [p["steps"] * abs(p["error"]) for p in data["points"]]
    guide = [p["steps"] * e for p, e in zip(data["points"], data["envelope"], strict=True)]
    assert guide == close([max(products)] * len(guide))


def test_monte_carlo_convergence_reports_both_estimators(client):
    data = ok(client.post("/api/convergence/monte-carlo", json={**INPUTS, "max_paths": 8000}))
    direct = monte_carlo.price(option(), MARKET, 0.25, paths=data["paths"][-1], seed=data["seed"])
    assert data["plain"][-1]["price"] == close(direct.price)
    assert len(data["plain"]) == len(data["antithetic"]) == len(data["paths"])


def test_implied_volatility_is_in_percent(client):
    body = {k: v for k, v in INPUTS.items() if k != "volatility_pct"}
    price = black_scholes.price(option(), MARKET, 0.25)
    data = ok(client.post("/api/implied-volatility", json={**body, "observed_price": price}))
    direct = solve(option(), MARKET, price, 0.005)
    assert data["volatility_pct"] == close(100 * direct.volatility)
    assert data["volatility_pct"] == pytest.approx(25, abs=1e-6)
    assert data["vega_per_point"] == close(direct.vega / 100)


@pytest.mark.parametrize("price", [0.0, 100.0, 5000.0])
def test_failed_implied_volatility_is_null_not_zero(client, price):
    body = {k: v for k, v in INPUTS.items() if k != "volatility_pct"}
    data = ok(client.post("/api/implied-volatility", json={**body, "observed_price": price}))
    assert data["volatility_pct"] is None
    assert data["status"] != "converged" and data["message"]


@pytest.mark.parametrize("style", ["european", "american"])
def test_scenario_matches_the_engine(client, style):
    shocks = {"spot_change_pct": -10, "volatility_change_points": 10, "days_elapsed": 5}
    grid = {"grid_spot_changes_pct": [-10, 0], "grid_volatility_changes_points": [0, 10]}
    body = {**INPUTS, "style": style, "quantity": -3, **shocks, **grid}
    data = ok(client.post("/api/scenarios", json=body))
    shock = Shock(spot_change=-0.1, volatility_change=0.1, years_elapsed=5 / 365)
    direct = evaluate(option(style=style), MARKET, 0.25, -3, shock)
    assert data["profit_and_loss"] == close(direct.profit_and_loss)
    assert data["grid"]["full_repricing"][1][0] == close(direct.profit_and_loss)
    if style == "american":
        assert data["attribution"] is None
        assert data["grid"]["residual"] == [[None, None], [None, None]]
        return
    parts = data["attribution"]
    terms = [parts[k] for k in ("delta", "gamma", "vega", "theta", "rho", "residual")]
    assert math.fsum(terms) == close(data["profit_and_loss"])
    assert data["grid"]["residual"][1][0] == close(parts["residual"])


@pytest.mark.parametrize("instrument", ["SPX", "SPY"])
def test_synthetic_smiles_match_the_engine_and_are_labelled(client, instrument):
    data = ok(client.get("/api/smile/synthetic", params={"instrument": instrument}))
    chain = clean(synthetic.chain(Instrument[instrument]), QuoteFilter())
    dividend = synthetic.DIVIDEND_YIELD if instrument == "SPY" else None
    direct = build_smiles(chain, synthetic.RATE, dividend)
    assert data["is_synthetic"] is True
    assert data["rejection_counts"] == chain.rejection_counts
    assert data["quotes_total"] - data["quotes_usable"] == sum(data["rejection_counts"].values())
    assert [s["forward"] for s in data["smiles"]] == close([s.forward for s in direct.smiles])
    assert {s["settlement"] for s in data["smiles"]} == (
        {"am", "pm"} if instrument == "SPX" else {"pm"}
    )
    if instrument == "SPY":
        assert data["exercise_style"] == "american"
        assert any("European" in text for text in data["warnings"])


# ------------------------------------------------------------------ warnings are not altered


def test_engine_warnings_are_passed_on_word_for_word(client):
    rare = {**INPUTS, "strike": 250, "methods": ["monte_carlo"]}
    data = ok(client.post("/api/price", json=rare))
    contract = Contract(OptionKind.CALL, 250, YEARS)
    direct = monte_carlo.price(
        contract, MARKET, 0.25, paths=100_000, seed=data["monte_carlo"]["seed"]
    )
    assert direct.warnings
    assert data["monte_carlo"]["plain"]["warnings"] == list(direct.warnings)
    assert set(direct.warnings) <= set(data["warnings"])


def test_american_tree_below_its_bound_is_warned_about(client):
    body = {"kind": "put", "style": "american", "steps": 1, "spot": 101, "strike": 109}
    body |= {"expiry_days": 6497, "volatility_pct": 8.26, "rate_pct": 7.4}
    body |= {"dividend_yield_pct": 9.09}
    data = ok(client.post("/api/price", json=body))
    contract = Contract(OptionKind.PUT, 109, 6497 / 365, ExerciseStyle.AMERICAN)
    direct = binomial.price_with_warnings(contract, Market(101, 0.074, 0.0909), 0.0826, 1)
    assert "below the exact lower bound" in direct.warnings[0]
    assert data["binomial"]["warnings"] == data["warnings"] == list(direct.warnings)


def test_unlimited_uncertainty_is_null_with_a_reason(client):
    # The price is known to one unit only, and one unit more has no solution up to 500%.
    body = {"kind": "call", "spot": 100, "strike": 100, "expiry_days": 365, "rate_pct": 5}
    body |= {"dividend_yield_pct": 0, "observed_price": 98.61, "price_uncertainty": 1}
    data = ok(client.post("/api/implied-volatility", json=body))
    assert data["status"] == "converged" and data["warnings"]
    assert data["volatility_uncertainty_points"] is None and data["uncertainty_reason"]


def test_a_sample_without_information_has_no_interval(client):
    body = {**INPUTS, "strike": 10_000, "methods": ["monte_carlo"]}
    plain = ok(client.post("/api/price", json=body))["monte_carlo"]["plain"]
    assert plain["standard_error"] is None and plain["ci_low"] is None
    assert plain["warnings"]


def test_one_failing_method_does_not_hide_the_others(client):
    body = {**INPUTS, "volatility_pct": 1, "rate_pct": 10, "expiry_days": 365, "steps": 50}
    data = ok(client.post("/api/price", json=body))
    assert data["binomial"]["price"] is None
    assert "steps" in data["binomial"]["reason"]
    assert data["black_scholes"]["price"] is not None


def test_tree_that_would_overflow_is_null_with_a_reason(client):
    body = {**INPUTS, "volatility_pct": 500, "expiry_days": 10_950, "steps": 5000}
    data = ok(client.post("/api/price", json=body))
    assert data["binomial"]["price"] is None and data["binomial"]["reason"]
    assert data["black_scholes"]["price"] is not None


def test_impossible_grid_cells_are_null_and_explained(client):
    grid = {"grid_spot_changes_pct": [0], "grid_volatility_changes_points": [-30, 0]}
    data = ok(client.post("/api/scenarios", json={**INPUTS, **grid}))
    assert data["grid"]["full_repricing"][0] == [None]
    assert data["grid"]["full_repricing"][1] == [0.0]
    assert data["grid"]["unavailable"]
    shock = {"volatility_change_points": -30}
    refused(client.post("/api/scenarios", json={**INPUTS, **shock}))


# ------------------------------------------------------------------ refused requests


@pytest.mark.parametrize("path", ["price", "greeks", "curve", "scenarios"])
@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", '"100"', "null", "true", "1e999"])
def test_numbers_must_be_finite_and_numeric(client, path, bad):
    inputs = INPUTS if path in {"price", "scenarios"} else MARKET_INPUTS
    body = json.dumps(inputs).replace('"spot": 100', f'"spot": {bad}')
    headers = {"Content-Type": "application/json"}
    refused(client.post(f"/api/{path}", content=body, headers=headers), field="spot")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("spot", 0),
        ("strike", -1),
        ("expiry_days", -1),
        ("volatility_pct", 501),
        ("rate_pct", -21),
        ("dividend_yield_pct", 101),
        ("steps", 5001),
        ("steps", 2.5),
        ("paths", 1_000_002),
        ("paths", 10_001),
        ("seed", -1),
        ("confidence_pct", 80),
        ("kind", "straddle"),
        ("unknown_field", 1),
    ],
)
def test_values_outside_the_limits_are_refused(client, field, value):
    refused(client.post("/api/price", json={**INPUTS, field: value}), field=field)


def test_published_limits_are_the_enforced_limits(client):
    limits = ok(client.get("/api/meta"))["limits"]
    for name in ("spot", "strike", "volatility_pct", "rate_pct", "dividend_yield_pct"):
        for edge in ("min", "max"):
            assert client.post(
                "/api/greeks", json={**MARKET_INPUTS, name: limits[name][edge]}
            ).is_success
        above = {**MARKET_INPUTS, name: limits[name]["max"] * 1.001}
        assert client.post("/api/greeks", json=above).status_code == 422


def test_unreadable_and_oversized_requests(client):
    headers = {"Content-Type": "application/json"}
    refused(client.post("/api/price", content="{not json", headers=headers))
    refused(client.post("/api/price", content=b"x" * (MAX_BODY_BYTES + 1), headers=headers), 413)
    refused(client.post("/api/price", content=iter([b"{}"]), headers=headers), 411)
    refused(client.get("/api/price"), 405)
    refused(client.get("/api/nothing"), 404)


def test_other_host_names_are_refused(client):
    # Stops a web page on another site from reaching the server by rebinding its own name.
    assert client.get("/api/meta", headers={"Host": "example.com"}).status_code == 400


def test_unexpected_errors_reveal_nothing(client, monkeypatch):
    def fail(_):
        raise RuntimeError("secret /private/path")

    monkeypatch.setattr("optengine.api.results.greeks", fail)
    assert "secret" not in refused(client.post("/api/greeks", json=MARKET_INPUTS), 500)


@pytest.mark.parametrize("expiry_days", [5e-324, 1e-320, 1e-310, 1e-160])
@pytest.mark.parametrize("style", ["european", "american"])
def test_extremely_small_expiries_never_cause_a_server_error(client, expiry_days, style):
    body = MARKET_INPUTS | {"expiry_days": expiry_days, "kind": "put"}
    data = ok(client.post("/api/price", json=body | {"style": style, "paths": 1_000}))
    tree = data["binomial"]
    assert (tree["price"] is None) == bool(tree["reason"])
    if tree["price"] is not None:
        assert tree["price"] == pytest.approx(5.0, abs=1e-9)  # strike 105, spot 100
    if style == "european":  # the other methods are unaffected
        assert data["black_scholes"]["price"] == pytest.approx(5.0, abs=1e-9)
        ok(client.post("/api/convergence/tree", json=body))
    scenario = client.post("/api/scenarios", json=body | {"style": style})
    if scenario.status_code != 200:
        assert "too small for a binomial tree" in refused(scenario)


def test_an_expiry_too_small_for_the_tree_is_null_with_a_reason(client):
    data = ok(client.post("/api/price", json=INPUTS | {"expiry_days": 1e-320}))
    assert data["binomial"]["price"] is None and data["binomial"]["error"] is None
    assert "too small for a binomial tree" in data["binomial"]["reason"]


# ------------------------------------------------------------------ CSV


def csv_body(client, **changes):
    text = client.get("/api/smile/synthetic.csv", params={"instrument": "SPX"}).text
    body = {"instrument": "SPX", "csv_text": text, "spot": synthetic.SPOT[Instrument.SPX]}
    return body | {"as_of": synthetic.AS_OF.isoformat(), "rate_pct": 4} | changes


def test_csv_round_trip_gives_the_same_smiles_and_is_not_called_synthetic(client):
    data = ok(client.post("/api/smile/csv", json=csv_body(client)))
    built_in = ok(client.get("/api/smile/synthetic", params={"instrument": "SPX"}))
    assert data["is_synthetic"] is False
    assert data["rejection_counts"] == built_in["rejection_counts"]
    ours = [p["volatility_pct"] for s in data["smiles"] for p in s["points"]]
    theirs = [p["volatility_pct"] for s in built_in["smiles"] for p in s["points"]]
    assert ours == pytest.approx(theirs, abs=1e-9)


@pytest.mark.parametrize(
    "text",
    ["", "a,b\n1,2\n", '"unclosed\n', "\x00\x01", "contractSymbol,strike,bid,ask\n"],
)
def test_malformed_csv_is_refused_politely(client, text):
    response = client.post("/api/smile/csv", json=csv_body(client, csv_text=text))
    message = refused(response)
    assert "Traceback" not in message and "/" not in message.replace("bid/ask", "")


def test_bad_rows_are_counted_not_guessed(client):
    text = "contractSymbol,strike,bid,ask\nrubbish,5000,1,2\nSPXW270115C05000000,5000,,2\n"
    data = ok(client.post("/api/smile/csv", json=csv_body(client, csv_text=text)))
    assert data["quotes_usable"] == 0 and data["smiles"] == []
    assert data["rejection_counts"] == {"malformed_symbol": 1, "missing_quote": 1}


@pytest.mark.parametrize("header", ["root", "expiry", "kind", "symbol_strike", "mid", "reason"])
def test_csv_headers_that_match_internal_names_are_ignored(client, header):
    body = csv_body(client)
    first, *rows = body["csv_text"].splitlines()
    body["csv_text"] = "\n".join([f"{first},{header}", *(f"{row},SPY" for row in rows)])
    data = ok(client.post("/api/smile/csv", json=body))
    assert data == ok(client.post("/api/smile/csv", json=csv_body(client)))


def test_csv_with_every_reserved_header_at_once(client):
    names = "root,expiry,kind,symbol_strike,settlement,years,mid,half_spread,reason"
    text = f"contractSymbol,strike,bid,ask,{names}\nSPXW270115C05000000,5000,1,1.1{',x' * 9}\n"
    data = ok(client.post("/api/smile/csv", json=csv_body(client, csv_text=text)))
    assert data["quotes_usable"] == 1 and data["rejection_counts"] == {}


def test_csv_settings_are_checked(client):
    for change in ({"as_of": "2026-12-22T15:00:00"}, {"as_of": "yesterday"}):
        refused(client.post("/api/smile/csv", json=csv_body(client, **change)), field="as_of")
    rows = "contractSymbol,strike,bid,ask\n" + "x,1,1,1\n" * (schemas.MAX_CSV_ROWS + 1)
    refused(client.post("/api/smile/csv", json=csv_body(client, csv_text=rows)))
    headers = {"Content-Type": "application/json"}
    large = b"x" * (MAX_CSV_BODY_BYTES + 1)
    refused(client.post("/api/smile/csv", content=large, headers=headers), 413)


def test_uploads_are_not_written_to_disk(client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    ok(client.post("/api/smile/csv", json=csv_body(client)))
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------ report, files, structure


def test_stored_report_is_served_unchanged(client):
    data = ok(client.get("/api/validation"))
    assert data["sections"] and all(c["passed"] for s in data["sections"] for c in s["checks"])
    coverage = next(s for s in data["sections"] if s["title"] == "Confidence interval coverage")
    table = coverage["tables"][0]
    assert len(table["display"]) == len(table["rows"])


def test_missing_report_is_explained(client, monkeypatch):
    monkeypatch.setattr("optengine.api.results.stored_report", lambda: None)
    assert "optengine validate" in refused(client.get("/api/validation"), 404)


def test_live_data_is_not_reachable(client):
    paths = set(client.app.openapi()["paths"])
    assert not [p for p in paths if "yahoo" in p.lower() or "yfinance" in p.lower()]
    source = "".join(p.read_text() for p in (STATIC.parent).glob("*.py"))
    assert "YFinanceProvider" not in source
    params = {"instrument": "SPX", "source": "yfinance"}
    assert ok(client.get("/api/smile/synthetic", params=params))["is_synthetic"] is True


def test_page_assets_exist_and_headers_restrict_the_page(client):
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    for asset in re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text):
        assert client.get(asset).status_code == 200, asset
    for sheet in (STATIC / "css").glob("*.css"):
        for url in re.findall(r'url\("([^"]+)"\)', sheet.read_text()):
            assert (sheet.parent / url).resolve().is_file(), url


OWN_SCRIPTS = sorted((STATIC / "js").rglob("*.js"))


@pytest.mark.parametrize("path", OWN_SCRIPTS, ids=lambda p: p.name)
def test_scripts_contain_no_pricing_mathematics_and_no_outside_addresses(path):
    text = path.read_text()
    assert not re.search(r"Math\.(exp|expm1|log|log2|log10|log1p|sqrt|pow|random|erf)", text)
    assert not re.search(r"[\w)\]] ?\*\* ?[\w(]", text)
    assert not re.search(r"https?://|//cdn", text)
    assert not re.search(r"[*/] ?365", text)  # unit conversion belongs to the server


def test_the_engine_does_not_depend_on_the_api():
    code = "import sys, optengine, optengine.smile, optengine.scenarios; "
    code += "sys.exit(any(m == 'fastapi' or m.startswith('optengine.api') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


@pytest.mark.parametrize(("arguments", "warned"), [([], False), (["--host", "0.0.0.0"], True)])
def test_serve_listens_on_this_computer_unless_told_otherwise(
    monkeypatch, capsys, arguments, warned
):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append(options))
    cli.main(["serve", *arguments])
    assert calls[0]["host"] == (arguments[1] if arguments else "127.0.0.1")
    assert ("warning" in "".join(capsys.readouterr()).lower()) is warned
