"""The local API and the dashboard's files. See docs/API.md.

Calculations are stateless POST requests. Nothing a user sends is stored.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from optengine import __version__
from optengine.api import results
from optengine.api import schemas as S
from optengine.inputs import InvalidInputError, NumericalLimitError
from optengine.market_data import MarketDataError

STATIC = Path(__file__).parent / "static"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "testserver")
MAX_BODY_BYTES = 64_000
# JSON escaping and multi-byte characters make the body longer than the CSV text.
MAX_CSV_BODY_BYTES = 2 * S.MAX_CSV_CHARACTERS
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


def create_app(allowed_hosts: tuple[str, ...] = LOCAL_HOSTS) -> FastAPI:
    # The built-in documentation pages load scripts from the internet, so they are off.
    app = FastAPI(title="optengine", version=__version__, docs_url=None, redoc_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=2_000)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    _add_guards(app)
    _add_error_handlers(app)
    _add_routes(app)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def error_response(status: int, code: str, message: str, field: str | None = None) -> Response:
    return JSONResponse({"error": {"code": code, "field": field, "message": message}}, status)


def _add_guards(app: FastAPI) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            limit = MAX_CSV_BODY_BYTES if request.url.path == "/api/smile/csv" else MAX_BODY_BYTES
            if not length.isdigit():
                return error_response(411, "length_required", "The request must state its size.")
            if int(length) > limit:
                return error_response(
                    413, "too_large", f"The request is larger than {limit:,} bytes."
                )
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-cache"
        return response


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> Response:
        # The offending value is not echoed: it may be NaN, or a whole file.
        first = error.errors()[0]
        location = [str(part) for part in first["loc"] if part != "body"]
        message = first["msg"].removeprefix("Value error, ")
        field = location[0] if location else None
        if field is None and ": " in message:  # rules that involve several fields
            field, message = message.split(": ", 1)
        return error_response(422, "invalid_input", message, field)

    @app.exception_handler(InvalidInputError)
    async def invalid_input(_: Request, error: InvalidInputError) -> Response:
        return error_response(
            422, "invalid_input", str(error).removeprefix(f"{error.field}: "), error.field
        )

    @app.exception_handler(NumericalLimitError)
    async def numerical_limit(_: Request, error: NumericalLimitError) -> Response:
        return error_response(422, "numerical_limit", str(error))

    @app.exception_handler(MarketDataError)
    async def market_data(_: Request, error: MarketDataError) -> Response:
        return error_response(422, "unreadable_chain", str(error), "csv_text")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> Response:
        return error_response(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception) -> Response:
        # Details go to the server log only; they could contain local paths.
        return error_response(500, "internal_error", "The calculation failed unexpectedly.")


def _add_routes(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        """Version, input limits, defaults and units."""
        return results.meta()

    @app.post("/api/price")
    def price(request: S.PriceRequest) -> dict[str, Any]:
        """Prices from each applicable method, with errors, bounds and warnings."""
        return results.price(request)

    @app.post("/api/greeks")
    def greeks(request: S.GreeksRequest) -> dict[str, Any]:
        """European call and put Greeks in reporting and raw units."""
        return results.greeks(request)

    @app.post("/api/curve")
    def curve(request: S.CurveRequest) -> dict[str, Any]:
        """European prices and Greeks against spot, volatility or expiry."""
        return results.curve(request)

    @app.post("/api/convergence/tree")
    def tree_convergence(request: S.TreeConvergenceRequest) -> dict[str, Any]:
        """Tree error against step count, for even and odd counts."""
        return results.tree_convergence(request)

    @app.post("/api/convergence/monte-carlo")
    def monte_carlo_convergence(request: S.MonteCarloConvergenceRequest) -> dict[str, Any]:
        """One seeded run per path count, plain and antithetic."""
        return results.monte_carlo_convergence(request)

    @app.post("/api/implied-volatility")
    def implied_volatility(request: S.ImpliedVolatilityRequest) -> dict[str, Any]:
        """A volatility with diagnostics, or a named failure status."""
        return results.implied_volatility(request)

    @app.post("/api/scenarios")
    def scenarios(request: S.ScenarioRequest) -> dict[str, Any]:
        """Full repricing, Greek attribution and a spot and volatility grid."""
        return results.scenarios(request)

    @app.get("/api/smile/synthetic")
    def synthetic_smile(instrument: Literal["SPX", "SPY"] = "SPX") -> dict[str, Any]:
        """Smiles from the built-in invented chain."""
        return results.synthetic_smile(instrument)

    @app.get("/api/smile/synthetic.csv")
    def synthetic_csv(instrument: Literal["SPX", "SPY"] = "SPX") -> Response:
        """The same invented quotes as a file, in the layout the upload expects."""
        name = f"synthetic_{instrument.lower()}_chain.csv"
        return Response(
            results.synthetic_csv(instrument),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @app.post("/api/smile/csv")
    def csv_smile(request: S.CsvSmileRequest) -> dict[str, Any]:
        """Smiles from quotes the user supplies. The text is not stored."""
        return results.csv_smile(request)

    @app.get("/api/validation", response_model=None)
    def validation() -> dict[str, Any] | Response:
        """The stored validation report."""
        report = results.stored_report()
        if report is None:
            return error_response(
                404, "no_report", "No stored report was found. Run: optengine validate"
            )
        return report
