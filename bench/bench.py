#!/usr/bin/env python3
"""Sonar Protocol benchmark (simulation only).

Runs every strategy x scenario over multiple seeds against the simulation
core (slice A: ``sonar`` package, ``run_scenario``) and writes
``bench/results.json``.

Honesty rules (CONTRACT.md, slice B):
- If the core is absent, refuse with exit code 2 and write NO results file.
  Numbers are never fabricated, estimated, or carried over from elsewhere.
- Results record exactly which scenario parameters were actually passed to
  the core, so a scenario the core cannot parameterise is labelled as such
  instead of silently duplicating another scenario under a new name.
- t90 averages state how many seeds reached 90% coverage; unreachable is
  reported as null + a reached-rate, never averaged away.

Exit codes: 0 success, 2 core absent (refusal), 1 other error.
Stdlib only.
"""

import argparse
import inspect
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

STRATEGIES = ["active", "passive", "mixed", "silent", "gossip", "registry"]

# Scenario definitions. Values are the parameters this benchmark *asks* the
# core for; see scenario_kwargs() for how they are matched to what the core
# actually accepts, and the results file for what was really applied.
SCENARIOS = {
    "calm": {},
    "chatty": {"emit_probability": 0.30},
    "quiet-deep": {"emit_probability": 0.02, "deep_fraction": 0.80},
    "adversary-close": {"adversary_distance": 15.0},
}

# Aliases the core might use for the same concepts. When the core exposes a
# named parameter, the first alias it recognises wins.
PARAM_ALIASES = {
    "emit_probability": ("emit_probability", "emission_probability",
                         "emit_prob", "emission_prob", "chattiness"),
    "deep_fraction": ("deep_fraction", "fraction_deep", "deep_ratio"),
    "adversary_distance": ("adversary_distance", "adversary_range",
                           "adversary_dist"),
}

DEFAULT_SEEDS = list(range(1, 11))  # 10 seeds (>= 5 per CONTRACT)
DEFAULT_TICKS = 200

CORE_ABSENT_MSG = (
    "sonar core not found: no run_scenario in sonar.sim / sonar.core / sonar. "
    "The benchmark refuses to run (and writes no results) until the core "
    "(slice A) is merged. No numbers have been fabricated."
)


class CoreAbsent(Exception):
    """Raised when the simulation core is not importable."""


def load_core():
    """Return the core's run_scenario callable, or raise CoreAbsent."""
    errors = []
    for mod_name in ("sonar.sim", "sonar.core", "sonar"):
        try:
            module = __import__(mod_name, fromlist=["run_scenario"])
        except ImportError as exc:
            errors.append("%s: %s" % (mod_name, exc))
            continue
        fn = getattr(module, "run_scenario", None)
        if callable(fn):
            return fn
        errors.append("%s: no run_scenario" % mod_name)
    raise CoreAbsent(CORE_ABSENT_MSG + " (" + "; ".join(errors) + ")")


def core_present():
    try:
        load_core()
        return True
    except CoreAbsent:
        return False


def scenario_kwargs(run_scenario, scenario):
    """Map a scenario to kwargs the core actually accepts.

    Returns (kwargs, applied) where ``applied`` describes, for the results
    file, what was really passed:
    - core takes a ``scenario`` parameter -> pass the name, core defines it;
    - core takes named parameters -> pass the recognised aliases;
    - core takes **kwargs -> pass the canonical names;
    - core takes none of these -> pass nothing and say so in ``applied``.
    """
    params = inspect.signature(run_scenario).parameters
    if "scenario" in params:
        return {"scenario": scenario}, {"scenario": scenario}
    wanted = SCENARIOS[scenario]
    if not wanted:
        return {}, {}
    kwargs = {}
    for canonical, value in wanted.items():
        for alias in PARAM_ALIASES[canonical]:
            if alias in params:
                kwargs[alias] = value
                break
    if kwargs:
        return kwargs, dict(kwargs)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(wanted), dict(wanted)
    return {}, {"_note": "core accepts no scenario parameters; "
                          "ran with core defaults"}


# Metric key aliases: the contract names the metrics, slice A chooses the
# exact dict keys. Normalise defensively; missing metrics stay None.
METRIC_ALIASES = {
    "coverage": ("coverage", "discovery_coverage", "fraction_known",
                 "known_fraction"),
    "mean_position_error": ("mean_position_error", "mean_error",
                            "position_error", "error"),
    "t50": ("t50", "ticks_to_50", "time_to_50", "ticks_to_50pct"),
    "t90": ("t90", "ticks_to_90", "time_to_90", "ticks_to_90pct"),
    "peak_exposure": ("peak_exposure", "max_exposure", "exposure_peak"),
    "final_exposure": ("final_exposure", "exposure_final", "exposure"),
    "compromised": ("compromised", "is_compromised"),
    "messages_sent": ("messages_sent", "messages", "pings_sent", "pings",
                      "emissions_sent"),
}


def normalise(raw):
    """Pick canonical metrics out of a core result dict (None if absent)."""
    if not isinstance(raw, dict):
        raise ValueError("core run_scenario must return a dict, got %r"
                         % type(raw).__name__)
    out = {}
    for canonical, aliases in METRIC_ALIASES.items():
        value = None
        for alias in aliases:
            if alias in raw and raw[alias] is not None:
                value = raw[alias]
                break
        out[canonical] = value
    # Compromised is defined by the contract as peak exposure >= 0.9; derive
    # it if the core reports exposure but not the flag.
    if out["compromised"] is None and out["peak_exposure"] is not None:
        out["compromised"] = out["peak_exposure"] >= 0.9
    return out


def _mean(values):
    vals = [v for v in values if v is not None]
    return round(statistics.fmean(vals), 6) if vals else None


def aggregate(runs):
    """Aggregate normalised per-seed runs into one benchmark cell."""
    t90_reached = [r["t90"] for r in runs if r["t90"] is not None]
    compromised = [r["compromised"] for r in runs
                   if r["compromised"] is not None]
    return {
        "seeds": len(runs),
        "coverage": _mean([r["coverage"] for r in runs]),
        "mean_position_error": _mean(
            [r["mean_position_error"] for r in runs]),
        "t50": _mean([r["t50"] for r in runs]),
        "t90": _mean(t90_reached),
        "t90_reached_rate": (round(len(t90_reached) / len(runs), 6)
                             if runs else None),
        "peak_exposure": _mean([r["peak_exposure"] for r in runs]),
        "final_exposure": _mean([r["final_exposure"] for r in runs]),
        "compromised_rate": (round(sum(1 for c in compromised if c)
                                   / len(compromised), 6)
                             if compromised else None),
        "messages_sent": _mean([r["messages_sent"] for r in runs]),
    }


def run_benchmark(run_scenario, seeds=DEFAULT_SEEDS, ticks=DEFAULT_TICKS,
                  strategies=STRATEGIES, scenarios=None):
    """Run the full grid. Returns the results dict (does not write files)."""
    scenarios = list(SCENARIOS) if scenarios is None else scenarios
    cells = {}
    raw_runs = {}
    applied_by_scenario = {}
    for scenario in scenarios:
        kwargs, applied = scenario_kwargs(run_scenario, scenario)
        applied_by_scenario[scenario] = applied
        for strategy in strategies:
            runs = []
            for seed in seeds:
                raw = run_scenario(strategy, seed, ticks=ticks, **kwargs)
                runs.append(normalise(raw))
            key = "%s/%s" % (scenario, strategy)
            cells[key] = aggregate(runs)
            raw_runs[key] = runs
    return {
        "simulation": True,
        "note": ("Simulation results from the sonar core model (SPEC.md). "
                 "These numbers describe the toy model, not any real "
                 "protocol, network, or physical system."),
        "strategies": list(strategies),
        "scenarios": scenarios,
        "scenario_params_applied": applied_by_scenario,
        "seeds": list(seeds),
        "ticks": ticks,
        "cells": cells,
        "raw_runs": raw_runs,
    }


def format_table(results):
    lines = [
        "Sonar Protocol benchmark (simulation only)",
        "seeds=%s ticks=%s" % (results["seeds"], results["ticks"]),
        "%-18s %-9s %8s %8s %8s %8s %8s %11s" % (
            "scenario", "strategy", "coverage", "error", "t90",
            "t90_rate", "peak_exp", "compromised"),
    ]
    for scenario in results["scenarios"]:
        for strategy in results["strategies"]:
            cell = results["cells"]["%s/%s" % (scenario, strategy)]

            def fmt(v):
                return "     n/a" if v is None else "%8.3f" % v

            lines.append("%-18s %-9s %s %s %s %s %s %11s" % (
                scenario, strategy, fmt(cell["coverage"]),
                fmt(cell["mean_position_error"]), fmt(cell["t90"]),
                fmt(cell["t90_reached_rate"]), fmt(cell["peak_exposure"]),
                "n/a" if cell["compromised_rate"] is None
                else "%.3f" % cell["compromised_rate"]))
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Usage errors are exit 1 here; exit 2 is reserved for core-absent.
        self.print_usage(sys.stderr)
        self.exit(1, "%s: error: %s\n" % (self.prog, message))


def main(argv=None):
    parser = _Parser(
        prog="bench.py",
        description="Sonar Protocol benchmark (simulation only). "
                    "Refuses (exit 2, no results file) if the core is absent.")
    parser.add_argument("--seeds", type=int, default=len(DEFAULT_SEEDS),
                        help="number of seeds, starting at 1 (default %(default)s)")
    parser.add_argument("--ticks", type=int, default=DEFAULT_TICKS,
                        help="ticks per run (default %(default)s)")
    parser.add_argument("--out", default=os.path.join(ROOT, "bench",
                                                      "results.json"),
                        help="results path (default bench/results.json)")
    args = parser.parse_args(argv)
    if args.seeds < 1 or args.ticks < 1:
        parser.error("--seeds and --ticks must be positive")
    try:
        run_scenario = load_core()
    except CoreAbsent as exc:
        print("refusing to benchmark: %s" % exc, file=sys.stderr)
        return 2
    try:
        results = run_benchmark(run_scenario,
                                seeds=list(range(1, args.seeds + 1)),
                                ticks=args.ticks)
    except Exception as exc:  # core present but failed: report, write nothing
        print("benchmark failed: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 1
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(format_table(results))
    print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
