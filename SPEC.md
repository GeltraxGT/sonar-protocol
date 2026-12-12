# Sonar Protocol Specification

```
Sonar Protocol                                    GeltraxGT
Category: Experimental (simulation)               December 2026
Status:   Informal specification -- NOT an IETF document
```

> **This is not an IETF RFC.** It borrows the RFC document *shape* (abstract,
> terminology, message formats, security considerations) because that shape is
> a good way to write a protocol down. It has not been submitted to, reviewed
> by, or published by the IETF, the IRTF, or any standards body, it has no RFC
> number, and it must not be cited as one.
>
> **This is a simulation.** Everything described here is a toy model of
> discovery under an adversary, implemented in this repository for study and
> demonstration. It is not a deployed network protocol, it has not been
> tested on any real network, and its numbers describe the model, not the
> world. Where this document gives formulas, they define the model; they are
> not measurements of physical sonar, radio, or any real medium.

## Abstract

Sonar Protocol is a model of peer discovery where learning about the network
and being learned about are the same act viewed from two sides. An observer
can discover nodes *actively*, by emitting a ping and collecting echoes, which
is fast and accurate but announces the observer to any listener. It can
discover nodes *passively*, by listening to traffic nodes emit anyway, which
is stealthy but slow, biased, and imprecise. Between those poles sit mixed
strategies and *silent running*, which trades knowledge for safety outright.
A *thermocline* -- a boundary layer in the field -- refracts and attenuates
signals crossing it, so depth is both a hiding place and a blind spot. The
protocol's central quantity is *exposure*: how good a fix a passive adversary
has on the observer, accumulated by emitting and decayed by silence.

Two baselines frame the design space: *gossip*, where nodes share peer lists,
and a *registry*, a central directory that answers completely and instantly
while learning exactly who asked. Both usually discover more, faster, than
sonar does. What sonar buys is not discovery performance; it is control over
who learns what about you while you discover. Whether that trade is worth it
is the question the simulation exists to make concrete.

## 1. Introduction

Most discovery mechanisms are evaluated on speed, completeness, and cost in
messages. Sonar Protocol adds a fourth axis that real systems often ignore
until it is too late: **what the act of discovery reveals about the
discoverer**. A directory query tells the directory (and anyone watching it)
that you exist, when you asked, and what you were interested in. A gossip
query tells your peers. A broadcast probe tells everyone in range. Passive
listening tells nobody anything -- and learns correspondingly little.

The submarine analogy is deliberate and is only an analogy. Active sonar
gives a submarine a picture of its surroundings and gives every other
submarine a bearing on it. Passive sonar hears only what others emit.
Thermoclines bend sound, creating shadow zones. Silent running is the
decision that not being found matters more than knowing. The protocol maps
each of these onto peer discovery so the trade-offs can be simulated,
measured, and argued about with numbers instead of intuitions.

### 1.1 Requirements language

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT",
"SHOULD", "SHOULD NOT", "RECOMMENDED", "MAY", and "OPTIONAL" in this
document are to be interpreted as described in RFC 2119 / RFC 8174 -- cited
here for the convention only; this document is not an IETF publication (see
the notice at the top).

### 1.2 Scope and non-goals

In scope: the discovery model, message formats, power levels, the
thermocline/refraction model, exposure accounting, silent running, strategy
definitions, comparison with gossip and registry baselines, attacks against
the model, and honest limits.

Out of scope: transport, addressing, identity, authentication, encryption,
routing after discovery, and any claim about real networks or real acoustics.
A real system built on these ideas would need all of those, and several of
them (notably authentication) change the attack analysis in Section 11.

## 2. Terminology

- **Field**: the 2-D area containing all nodes. Default size 100 x 100 units,
  default population 60 nodes. Positions are seeded and deterministic.
- **Node**: a discoverable peer. Each node has a position and a **depth
  layer**: `surface` (above the thermocline) or `deep` (below it).
- **Observer**: the party doing discovery ("us"). Exactly one per scenario.
- **Adversary**: a passive listener in the field that accumulates a fix on
  the observer from the observer's emissions. Exactly one per scenario. The
  adversary does not emit and does not interfere; it only learns.
- **Emission**: traffic or a beacon a node produces on its own schedule,
  with some probability per tick. Emissions are the raw material of passive
  discovery.
- **Ping**: an active probe emitted by the observer at a chosen power level.
- **Echo**: a node's response to a ping it received, carrying enough
  information for the observer to estimate the node's position.
- **Thermocline**: the boundary between the surface and deep layers. Signals
  crossing it are attenuated, may be blocked or refracted, and yield larger
  bearing/position error than same-layer signals.
- **Exposure**: the adversary's fix quality on the observer, a value in
  [0, 1]. Exposure >= 0.9 is **compromised**: in protocol terms, the
  observer's identity/location is burned.
- **Coverage**: the fraction of nodes the observer knows about.
- **Tick**: one discrete simulation step. All strategies are compared over
  the same number of ticks on the same seeded world.

## 3. Model overview

Time is discrete. Each tick, in order:

1. Nodes may emit, each independently with the scenario's emission
   probability.
2. The observer acts according to its strategy: listen, ping, query, or stay
   silent.
3. Signals propagate under the range and thermocline rules of Section 6.
4. The observer updates its knowledge (known nodes and position estimates).
5. The adversary updates exposure from any observer emission it heard
   (Section 7); if the observer emitted nothing, exposure decays.

The world is deterministic per seed: the same seed, strategy, and parameters
MUST produce the same result. Implementations MUST NOT use global randomness
or wall-clock time inside the simulation.

### 3.1 What the observer knows

For each known node the observer holds a position estimate and the tick it
was last confirmed. Estimates from echoes are comparatively accurate;
estimates from passive bearings are bearing-only and coarse (Section 5.2).
A node once known stays known for coverage purposes, but its estimate does
not improve without new information. Implementations SHOULD report mean
position error over known nodes so that "knowing" a node badly is not
counted the same as knowing it well.

## 4. Message formats

Formats are given as field tables. In the simulation these are records, not
wire bytes; a real encoding is out of scope. Field sizes are illustrative.

### 4.1 Ping (observer -> field)

| Field        | Type    | Meaning                                             |
|--------------|---------|-----------------------------------------------------|
| `version`    | uint8   | Protocol version. This document describes version 1.|
| `type`       | uint8   | `0x01` = ping.                                      |
| `ping_id`    | uint32  | Observer-chosen nonce, unique per ping. Echoes MUST echo it back so the observer can match responses to probes and reject stale or unsolicited echoes. |
| `power`      | uint8   | Power level, 1-4 (Section 5.1). Determines effective range and how far the ping itself is heard. |
| `issued_at`  | uint32  | Tick at which the ping was emitted.                 |
| `reply_window` | uint16 | Ticks during which echoes to this ping are accepted. Echoes outside the window MUST be discarded. |

A ping carries no observer identity in this model -- and it does not need
to. The adversary does not learn who pinged from the payload; it learns
*where the ping came from* from the signal itself (Section 7). Omitting
identity from the message while broadcasting the message is the whole
problem this protocol exists to illustrate.

### 4.2 Echo (node -> observer)

| Field        | Type    | Meaning                                             |
|--------------|---------|-----------------------------------------------------|
| `version`    | uint8   | Protocol version.                                   |
| `type`       | uint8   | `0x02` = echo.                                      |
| `ping_id`    | uint32  | Copied from the ping being answered.                |
| `node_id`    | uint32  | The responding node's identifier.                   |
| `layer`      | uint8   | `0` = surface, `1` = deep. Self-reported; see echo forgery, Section 11.2. |
| `rtt_ticks`  | uint16  | Round-trip time in ticks, from which the observer derives a range estimate. |
| `bearing`    | float   | Bearing of the node as estimated by the observer from the echo's arrival. In the simulation this is computed by the model, with error (Section 6.2), not supplied by the node. |

The observer combines range (from `rtt_ticks`) and bearing into a position
estimate. Error grows with distance and is larger for cross-layer echoes.

### 4.3 Emission (node -> field, unsolicited)

| Field        | Type    | Meaning                                             |
|--------------|---------|-----------------------------------------------------|
| `version`    | uint8   | Protocol version.                                   |
| `type`       | uint8   | `0x03` = emission/beacon.                           |
| `node_id`    | uint32  | The emitting node's identifier.                     |
| `layer`      | uint8   | `0` = surface, `1` = deep.                          |
| `issued_at`  | uint32  | Tick of emission.                                   |

An emission carries no position. A passive listener learns that the node
exists, roughly which direction it is in, and (from signal strength, if
modelled) a very rough sense of distance -- a bearing-only contact. Repeated
emissions from a moving listener could triangulate; in this model the
observer's passive estimates stay coarse by design, to keep the
active/passive contrast honest rather than letting passive listening quietly
become as good as pinging.

### 4.4 What is deliberately absent

There is no authentication field, no signature, and no encryption in
version 1. That is a modelling choice, not an oversight to copy: it is what
makes ping spoofing and echo forgery (Section 11) possible in the model, and
any real descendant of this design MUST add authentication before anything
else. The simulation keeps the weakness visible so it can be studied.

## 5. Discovery modes

### 5.1 Active pinging and power levels

The observer emits a ping at one of four power levels. Higher power means
greater effective range (more echoes, more topology) and a louder ping
(heard by the adversary at greater range, larger exposure gain). The
relationship is monotone and unavoidable in this model: there is no power
level that sees far and is heard only nearby. That asymmetry -- echoes are
weak, the ping that provokes them is loud -- is the core physical intuition
the protocol is built on.

| Power | Name    | Intended use                                   |
|-------|---------|------------------------------------------------|
| 1     | whisper | Confirm nearby topology; minimal exposure gain.|
| 2     | low     | Local survey.                                  |
| 3     | standard| Field-wide survey at moderate exposure cost.   |
| 4     | full    | Maximum range; assume the adversary hears it.  |

Exact ranges are parameters of the simulation core, not constants of this
specification; implementations MUST keep the ordering (range and audibility
both strictly increasing in power) and MUST report the parameters used
alongside any published numbers.

Every node within effective range returns an echo, subject to the
thermocline rules of Section 6: a cross-layer node may not hear the ping,
or its echo may not return, or both may arrive refracted with large error.

### 5.2 Passive listening

The observer emits nothing and records emissions it can hear within passive
range, subject to thermocline attenuation. Passive discovery:

- causes **no exposure gain** -- there is nothing for the adversary to hear;
- is **slow**: coverage grows only as fast as nodes happen to emit;
- is **biased**: chatty nodes and same-layer nodes are found first; quiet
  and deep nodes may never be found within the scenario length;
- yields **bearing-only, high-error** position estimates.

Passive listening is the right default when exposure matters more than
completeness, and the wrong tool when a deadline matters more than stealth.

### 5.3 Mixed strategy

The observer listens passively and pings rarely, at low power (level 1-2),
to fill gaps passive listening cannot. Mixed is the strategy the protocol
actually recommends for most situations: passive for the bulk, an occasional
whisper for the rest, exposure kept low but not zero. The benchmark exists
largely to check whether that recommendation survives measurement.

### 5.4 Silent running

The observer emits nothing, moves slowly (in model terms: takes no action
that generates signal), and lets exposure decay (Section 7.2). It gains no
new discovery except faint passive contacts. Silent running is not a
discovery strategy; it is the recovery strategy you use after discovery has
cost you too much, or before it, when being unknown is worth more than
knowing. A strategy that never goes silent after pinging is a strategy that
accepts a permanently burned identity.

## 6. Thermocline and refraction model

### 6.1 Layers

Every node is `surface` or `deep`. The observer and adversary also occupy
layers (default: surface). The thermocline is the boundary between them.
It is modelled as a probabilistic, error-inflating interface, not a wall:

- **Same-layer** signals propagate normally: heard within range, with error
  growing with distance.
- **Cross-layer** signals are attenuated: the probability of being heard at
  a given distance is much lower, and when heard, bearing/position error is
  much larger (refraction bends the apparent direction).

### 6.2 Error model

Position-estimate error for an echo is an increasing function of distance,
multiplied by a cross-layer factor greater than 1 when the echo crosses the
thermocline. Passive bearing error follows the same shape with a larger base.
Exact coefficients are simulation parameters; implementations MUST preserve
the qualitative rules (error grows with distance; cross-layer is worse) and
MUST state parameters with results. A model in which deep nodes are found as
accurately as surface nodes from the surface is not implementing this
specification, whatever its numbers say.

### 6.3 Consequences

- A surface observer systematically under-discovers deep nodes, actively and
  passively. Depth is concealment.
- The adversary is subject to the same physics: a deep observer pinging
  across the thermocline is heard worse by a surface adversary. The
  thermocline protects whoever is on the other side of it.
- Any coverage number reported without a layer breakdown is hiding the most
  interesting part of the result. Benchmarks SHOULD report deep-node coverage
  separately where the core supports it.

## 7. Exposure accounting

### 7.1 Gaining exposure

Exposure is a value in [0, 1] representing the adversary's fix quality on
the observer. When the observer emits (ping, gossip query, registry query --
any emission the adversary can observe), exposure increases by an amount
that grows with emission power and shrinks with adversary distance. A ping
is heard at much greater range than the echoes it provokes, so "no echoes
came back" does not mean "nobody heard me".

Exposure >= 0.9 is **compromised**. Compromise is a threshold on a
continuum, chosen for reporting; 0.89 is not safe, it is merely unreported
as burned.

### 7.2 Decaying exposure

Ticks in which the observer emits nothing decay exposure toward 0 (silent
running, Section 5.4). Decay is deliberately slower than gain from a loud
ping: one full-power ping should cost many quiet ticks to undo. If decay
were fast, exposure would be a resource to spend freely and the protocol's
central tension would evaporate.

### 7.3 Accounting rules

- Implementations MUST track peak exposure as well as final exposure; a
  strategy that was compromised mid-run and later went quiet was still
  compromised.
- Exposure is per-observer, per-adversary. Multiple adversaries, colluding
  listeners, and triangulation across separated listeners (Section 11.3)
  are attacks on the model, not part of the base accounting.
- Passive listening and silent running MUST NOT increase exposure.

## 8. Strategies under comparison

| Strategy  | Emits?            | Discovery speed | Accuracy | Exposure | Bias / failure mode              |
|-----------|-------------------|-----------------|----------|----------|----------------------------------|
| `active`  | Pings regularly   | Fast            | Good     | High     | Announces observer to adversary  |
| `passive` | Never             | Slow            | Poor (bearing-only) | None | Misses quiet/deep nodes |
| `mixed`   | Rare low pings    | Moderate        | Moderate | Low      | Still occasionally audible       |
| `silent`  | Never             | ~None           | --       | Decays   | Learns almost nothing            |
| `gossip`  | Queries to peers  | Fast            | Moderate, stale | Moderate | Visible to participants; stale entries |
| `registry`| One central query | Instant         | Complete, accurate | High (to the registry/watcher) | Single point of failure and surveillance |

All six run on the same seeded world for the same number of ticks, so
differences are attributable to strategy, not luck of placement.

## 9. Baselines: gossip and registry

### 9.1 Gossip

Nodes share peer lists; the observer asks a few known nodes and merges their
lists. Discovery is fast and needs no loud broadcast. The costs are
structural: queries are visible to the participants asked (and to the
adversary, if it is or has compromised a participant), and peer lists go
stale -- entries point at nodes that have moved, left, or never existed.
Gossip's exposure is social rather than acoustic: you are known to exactly
the people you asked, which is either reassuring or damning depending on who
they are.

### 9.2 Registry

A central directory answers a query with the complete, accurate node list,
instantly. On pure discovery metrics the registry wins and it is not close.
Its cost is total and concentrated: the registry -- and anyone watching,
compromising, or compelling it -- knows exactly who asked, when, and (from
query patterns) what they were looking for. It is also a single point of
failure: no registry, no discovery. The registry is in the benchmark to keep
everyone honest about how much performance the sonar strategies give up, and
what they get in return is not performance at all.

### 9.3 Expected outcome, stated in advance

So the benchmark cannot be retrofitted to a story: we expect registry to win
coverage and accuracy outright; gossip to be fast but stale and socially
exposed; active to discover well and pay heavily in exposure; passive to be
stealthy, slow, and biased; mixed to be the best sonar compromise; silent to
learn almost nothing and be safest. If the numbers disagree, the numbers
win and this section gets corrected, not the other way round.

## 10. Metrics

For each strategy x scenario x seed, implementations report:

- **coverage**: fraction of nodes known at end of run, in [0, 1];
- **mean position error** over known nodes (field units; lower is better);
- **ticks to 50% / 90% coverage** (`t50`, `t90`): first tick at which
  coverage reached the threshold, or null if never reached. Averages over
  seeds MUST state how many seeds reached the threshold; averaging only the
  successes without saying so is a reporting bug;
- **peak and final exposure**, in [0, 1];
- **compromised**: whether peak exposure reached 0.9;
- **messages/pings sent** by the observer.

Benchmarks aggregate over at least 5 seeds per cell and report
compromised *rate* across seeds, not a single seed's verdict.

## 11. Attacks

### 11.1 Ping spoofing

An attacker emits pings that appear to come from elsewhere (or from the
observer). Nodes echo to the spoofed origin, wasting effort and revealing
themselves to whoever collects the echoes; or the adversary attributes the
ping to the observer and the observer's exposure rises for a signal it never
sent. Defences (out of scope for v1, required for any real system):
authenticated pings, and observers treating unsolicited echo storms as
evidence of spoofing rather than topology.

### 11.2 Echo forgery

A node (or an attacker impersonating many) returns forged echoes: invented
nodes, false positions, a fabricated deep layer, a phantom fleet. Because
echoes are unauthenticated in v1 and `layer` is self-reported, the observer
cannot distinguish a crowded field from a liar. Cross-checks available in
the model: echo timing consistency with claimed range, agreement between
active echoes and passive emissions, and suspicion of topologies that are
too convenient. None are implemented in the base simulation; forgery is
documented here so its absence from the numbers is explicit.

### 11.3 Adversary triangulation

The base model has one adversary gaining a bearing fix. Two or more
colluding listeners at separated positions turn bearings into a position,
and repeated pings from a moving observer turn positions into a track.
Exposure accounting (Section 7) understates this: it models fix *quality*
from one listener, not geometric certainty from several. Any deployment
that assumes a single listener is assuming the adversary is polite.

### 11.4 Decoy pings

The mirror attack, usable by the observer: emit pings from decoy positions
(or induce others to ping) so the adversary's fix converges on somewhere the
observer is not. Decoys convert exposure from a liability into a deception
channel, at the cost of more total emission and of endangering whoever is
near the decoy. The base simulation does not implement decoys; they are
listed because "just ping from somewhere else" is everyone's first idea and
it deserves a named entry with its costs attached.

### 11.5 Passive fingerprinting

Even silent-ish behaviour leaks: emission timing, ping cadence, power-level
choices, and which nodes a gossip querier asks first are all identifying
patterns. The model does not capture fingerprinting; a real adversary would
use it. Stealth in this simulation means "low exposure", not "unidentifiable".

## 12. Security considerations

The whole document is a security consideration; this section collects the
load-bearing ones.

- **Discovery is disclosure.** Every active mechanism in this protocol tells
  someone something about the discoverer. Choose who, and how much, on
  purpose.
- **Unauthenticated by design (v1).** Spoofing and forgery (Sections 11.1,
  11.2) are unmitigated in the model. Do not build on v1 formats for
  anything real without authentication.
- **The registry concentrates risk.** Completeness and accuracy are bought
  with a single surveillance and failure point (Section 9.2).
- **Gossip exposure is social.** Participants learn who asked; a compromised
  participant is an adversary with a guest list (Section 9.1).
- **Thresholds are reporting conveniences.** Exposure 0.89 vs 0.91 is not
  the difference between safe and burned in any real sense (Section 7.1).
- **One adversary is a modelling convenience.** Triangulation and collusion
  (Section 11.3) make real exposure worse than the accounting shows.

## 13. Honest limits

- **It is a toy.** Two dimensions, two layers, one observer, one adversary,
  discrete ticks, probabilistic thermocline. Real media -- acoustic, radio,
  network -- are none of these things. The model teaches the shape of the
  trade-off; it does not predict any real system's numbers.
- **The thermocline is a metaphor with parameters.** Cross-layer attenuation
  and refraction here are chosen coefficients, not physics. Different
  coefficients change how hidden "deep" is; conclusions that depend on the
  exact coefficient are conclusions about the coefficient.
- **Baselines probably win.** Registry and gossip are expected to beat sonar
  strategies on coverage, speed, and accuracy (Section 9.3). Sonar's claim
  is only about controlling disclosure, and even there passive/mixed are
  slow and biased. If the benchmark shows sonar losing everywhere including
  exposure-adjusted terms, that is the result and it will be reported as such.
- **No mobility model worth the name, no churn, no authentication, no
  encryption, no collusion, no fingerprinting** in the base simulation.
  Each absence flatters some strategy; Section 11 names the direction.
- **Numbers are model outputs.** Benchmark results in this repository are
  generated by running the simulation core and are labelled as simulation
  results wherever they appear. They MUST NOT be quoted as measurements of
  any real protocol, network, or physical system.

## 14. IANA considerations

None. This document requests no registries, code points, or assignments,
because it is not an IETF document (see the notice at the top). The type
values in Section 4 are local to this simulation.

## 15. References

Informative, conceptual only:

- RFC 2119 / RFC 8174 -- requirements-language convention borrowed in
  Section 1.1. (Real RFCs; this document is not one.)
- The general concepts of active vs passive sonar, thermocline refraction,
  and silent running, as popularly understood. No specific source is
  normative for the model; the simulation core in this repository is the
  definition of the model's behaviour, and `CONTRACT.md` is the binding
  agreement between its parts.

## Appendix A. Strategy selection guidance

- Need the full picture now and do not care who knows you asked: registry,
  if you trust it; active at full power if you do not.
- Need a good picture and care somewhat: mixed.
- Need to not be found, knowledge optional: passive, then silent.
- Already compromised: silent until exposure decays; discovery can wait.
- Asked a peer instead: gossip -- and remember they now know you asked.

## Appendix B. Document history

- v1 (December 2026): initial informal specification, written alongside the
  simulation core, benchmark, and demo in this repository.
