from __future__ import annotations

import dataclasses
import json
import math
import pathlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Mapping
from urllib.parse import urlparse

from .indicators import generate_pseudo_indicators
from .meal import compare_with_history, generate_context_warnings
from .models import HistoricalPolicy, PolicyInput, SimulationConfig
from .simulate import run_monte_carlo


WEB_DIR = pathlib.Path(__file__).resolve().parent / "web"
STATIC_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
}

DEFAULT_SIMULATIONS = 2_000
MAX_SIMULATIONS = 100_000
MAX_BODY_BYTES = 64 * 1024
# Keeps every derived value finite, so responses stay valid JSON.
MAX_ABS_VALUE = 1e6
MAX_POLICY_CHANGE = 0.20
OUTCOME_METRICS = ("gdp_growth", "inflation", "poverty_rate")


def _object(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    if not -MAX_ABS_VALUE <= value <= MAX_ABS_VALUE or math.isnan(value):
        raise ValueError(
            f"{field} must be finite and within +/-{MAX_ABS_VALUE:g}"
        )
    return float(value)


def _integer(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    return value


def _string(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    return value


def _parse_policy(value: Any, field: str, default_name: str) -> PolicyInput:
    payload = _object(value, field)
    changes = {}
    for key in ("tax_change", "subsidy_change", "transfer_change"):
        amount = _number(payload.get(key, 0.0), f"{field}.{key}")
        if not -MAX_POLICY_CHANGE <= amount <= MAX_POLICY_CHANGE:
            raise ValueError(
                f"{field}.{key} must be between -{MAX_POLICY_CHANGE:g} and {MAX_POLICY_CHANGE:g}"
            )
        changes[key] = amount
    return PolicyInput(
        name=_string(payload.get("name", default_name), f"{field}.name"),
        metadata=_object(payload.get("metadata", {}), f"{field}.metadata"),
        **changes,
    )


def _parse_config(value: Any) -> SimulationConfig:
    payload = _object(value, "config")
    config = SimulationConfig(
        **{
            item.name: _number(payload[item.name], f"config.{item.name}")
            for item in dataclasses.fields(SimulationConfig)
            if item.name in payload
        }
    )
    if config.shock_std_gdp < 0 or config.shock_std_inflation < 0:
        raise ValueError("config shock standard deviations must not be negative")
    if not -1 <= config.shock_correlation <= 1:
        raise ValueError("config.shock_correlation must be between -1 and 1")
    if not 0.0 <= config.baseline_poverty_rate <= 1.0:
        raise ValueError("config.baseline_poverty_rate must be between 0 and 1")
    return config


def _parse_episode(value: Any, field: str) -> HistoricalPolicy:
    payload = _object(value, field)
    name = _string(payload.get("name", "Historical Policy"), f"{field}.name")
    outcomes = _object(payload.get("outcomes", {}), f"{field}.outcomes")
    unknown = sorted(set(outcomes) - set(OUTCOME_METRICS))
    if unknown:
        raise ValueError(
            f"{field}.outcomes has unknown metrics: {', '.join(unknown)}"
        )
    return HistoricalPolicy(
        name=name,
        policy=_parse_policy(payload.get("policy"), f"{field}.policy", name),
        outcomes={
            key: _number(item, f"{field}.outcomes.{key}")
            for key, item in outcomes.items()
        },
        metadata=_object(payload.get("metadata", {}), f"{field}.metadata"),
    )


def simulate_from_payload(payload: Any) -> Mapping[str, Any]:
    """Validate a request body and run it, raising ValueError on bad input."""

    payload = _object(payload, "request body")
    policy = _parse_policy(payload.get("policy", {}), "policy", "Unnamed Policy")
    config = _parse_config(payload.get("config", {}))

    simulations = _integer(
        payload.get("simulations", DEFAULT_SIMULATIONS), "simulations"
    )
    if not 1 <= simulations <= MAX_SIMULATIONS:
        raise ValueError(f"simulations must be between 1 and {MAX_SIMULATIONS}")

    seed = payload.get("seed")
    if seed is not None:
        seed = _integer(seed, "seed")

    items = payload.get("historical", [])
    if not isinstance(items, list):
        raise ValueError("historical must be an array")
    historical = [
        _parse_episode(item, f"historical[{index}]")
        for index, item in enumerate(items)
    ]

    result = run_monte_carlo(policy, config, simulations=simulations, seed=seed)
    return {
        "summary": result.summary,
        "notes": result.notes,
        "warnings": generate_context_warnings(policy, historical),
        "comparisons": compare_with_history(policy, result.summary, historical),
        "indicators": generate_pseudo_indicators(seed=seed),
    }


class PolicySimHandler(BaseHTTPRequestHandler):
    def _send_bytes(self, data: bytes, content_type: str, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, payload: Mapping[str, Any], status: int = 200) -> None:
        data = json.dumps(payload).encode("utf-8")
        self._send_bytes(data, "application/json", status)

    def _send_error_json(self, message: str, status: int) -> None:
        self._send_json({"error": message}, status=status)

    def do_GET(self) -> None:  # noqa: N802
        asset = STATIC_ASSETS.get(urlparse(self.path).path)
        if asset is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        filename, content_type = asset
        content = (WEB_DIR / filename).read_bytes()
        self._send_bytes(content, content_type, HTTPStatus.OK)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/simulate":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0:
            self._send_error_json("Invalid Content-Length", HTTPStatus.BAD_REQUEST)
            return
        if length > MAX_BODY_BYTES:
            self._send_error_json(
                f"Request body exceeds {MAX_BODY_BYTES} bytes",
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
            return
        raw_body = self.rfile.read(length)

        # A JSON content type forces a CORS preflight, which this server never grants.
        if self.headers.get_content_type() != "application/json":
            self._send_error_json(
                "Content-Type must be application/json",
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return

        try:
            payload = json.loads(raw_body)
        except (ValueError, RecursionError):
            self._send_error_json("Invalid JSON", HTTPStatus.BAD_REQUEST)
            return

        try:
            response = simulate_from_payload(payload)
        except ValueError as error:
            self._send_error_json(str(error), HTTPStatus.BAD_REQUEST)
            return

        self._send_json(response)


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = HTTPServer((host, port), PolicySimHandler)
    print(f"Policy simulation UI running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
