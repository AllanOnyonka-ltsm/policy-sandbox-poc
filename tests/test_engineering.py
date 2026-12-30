import http.client
import json
import threading
import unittest
from http.server import HTTPServer

from policy_sim import (
    HistoricalPolicy,
    PolicyInput,
    SimulationConfig,
    compare_with_history,
    generate_context_warnings,
    run_monte_carlo,
)
from policy_sim.server import MAX_BODY_BYTES, MAX_SIMULATIONS, PolicySimHandler


NEUTRAL = PolicyInput(
    name="Neutral", tax_change=0.0, subsidy_change=0.0, transfer_change=0.0
)


class QuietHandler(PolicySimHandler):
    def log_message(self, format, *args):
        return


class ModelTests(unittest.TestCase):
    def test_zero_policy_without_shocks_reproduces_baselines(self):
        config = SimulationConfig(shock_std_gdp=0.0, shock_std_inflation=0.0)
        summary = run_monte_carlo(NEUTRAL, config, simulations=10, seed=1).summary
        self.assertAlmostEqual(summary["gdp_growth"]["mean"], config.baseline_gdp_growth)
        self.assertAlmostEqual(summary["inflation"]["mean"], config.baseline_inflation)
        self.assertAlmostEqual(
            summary["poverty_rate"]["mean"], config.baseline_poverty_rate
        )

    def test_no_history_is_not_reported_as_no_difference(self):
        self.assertEqual(
            generate_context_warnings(NEUTRAL, iter([])),
            ["No historical episodes supplied; context was not assessed."],
        )

    def test_comparison_uses_historical_policy_and_outcomes(self):
        episode = HistoricalPolicy(
            name="Episode",
            policy=PolicyInput(
                name="Episode",
                tax_change=-0.01,
                subsidy_change=0.0,
                transfer_change=0.0,
            ),
            outcomes={"gdp_growth": 0.05},
        )
        lines = compare_with_history(
            NEUTRAL, {"gdp_growth": {"mean": 0.02}}, [episode]
        )
        self.assertIn("tax_change +1.00 pp", lines[0])
        self.assertIn("gdp_growth 2.00% vs 5.00%", lines[1])

    def test_poverty_rate_clamped_to_valid_bounds(self):
        policy = PolicyInput(
            name="Large Transfer",
            tax_change=0.0,
            subsidy_change=0.0,
            transfer_change=0.20,
        )
        result = run_monte_carlo(policy, SimulationConfig(), simulations=50, seed=7)
        self.assertGreaterEqual(result.summary["poverty_rate"]["min"], 0.0)
        self.assertLessEqual(result.summary["poverty_rate"]["max"], 1.0)
        self.assertTrue(any("clamped" in note for note in result.notes))


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=10
        )
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def post(self, body, content_type="application/json"):
        status, data = self.request(
            "POST", "/api/simulate", body, {"Content-Type": content_type}
        )
        return status, json.loads(data)

    def test_serves_only_known_assets(self):
        for path in ("/", "/static/app.js", "/static/styles.css"):
            self.assertEqual(self.request("GET", path)[0], 200, path)
        escapes = (
            "/static/../server.py",
            "/static/../../pyproject.toml",
            "/static//etc/passwd",
            f"/static/{__file__}".replace("\\", "/").replace(" ", "%20"),
            "/static/index.html",
        )
        for path in escapes:
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_valid_request_returns_results(self):
        status, data = self.post(json.dumps({"simulations": 10, "seed": 1}))
        self.assertEqual(status, 200)
        self.assertIn("gdp_growth", data["summary"])
        self.assertEqual(data["comparisons"], [])

    def test_invalid_values_return_400_naming_the_field(self):
        cases = (
            ([], "request body"),
            ({"policy": None}, "policy"),
            ({"policy": {"tax_change": None}}, "policy.tax_change"),
            ({"policy": {"tax_change": float("nan")}}, "policy.tax_change"),
            ({"policy": {"tax_change": 10**400}}, "policy.tax_change"),
            ({"simulations": 0}, "simulations"),
            ({"simulations": MAX_SIMULATIONS + 1}, "simulations"),
            ({"simulations": 1.5}, "simulations"),
            ({"seed": []}, "seed"),
            ({"config": {"shock_correlation": 2}}, "shock_correlation"),
            ({"historical": {}}, "historical"),
            ({"historical": [{}]}, "historical[0].policy"),
            ({"historical": [{"policy": {}, "outcomes": {"x": 1}}]}, "outcomes"),
            ({"policy": {"transfer_change": 0.30}}, "policy.transfer_change"),
            ({"policy": {"tax_change": -0.25}}, "policy.tax_change"),
            ({"config": {"baseline_poverty_rate": -0.1}}, "baseline_poverty_rate"),
            ({"config": {"baseline_poverty_rate": 1.1}}, "baseline_poverty_rate"),
        )
        for payload, field in cases:
            status, data = self.post(json.dumps(payload))
            self.assertEqual(status, 400, payload)
            self.assertIn(field, data["error"])

    def test_policy_change_exceeding_cap_returns_400(self):
        status, data = self.post(json.dumps({"policy": {"transfer_change": 0.30}}))
        self.assertEqual(status, 400)
        self.assertIn("policy.transfer_change", data["error"])

    def test_invalid_baseline_poverty_rate_returns_400(self):
        status, data = self.post(json.dumps({"config": {"baseline_poverty_rate": -0.1}}))
        self.assertEqual(status, 400)
        self.assertIn("baseline_poverty_rate", data["error"])

    def test_malformed_json_returns_400(self):
        for body in (b"{", b"\xff", b"[" * 50_000):
            self.assertEqual(self.post(body)[0], 400)

    def test_non_json_content_type_returns_415(self):
        self.assertEqual(self.post("{}", content_type="text/plain")[0], 415)

    def test_oversized_body_is_rejected_before_it_is_read(self):
        status, _ = self.request(
            "POST",
            "/api/simulate",
            headers={"Content-Length": str(MAX_BODY_BYTES + 1)},
        )
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main()
