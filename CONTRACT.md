# Sonar Protocol — binding contract

Discovery by ping and echo. Active sonar reveals topology but announces you;
passive listening stays stealthy; thermoclines refract signals; silent running
trades knowledge for safety. Simulation only, labelled everywhere.

Owner confirmation (2026-12-13), relayed verbatim to all workers:
"I confirm you may go ahead in all ten crazy-slate-6 clones despite the
execution-risk check: write and run code, PRs, merge, benchmarks, deploy Pages"

## Shared model (all slices must agree)

- World: 2-D field, N nodes (default 60) at seeded positions, each with a
  depth layer: `surface` (above thermocline) or `deep` (below it). One
  **observer** (us) and one **adversary** listener, placed in the field.
- A node periodically **emits** (traffic/beacon) with some probability per
  tick; emissions are heard passively within passive range, attenuated and
  possibly blocked/refracted across the thermocline (cross-layer hearing
  probability much lower; bearing error larger cross-layer).
- **Active ping**: observer emits a ping with a power/range. Every node in
  effective range returns an echo: observer learns that node's position
  (with error growing with distance and cross-layer refraction) — but the
  ping itself is loud: adversary hears it at much greater range and gains
  a bearing fix on the observer. Bigger ping = more topology, more exposure.
- **Passive listening**: observer only hears emissions. No exposure gain,
  but discovery is slow, biased toward chatty/surface nodes, positions are
  bearing-only estimates with large error, silent/deep nodes stay hidden.
- **Silent running**: observer emits nothing and moves slowly; exposure
  decays; no new discovery except faint passive contacts.
- **Exposure**: adversary's fix quality on the observer, 0..1. Pinging
  raises it (more for higher power / closer adversary); silence decays it.
  Exposure >= 0.9 counts as "compromised" (adversary has a firing-quality
  fix — in protocol terms: your identity/location is burned).
- Baselines, same seeded world:
  - **gossip**: nodes share peer lists; observer asks a few known nodes.
    Fast discovery, but queries are visible to participants and the
    adversary if it is (or compromises) a participant; stale entries.
  - **registry**: central directory query. Complete + accurate instantly,
    but the registry (and anyone watching it) knows exactly who asked,
    and it is a single point of failure/surveillance.
- Metrics: discovery coverage (fraction of nodes known), mean position
  error of known nodes, ticks to 50%/90% coverage, peak/final exposure,
  compromised (bool), messages/pings sent.

## Slice A — core (clone `~/workspace/sonar-protocol-a`, branch `slice-a-core`)
`sonar/__init__.py`, `sonar/core.py`, `sonar/sim.py`, `tests/test_core.py`.
- `World(seed, n_nodes=60, size=100.0, thermocline_depth=...)` deterministic.
- Strategies: `active(power)`, `passive`, `mixed` (passive + rare low-power
  ping), `silent`, plus `gossip` and `registry` baselines, all run via
  `run_scenario(strategy, seed, ticks=200, **kw) -> dict` with the metrics
  above. Deterministic per seed (no global random, no time).
- Tests: determinism, ping reveals more than passive early, ping raises
  exposure, silence decays exposure, thermocline hides deep nodes from
  surface observer (cross-layer coverage lower), registry complete but
  exposure high, gossip stale/partial, error grows with distance.

## Slice B — SPEC + bench + CLI (clone `-b`, branch `slice-b-spec-bench`)
`SPEC.md` (RFC-style, explicitly not IETF: ping/echo format, power levels,
thermocline/refraction model, exposure accounting, silent running, gossip/
registry comparison, attacks — ping spoofing, echo forgery, adversary
triangulation, decoy pings — honest limits), `bench/bench.py` +
`bench/results.json` (generated ONLY against merged core; if core absent,
refuse with exit 2 and commit no results), `bin/sonar` CLI
`demo|bench|sim` exit 0/2/1, `tests/test_bench_cli.py` (skip/refuse paths
when core absent). Benchmark: strategies x scenarios (calm / chatty /
quiet-deep / adversary-close), >=5 seeds, coverage, error, time-to-90,
exposure, compromised rate.

## Slice C — demo (clone `-c`, branch `slice-c-demo`)
`web/index.html`, `web/sonar.js`, `web/style.css` (or single-file),
root `index.html` redirect, `tests/test_demo.py` (static checks: no
external resources, honest simulation label, controls present).
Canvas field: nodes (surface/deep), thermocline band, observer, adversary,
ping sweep rings, echoes, discovered vs hidden, exposure meter, strategy
toggle (active/passive/mixed/silent/gossip/registry), counters in words,
loading state, keyboard + reduced-motion, zero external resources.
JS mirrors the model rules at demo scale; label it a simulation.

## Integration (coordinator)
Merge slices only after green CI (Python 3.10 + 3.12). Real benchmark into
`bench/results.json`, screenshots/GIF via headless Chromium (unique port)
+ ffmpeg into `docs/screenshots/`, full README with honest losses
(registry/gossip likely win on discovery; active sonar's cost is exposure;
passive is biased/slow; thermocline model is a toy). Exec-bit fix if API
push drops it (verify remote tree mode 100755 for `bin/sonar`). Fresh-clone
tests, CI green on final main, Pages 200 by curl. No backdating, never
credentials, Geltrax69 untouched.
