import unittest

from sonar import (STRATEGIES, World, echo_error, exposure_gain,
                   hearing_probability, passive_error, ping_range,
                   run_scenario)

SEEDS = range(1, 6)


def mean(strategy, key, seeds=SEEDS, **kw):
    values = [run_scenario(strategy, seed, **kw)[key] for seed in seeds]
    values = [v for v in values if v is not None]
    return sum(values) / len(values)


class WorldTest(unittest.TestCase):
    def test_world_is_deterministic_per_seed(self):
        a = World(7)
        b = World(7)
        self.assertEqual(
            [(n.x, n.y, n.layer, n.emit_prob) for n in a.nodes],
            [(n.x, n.y, n.layer, n.emit_prob) for n in b.nodes])
        self.assertEqual(a.observer, b.observer)
        self.assertEqual(a.adversary, b.adversary)

    def test_different_seeds_differ(self):
        a = World(7)
        b = World(8)
        self.assertNotEqual([(n.x, n.y) for n in a.nodes],
                            [(n.x, n.y) for n in b.nodes])

    def test_world_has_both_layers(self):
        world = World(3, n_nodes=60)
        layers = {node.layer for node in world.nodes}
        self.assertEqual(layers, {"surface", "deep"})
        for node in world.nodes:
            if node.layer == "deep":
                self.assertGreater(node.depth, world.thermocline_depth)
            else:
                self.assertLessEqual(node.depth, world.thermocline_depth)


class ScenarioTest(unittest.TestCase):
    def test_deterministic_per_seed(self):
        for strategy in STRATEGIES:
            self.assertEqual(run_scenario(strategy, 11),
                             run_scenario(strategy, 11), strategy)

    def test_metrics_shape(self):
        result = run_scenario("active", 1)
        for key in ("coverage", "mean_error", "t50", "t90",
                    "peak_exposure", "final_exposure", "compromised",
                    "messages"):
            self.assertIn(key, result)
        self.assertGreaterEqual(result["coverage"], 0.0)
        self.assertLessEqual(result["coverage"], 1.0)
        self.assertIsInstance(result["compromised"], bool)

    def test_unknown_strategy_rejected(self):
        with self.assertRaises(ValueError):
            run_scenario("telepathy", 1)

    def test_ping_reveals_more_than_passive_early(self):
        active = mean("active", "coverage", ticks=20)
        passive = mean("passive", "coverage", ticks=20)
        self.assertGreater(active, passive + 0.3)

    def test_ping_raises_exposure_passive_does_not(self):
        self.assertGreater(mean("active", "peak_exposure"), 0.5)
        self.assertEqual(mean("passive", "peak_exposure"), 0.0)
        self.assertEqual(mean("passive", "messages"), 0)

    def test_bigger_ping_more_coverage_more_exposure(self):
        low_cov = mean("active", "coverage", power=0.45)
        high_cov = mean("active", "coverage", power=1.5)
        low_exp = mean("active", "peak_exposure", power=0.45)
        high_exp = mean("active", "peak_exposure", power=1.5)
        self.assertGreater(high_cov, low_cov)
        self.assertGreater(high_exp, low_exp)

    def test_loud_ping_or_close_adversary_compromises(self):
        loud = [run_scenario("active", seed, power=1.5) for seed in SEEDS]
        close = [run_scenario("active", seed, adversary_close=True)
                 for seed in SEEDS]
        self.assertTrue(all(r["compromised"] for r in loud))
        self.assertTrue(all(r["compromised"] for r in close))

    def test_silence_decays_exposure(self):
        result = run_scenario("silent", 1, initial_exposure=0.8)
        self.assertLess(result["final_exposure"], 0.1)
        self.assertEqual(result["messages"], 0)
        # Silent running also discovers far less than passive listening.
        self.assertLess(mean("silent", "coverage"),
                        mean("passive", "coverage"))

    def test_thermocline_hides_deep_nodes(self):
        for strategy in ("active", "passive", "mixed"):
            surface = mean(strategy, "surface_coverage")
            deep = mean(strategy, "deep_coverage")
            self.assertGreater(surface, deep + 0.2, strategy)

    def test_passive_is_slow_and_inaccurate(self):
        self.assertLess(mean("passive", "coverage"), 0.6)
        self.assertGreater(mean("passive", "mean_error"),
                           mean("active", "mean_error") * 2)

    def test_mixed_keeps_exposure_low(self):
        self.assertLess(mean("mixed", "peak_exposure"), 0.2)
        self.assertGreater(mean("mixed", "coverage"),
                           mean("passive", "coverage"))

    def test_registry_complete_but_exposure_high(self):
        for seed in SEEDS:
            result = run_scenario("registry", seed)
            self.assertEqual(result["coverage"], 1.0)
            self.assertEqual(result["t90"], 1)
            self.assertGreaterEqual(result["peak_exposure"], 0.9)
            self.assertTrue(result["compromised"])
            self.assertLess(result["mean_error"], 1.0)

    def test_gossip_partial_and_stale(self):
        coverage = mean("gossip", "coverage")
        self.assertGreater(coverage, mean("passive", "coverage"))
        self.assertLess(coverage, 0.9)  # partial, never complete
        # Stale peer-list positions: much worse error than a ping echo.
        self.assertGreater(mean("gossip", "mean_error"),
                           mean("active", "mean_error") * 1.5)
        # Queries are visible, but far less exposing than pinging.
        self.assertGreater(mean("gossip", "peak_exposure"), 0.0)
        self.assertLess(mean("gossip", "peak_exposure"),
                        mean("active", "peak_exposure"))


class ModelFunctionTest(unittest.TestCase):
    def test_error_grows_with_distance(self):
        for func in (echo_error, passive_error):
            self.assertLess(func(10.0), func(50.0))
            self.assertLess(func(50.0), func(90.0))
        # Bearing-only passive estimates are far worse than echoes.
        self.assertGreater(passive_error(30.0), echo_error(30.0) * 3)

    def test_cross_layer_penalty(self):
        self.assertGreater(echo_error(30.0, cross_layer=True),
                           echo_error(30.0))
        self.assertGreater(passive_error(30.0, cross_layer=True),
                           passive_error(30.0))
        self.assertLess(hearing_probability(20.0, cross_layer=True),
                        hearing_probability(20.0))

    def test_ping_range_and_exposure_gain(self):
        self.assertLess(ping_range(0.45), ping_range(1.0))
        self.assertLess(ping_range(1.0), ping_range(1.5))
        self.assertGreater(exposure_gain(1.5, 50.0),
                           exposure_gain(0.45, 50.0))
        self.assertGreater(exposure_gain(1.0, 20.0),
                           exposure_gain(1.0, 80.0))
        # A ping the adversary cannot hear gains no exposure.
        self.assertEqual(exposure_gain(0.45, 500.0), 0.0)


if __name__ == "__main__":
    unittest.main()
