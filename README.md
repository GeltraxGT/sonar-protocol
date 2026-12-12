# Sonar Protocol

Discovery by ping and echo: **active sonar reveals topology but announces
you**; passive listening stays stealthy; a thermocline refracts signals so
deep nodes hide from the surface; silent running trades knowledge for safety.

Simulation + RFC-style spec ([`SPEC.md`](SPEC.md), explicitly not IETF).
Live demo: https://geltraxgt.github.io/sonar-protocol/

![Demo](docs/screenshots/demo.png)
![Ping sweep](docs/screenshots/sweep.gif)

## The trade-off

Every discovery mechanism leaks something. A ping is heard much farther
than its echoes return, so the adversary gets a bearing fix on you while
you map the field. Passive listening leaks nothing but only hears chatty,
surface nodes, with bearing-only error. A registry knows exactly who asked.
Gossip queries are visible to participants and the answers go stale.

Exposure is modelled 0..1 (adversary fix quality); ≥ 0.9 is "compromised".

## Benchmark (real run, `bench/results.json`, 10 seeds × 200 ticks, 60 nodes)

Calm scenario:

| strategy | coverage | mean error | peak exposure | compromised |
|---|---:|---:|---:|---:|
| active ping | 0.872 | 1.83 | 0.808 | 0% |
| passive listen | 0.347 | 8.79 | 0.000 | 0% |
| mixed (passive + rare ping) | 0.717 | 2.22 | 0.044 | 0% |
| silent running | 0.067 | 6.16 | 0.000 | 0% |
| gossip | 0.707 | 5.29 | 0.189 | 0% |
| registry | **1.000** | **0.24** | 0.920 | **100%** |

Other scenarios: quiet-deep crushes passive (coverage 0.083 — the
thermocline hides deep, quiet nodes) while gossip holds 0.638; with the
adversary close, active pinging is compromised 100% of seeds (peak
exposure 0.912) at the same coverage. Louder ping (power 1.5) reaches
0.928 coverage and is compromised every time; low power (0.45) gets 0.760
at peak exposure 0.138.

## Honest reading

- **The registry wins discovery outright** — complete, accurate, instant.
  Its cost is total: compromised 100%, and that knowledge does not decay.
  If you trust the registry and its watchers, use the registry.
- **Active sonar never reaches full coverage** (0.872 calm): the
  thermocline keeps deep nodes partially hidden (surface coverage 1.00,
  deep 0.68), and turning the power up buys coverage with compromise.
- **Passive is safe and biased**: zero exposure, but 0.347 coverage with
  8.79 mean error, skewed to chatty surface nodes; silent/deep nodes are
  effectively invisible.
- **Mixed is the sweet spot in this model** (0.717 coverage, 0.044 peak
  exposure) — but that is a property of the chosen constants, not a law.
- Gossip is respectable and layer-agnostic, at stale, error-heavy answers.

## Honest limits

Toy 2-D simulation with invented hearing/refraction/exposure constants;
no real acoustics, no measurement noise model beyond error scaling, no
identity/authentication, echo forgery and ping spoofing discussed in the
SPEC but not defended in code. Numbers measure the mechanism, not any
real network. Demo is a labelled in-browser simulation mirroring the rules
at smaller scale.

## Run it

```sh
git clone https://github.com/GeltraxGT/sonar-protocol.git
cd sonar-protocol
./bin/sonar demo          # one run per strategy, human-readable
./bin/sonar sim --strategy registry   # JSON metrics for one strategy
./bin/sonar bench         # regenerate bench/results.json
python3 -m unittest discover -s tests -v
```

Python 3.10+ stdlib only. MIT.
