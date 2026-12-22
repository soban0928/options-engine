"""Smoke tests of the dashboard in a real browser, against a local server.

They need Playwright (a development dependency) and Google Chrome or Chromium. They are
skipped when no browser is found, unless OPTENGINE_REQUIRE_BROWSER is set, as it is in CI.
"""

import os
import re
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import Error, expect, sync_playwright

from optengine.api.app import create_app

pytestmark = pytest.mark.browser

ROUTES = {
    "pricing": "Pricing calculator",
    "greeks": "Greeks and sensitivities",
    "convergence": "Model comparison and convergence",
    "volatility/implied": "Implied volatility and risk scenarios",
    "volatility/smile": "Implied volatility and risk scenarios",
    "volatility/scenarios": "Implied volatility and risk scenarios",
    "methodology": "Methodology and validation",
}


@pytest.fixture(scope="module")
def server():
    running = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=0, log_level="error")
    )
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not running.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{running.servers[0].sockets[0].getsockname()[1]}"
    running.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        for options in ({"channel": "chrome"}, {}):
            try:
                chrome = playwright.chromium.launch(**options)
            except Error:
                continue
            yield chrome
            chrome.close()
            return
        if os.environ.get("OPTENGINE_REQUIRE_BROWSER"):
            pytest.fail("no browser was found")
        pytest.skip("no Chrome or Chromium was found")


class Dashboard:
    def __init__(self, page, address):
        self.page, self.address = page, address
        self.problems, self.replies = [], {}
        page.on("console", self._console)
        page.on("pageerror", lambda error: self.problems.append(str(error)))
        page.on("request", self._request)
        page.on("requestfailed", self._failed)
        page.on("response", self._response)

    def _console(self, message):
        if message.type in {"error", "warning"}:
            self.problems.append(message.text)

    def _request(self, request):
        if not request.url.startswith((self.address, "data:", "blob:")):
            self.problems.append(f"outside address: {request.url}")

    def _failed(self, request):
        if not request.url.split("?")[0].endswith(".csv"):  # Chrome aborts a page load to download
            self.problems.append(f"failed: {request.url}")

    def _response(self, response):
        if "/api/" in response.url and response.ok and "csv" not in response.url:
            self.replies[response.url.split("/api/")[1].split("?")[0]] = response

    def open(self, route):
        self.page.goto(f"{self.address}/#/{route}")
        expect(self.page.locator("h1")).to_have_text(ROUTES[route])
        self.settle()

    def settle(self):
        self.page.locator(".slot > *").first.wait_for(state="attached")
        expect(self.page.locator("[aria-busy]")).to_have_count(0, timeout=20_000)

    def calculate(self):
        self.page.get_by_role("button", name="Calculate").click()
        self.settle()

    def fill(self, **values):
        for name, value in values.items():
            self.page.locator(f'input[name="{name}"]').fill(str(value))

    def click(self, name):
        self.page.get_by_role("button", name=name, exact=True).click()

    def row(self, name):
        return self.page.get_by_role("row", name=re.compile(rf"^\s*{name}"))


@pytest.fixture
def dashboard(server, browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    board = Dashboard(page, server)
    yield board
    page.close()
    assert board.problems == []


@pytest.mark.parametrize("width", [1440, 1024, 768, 390])
def test_every_page_loads_and_fits(dashboard, width):
    dashboard.page.set_viewport_size({"width": width, "height": 900})
    for route in ROUTES:
        dashboard.open(route)
        assert dashboard.page.locator(".message.error").count() == 0
        text = dashboard.page.locator("body").inner_text()
        assert not re.search(r"\b(null|NaN|Infinity|(?<!or )undefined)\b", text), route
        too_wide = "document.documentElement.scrollWidth > window.innerWidth"
        assert dashboard.page.evaluate(too_wide) is False, route
        # Nothing may be cut off, apart from tables that scroll in their own region.
        clipped = dashboard.page.evaluate(
            """() => [...document.querySelectorAll('h1,h2,label,button,dt,dd,p,.tag,.legend span')]
              .filter(e => e.offsetParent && !e.closest('.sidebar, .visually-hidden'))
              .filter(e => getComputedStyle(e).display !== 'inline')
              .filter(e => e.scrollWidth > e.clientWidth + 1)
              .map(e => e.textContent.slice(0, 40))"""
        )
        assert clipped == [], route
        blank = dashboard.page.evaluate(
            """() => [...document.querySelectorAll('[data-chart] canvas')].filter(c => {
              const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
              return !d.some(v => v); }).length"""
        )
        assert blank == 0, route


def test_displayed_prices_are_the_api_values(dashboard):
    dashboard.open("pricing")
    dashboard.click("Put")
    dashboard.fill(strike=110, volatility_pct=30, dividend_yield_pct=2)
    expect(dashboard.page.get_by_text("Results are out of date")).to_be_visible()
    dashboard.calculate()
    expect(dashboard.page.get_by_text("Results are out of date")).to_have_count(0)
    data = dashboard.replies["price"].json()
    assert data["kind"] == "put"
    expect(dashboard.row("Black–Scholes")).to_contain_text(f"{data['black_scholes']['price']:.6f}")
    expect(dashboard.row("Binomial tree")).to_contain_text(f"{data['binomial']['price']:.6f}")
    plain = data["monte_carlo"]["plain"]
    expect(dashboard.row("Monte Carlo, plain")).to_contain_text(f"{plain['standard_error']:.6f}")


def test_reference_lines_are_drawn_at_the_exact_value(dashboard):
    dashboard.open("pricing")
    dashboard.fill(strike=180)  # worth 0.0286, which must not be drawn at 0.03
    dashboard.calculate()
    exact = dashboard.replies["price"].json()["benchmark"]
    drawn = dashboard.page.evaluate(
        """() => {
          const chart = echarts.getInstanceByDom(document.querySelector('#estimates'));
          const lines = [];
          chart.getZr().storage.getDisplayList().forEach(s => {
            if (s.type === 'ec-line' || s.shape?.x1 !== undefined) {
              if (s.shape.x1 === s.shape.x2 && s.style.lineDash) lines.push(s.shape.x1);
            }
          });
          return lines.map(x => chart.convertFromPixel({xAxisIndex: 0}, x));
        }"""
    )
    # Grid lines are in the list too; none of them is this close to the price.
    assert min(abs(x - exact) for x in drawn) < 1e-5


def test_american_exercise_switches_off_the_european_methods(dashboard):
    dashboard.open("pricing")
    boxes = {
        n: dashboard.page.get_by_label(n, exact=True) for n in ("Black–Scholes", "Monte Carlo")
    }
    boxes["Monte Carlo"].uncheck()
    dashboard.click("American")
    for box in boxes.values():
        expect(box).to_be_disabled()
    expect(dashboard.page.get_by_text("only the tree applies")).to_be_visible()
    dashboard.calculate()
    expect(dashboard.row("Tree, American")).to_be_visible()
    expect(dashboard.row("Monte Carlo")).to_have_count(0)
    dashboard.click("European")
    expect(boxes["Black–Scholes"]).to_be_checked()
    expect(boxes["Monte Carlo"]).not_to_be_checked()


def test_numerical_warnings_are_shown_word_for_word(dashboard):
    dashboard.open("pricing")
    dashboard.fill(strike=250)
    dashboard.calculate()
    texts = dashboard.replies["price"].json()["warnings"]
    assert texts
    for text in texts:
        expect(dashboard.page.locator(".message.warning")).to_contain_text(text)


def test_invalid_input_is_marked_and_not_sent(dashboard):
    dashboard.open("pricing")
    before = dashboard.replies["price"]
    dashboard.fill(spot="", volatility_pct=900)
    dashboard.click("Calculate")
    expect(dashboard.page.get_by_text("Enter a number")).to_be_visible()
    expect(dashboard.page.get_by_text("Allowed: 0 to 500")).to_be_visible()
    assert dashboard.replies["price"] is before


def test_refused_tree_and_undefined_greeks_are_explained(dashboard):
    dashboard.open("pricing")
    dashboard.fill(volatility_pct=1, rate_pct=10, steps=50)
    dashboard.calculate()
    expect(dashboard.page.get_by_text("Not available.")).to_be_visible()
    expect(dashboard.row("Black–Scholes")).to_be_visible()
    dashboard.open("greeks")  # inputs carry over between pages
    assert dashboard.page.locator('input[name="rate_pct"]').input_value() == "10"
    dashboard.fill(expiry_days=0)
    dashboard.calculate()
    expect(dashboard.page.get_by_text("Greeks are not defined here.")).to_be_visible()
    expect(dashboard.row("Delta")).to_contain_text("–")


def test_greek_curves_follow_the_chosen_variable(dashboard):
    dashboard.open("greeks")
    for name, variable in (("Volatility", "volatility_pct"), ("Time to expiry", "expiry_days")):
        dashboard.click(name)
        dashboard.settle()
        assert dashboard.replies["curve"].json()["variable"] == variable
        expect(dashboard.page.locator("[data-chart]")).to_have_count(6)
    vega = dashboard.replies["greeks"].json()["call"]["greeks"]["vega"]
    expect(dashboard.row("Vega")).to_contain_text(f"{vega:.6f}")


def test_convergence_separates_live_and_stored_results(dashboard):
    dashboard.open("convergence")
    expect(dashboard.page.get_by_text("Calculated now")).to_be_visible()
    expect(dashboard.page.get_by_text(re.compile("Stored report, 20"))).to_be_visible()
    order = dashboard.replies["convergence/tree"].json()["measured_order"]["even"]
    shown = f"{order:.3f}".replace("-", "−")
    expect(dashboard.page.get_by_text(f"Measured order: even N {shown}")).to_be_visible()
    dashboard.click("Signed")
    expect(dashboard.page.locator("[data-chart]")).to_have_count(4)


def test_implied_volatility_solves_and_refuses(dashboard):
    dashboard.open("volatility/implied")
    result = dashboard.page.get_by_test_id("implied-volatility")
    expect(result).to_have_text("19.9984%")
    dashboard.fill(observed_price=2)
    dashboard.calculate()
    expect(result).to_have_text("Not available")
    expect(dashboard.page.get_by_text("Below the lower bound")).to_be_visible()


def test_scenario_views(dashboard):
    dashboard.open("volatility/scenarios")
    dashboard.fill(spot_change_pct=-20, volatility_change_points=20)
    dashboard.calculate()
    data = dashboard.replies["scenarios"].json()
    shown = f"{data['profit_and_loss']:.4f}".replace("-", "−")
    expect(dashboard.page.get_by_test_id("profit-and-loss")).to_have_text(shown)
    dashboard.click("Residual")
    corner = f"{data['grid']['residual'][-1][0]:.2f}".replace("-", "−")
    expect(dashboard.page.locator("table.heat tbody tr").last).to_contain_text(corner)
    dashboard.click("American")
    dashboard.calculate()
    expect(dashboard.page.get_by_text("No attribution.")).to_be_visible()


def test_smiles_label_synthetic_and_approximate_data(dashboard):
    dashboard.open("volatility/smile")
    strip = dashboard.page.locator(".provenance")
    expect(strip).to_contain_text("Synthetic data.")
    expect(dashboard.row("SPX 2027-01-15")).to_contain_text("AM-settled")
    expect(dashboard.row("SPXW 2027-01-15")).to_contain_text("PM-settled")
    dashboard.click("Synthetic SPY")
    dashboard.settle()
    expect(dashboard.page.get_by_text("European approximation of American SPY")).to_be_visible()
    dashboard.page.get_by_text("Show every quote used").click()
    expect(dashboard.page.get_by_text("Early-exercise premium")).to_be_visible()


def test_csv_upload_accepts_good_files_and_refuses_bad_ones(dashboard, tmp_path):
    page = dashboard.page
    dashboard.open("volatility/smile")
    dashboard.click("My CSV file")
    dashboard.click("Build smiles")
    expect(page.get_by_text("Choose a CSV file.").first).to_be_visible()
    with page.expect_download() as download:
        page.get_by_text("Download an example file").click()
    good = tmp_path / "good.csv"
    download.value.save_as(good)
    page.set_input_files("#csv-file", good)
    dashboard.click("fill in its settings")
    dashboard.click("Build smiles")
    expect(page.get_by_role("heading", name="Volatility smiles")).to_be_visible()
    expect(page.locator(".provenance")).to_contain_text("Quotes supplied by you")
    expect(page.locator(".provenance")).not_to_contain_text("Synthetic")

    bad = tmp_path / "bad.csv"
    bad.write_text("<img src=x onerror=alert(1)>,b\n1,2\n")
    page.set_input_files("#csv-file", bad)
    dashboard.click("Build smiles")
    expect(page.locator(".message.error")).to_be_visible()
    expect(page.locator(".content img")).to_have_count(0)
    # The browser itself logs the 422 reply; that is the expected refusal, not a fault.
    assert all("422" in problem for problem in dashboard.problems)
    dashboard.problems.clear()


def test_a_stopped_server_is_reported(dashboard):
    dashboard.open("pricing")
    dashboard.page.route("**/api/price", lambda route: route.abort())
    dashboard.calculate()
    expect(dashboard.page.locator(".message.error")).to_contain_text("not reachable")
    dashboard.problems.clear()


def test_validation_report_is_shown_in_full(dashboard):
    dashboard.open("methodology")
    report = dashboard.replies["validation"].json()
    checks = [c for s in report["sections"] for c in s["checks"]]
    expect(
        dashboard.page.get_by_text(f"{len(checks)} of {len(checks)} checks passed")
    ).to_be_visible()
    expect(dashboard.page.locator("details.check")).to_have_count(len(report["sections"]))


def test_keyboard_reaches_and_submits_the_form(dashboard):
    dashboard.open("pricing")
    dashboard.page.keyboard.press("Tab")
    expect(dashboard.page.get_by_text("Skip to content")).to_be_focused()
    first = dashboard.replies["price"]
    dashboard.page.locator('input[name="spot"]').fill("90")
    dashboard.page.keyboard.press("Enter")
    expect(dashboard.page.get_by_text("Results are out of date")).to_have_count(0)
    dashboard.settle()
    assert dashboard.replies["price"] is not first
