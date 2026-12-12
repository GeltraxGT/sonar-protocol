"""Slice B tests: SPEC, benchmark, CLI.

These must pass with or without the simulation core (slice A):
- core absent  -> bench/CLI refuse with exit 2 and write no results;
- core present -> sim/demo/bench run for real (small parameters).
Aggregation logic is unit-tested against an in-test stub; that stub is a
test double for arithmetic only and never produces committed results.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_bench():
    path = os.path.join(ROOT, "bench", "bench.py")
    spec = importlib.util.spec_from_file_location("sonar_bench_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bench = load_bench()
CORE_PRESENT = bench.core_present()


def run_cli(*args):
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "bin", "sonar")] + list(args),
        capture_output=True, text=True, cwd=ROOT, timeout=120)


class Spec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8") as fh:
            cls.spec = fh.read()

    def test_explicitly_not_ietf(self):
        self.assertIn("not an IETF", self.spec)

    def test_labelled_simulation(self):
        self.assertIn("simulation", self.spec.lower())

    def test_covers_contract_topics(self):
        for topic in ("ping", "echo", "power", "thermocline", "exposure",
                      "silent running", "gossip", "registry",
                      "ping spoofing", "echo forgery", "triangulation",
                      "decoy", "honest limits"):
            self.assertIn(topic, self.spec.lower(), topic)


class BenchDesign(unittest.TestCase):
    def test_strategies_and_scenarios(self):
        self.assertEqual(bench.STRATEGIES,
                         ["active", "passive", "mixed", "silent",
                          "gossip", "registry"])
        self.assertEqual(sorted(bench.SCENARIOS),
                         ["adversary-close", "calm", "chatty", "quiet-deep"])

    def test_at_least_five_seeds_by_default(self):
        self.assertGreaterEqual(len(bench.DEFAULT_SEEDS), 5)

    def test_normalise_aliases_and_compromised_derivation(self):
        m = bench.normalise({"discovery_coverage": 0.5, "mean_error": 3.0,
                             "ticks_to_90": 120, "peak_exposure": 0.95,
                             "exposure": 0.4, "pings": 7})
        self.assertEqual(m["coverage"], 0.5)
        self.assertEqual(m["mean_position_error"], 3.0)
        self.assertEqual(m["t90"], 120)
        self.assertEqual(m["final_exposure"], 0.4)
        self.assertEqual(m["messages_sent"], 7)
        self.assertTrue(m["compromised"])  # peak >= 0.9 per CONTRACT

    def test_normalise_missing_metrics_stay_none(self):
        m = bench.normalise({"coverage": 0.1})
        self.assertIsNone(m["t90"])
        self.assertIsNone(m["compromised"])

    def test_normalise_rejects_non_dict(self):
        with self.assertRaises(ValueError):
            bench.normalise([1, 2, 3])

    def test_aggregate_t90_reports_reached_rate(self):
        runs = [bench.normalise({"coverage": 1.0, "t90": 100,
                                 "compromised": True}),
                bench.normalise({"coverage": 0.5, "compromised": False})]
        cell = bench.aggregate(runs)
        self.assertEqual(cell["t90"], 100)          # mean over reached only
        self.assertEqual(cell["t90_reached_rate"], 0.5)  # ...and says so
        self.assertEqual(cell["compromised_rate"], 0.5)
        self.assertEqual(cell["coverage"], 0.75)

    def test_scenario_kwargs_scenario_param(self):
        def fake(strategy, seed, ticks=200, scenario="calm"):
            return {}
        kwargs, applied = bench.scenario_kwargs(fake, "chatty")
        self.assertEqual(kwargs, {"scenario": "chatty"})
        self.assertEqual(applied, {"scenario": "chatty"})

    def test_scenario_kwargs_named_alias(self):
        def fake(strategy, seed, ticks=200, emission_rate=1.0, deep_fraction=0.5):
            return {}
        kwargs, applied = bench.scenario_kwargs(fake, "quiet-deep")
        self.assertEqual(kwargs, {"emission_rate": 0.2, "deep_fraction": 0.80})
        self.assertEqual(applied, kwargs)

    def test_scenario_kwargs_var_keyword(self):
        def fake(strategy, seed, ticks=200, **kw):
            return {}
        kwargs, _ = bench.scenario_kwargs(fake, "adversary-close")
        self.assertEqual(kwargs, {"adversary_distance": 15.0})

    def test_scenario_kwargs_unparameterised_is_labelled(self):
        def fake(strategy, seed, ticks=200):
            return {}
        kwargs, applied = bench.scenario_kwargs(fake, "chatty")
        self.assertEqual(kwargs, {})
        self.assertIn("_note", applied)

    def test_run_benchmark_grid_with_stub_core(self):
        # Stub core: arithmetic test double only, never a source of results.
        def fake(strategy, seed, ticks=200, **kw):
            return {"coverage": 0.9, "mean_position_error": 2.0,
                    "t50": 10, "t90": 50, "peak_exposure": 0.3,
                    "final_exposure": 0.1, "compromised": False,
                    "messages_sent": 5}
        results = bench.run_benchmark(fake, seeds=[1, 2, 3], ticks=20)
        self.assertTrue(results["simulation"])
        self.assertEqual(len(results["cells"]), 24)  # 6 strategies x 4 scenarios
        self.assertEqual(results["cells"]["calm/active"]["coverage"], 0.9)
        self.assertIn("quiet-deep", results["scenario_params_applied"])


class CliUsage(unittest.TestCase):
    def test_no_args_exit_1(self):
        self.assertEqual(run_cli().returncode, 1)

    def test_help_exit_0(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("demo", proc.stdout)

    def test_unknown_command_exit_1(self):
        self.assertEqual(run_cli("frobnicate").returncode, 1)

    def test_unknown_strategy_exit_1(self):
        self.assertEqual(run_cli("sim", "--strategy", "loud").returncode, 1)

    def test_unknown_scenario_exit_1(self):
        self.assertEqual(run_cli("sim", "--scenario", "stormy").returncode, 1)

    def test_bad_seed_exit_1(self):
        self.assertEqual(run_cli("sim", "--seed", "abc").returncode, 1)

    def test_bench_bad_args_exit_1_not_2(self):
        # Exit 2 is reserved for core-absent refusal.
        self.assertEqual(run_cli("bench", "--seeds", "0").returncode, 1)

    def test_cli_has_shebang(self):
        with open(os.path.join(ROOT, "bin", "sonar"), encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("#!"))


@unittest.skipIf(CORE_PRESENT, "core present: refusal path not applicable")
class CoreAbsentRefusal(unittest.TestCase):
    def test_demo_refuses_exit_2(self):
        proc = run_cli("demo")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("core", proc.stderr.lower())

    def test_sim_refuses_exit_2(self):
        proc = run_cli("sim", "--strategy", "active", "--seed", "1")
        self.assertEqual(proc.returncode, 2)

    def test_bench_refuses_exit_2_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            proc = run_cli("bench", "--out", out)
            self.assertEqual(proc.returncode, 2)
            self.assertFalse(os.path.exists(out))

    def test_bench_module_refuses_exit_2_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "bench", "bench.py"),
                 "--out", out],
                capture_output=True, text=True, cwd=ROOT, timeout=60)
            self.assertEqual(proc.returncode, 2)
            self.assertFalse(os.path.exists(out))


@unittest.skipUnless(CORE_PRESENT, "core absent: live paths not applicable")
class CorePresentLive(unittest.TestCase):
    def test_sim_exit_0_json(self):
        proc = run_cli("sim", "--strategy", "mixed", "--seed", "1",
                       "--ticks", "20")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["simulation"])
        self.assertIn("coverage", payload["metrics"])

    def test_demo_exit_0(self):
        proc = run_cli("demo", "--ticks", "20")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("simulation", proc.stdout.lower())

    def test_bench_writes_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            proc = run_cli("bench", "--seeds", "2", "--ticks", "20",
                           "--out", out)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(out, encoding="utf-8") as fh:
                results = json.load(fh)
            self.assertEqual(len(results["cells"]), 24)


if __name__ == "__main__":
    unittest.main()
