"""Strategy simulation for the Sonar Protocol.

Simulation only. :func:`run_scenario` runs one discovery strategy against
one seeded :class:`~sonar.core.World` and returns plain metrics. The same
seed gives every strategy the same world and the same emission schedule,
so differences in the metrics are differences in strategy, not luck.

Strategies:

- ``active``   -- ping on an interval at ``power`` (default 1.0) and also
  listen passively between pings. Fast, accurate, loud: exposure climbs
  toward compromised, especially with a close adversary.
- ``passive``  -- listen only. Zero exposure gain; slow, chatty/surface
  biased, bearing-only error.
- ``mixed``    -- passive plus a rare low-power ping. Most of passive's
  stealth, some of active's reach.
- ``silent``   -- emit nothing, move slowly: exposure decays fastest and
  only faint passive contacts arrive.
- ``gossip``   -- ask a few known nodes for peer lists. Partial and stale
  (entries carry old positions, some are dead), and the queries are
  visible, so exposure rises moderately.
- ``registry`` -- query the central directory once. Complete and accurate
  immediately, but the registry -- and anyone watching it -- knows exactly
  who asked: exposure jumps to compromised and stays high.
"""

from __future__ import annotations

import math
import random

from .core import (COMPROMISED_THRESHOLD, DEEP, EXPOSURE_DECAY,
                   SILENT_EXPOSURE_DECAY, SURFACE, World, echo_error,
                   echo_probability, exposure_gain, hearing_probability,
                   passive_error)

STRATEGIES = ("active", "passive", "mixed", "silent", "gossip", "registry")

# Strategy tuning. These constants are the model; the tests pin the
# qualitative trade-offs they produce, not the exact numbers.
_ACTIVE_PING_INTERVAL = 20
_MIXED_PING_INTERVAL = 50
_MIXED_POWER = 0.4
_GOSSIP_INTERVAL = 50
_GOSSIP_ASK = 3          # nodes asked per gossip round
_GOSSIP_SHARE = 4        # peer entries each asked node shares
_GOSSIP_STALE_DROP = 0.10   # fraction of entries that are dead/stale-gone
_GOSSIP_EXPOSURE = 0.05     # per round: queries are visible to participants
_REGISTRY_EXPOSURE = 0.92   # the registry knows exactly who asked
_REGISTRY_FLOOR = 0.85      # ...and that knowledge does not decay away
_REGISTRY_ERROR = 0.3


def run_scenario(strategy: str, seed, ticks: int = 200, **kw) -> dict:
    """Run ``strategy`` on the world seeded by ``seed`` for ``ticks`` ticks.

    Keyword arguments: ``power`` (active ping power, default 1.0),
    ``ping_interval``, ``n_nodes``, ``size``, ``deep_fraction``,
    ``observer_layer``, ``adversary_close``, ``adversary_distance``,
    ``emission_rate`` (multiplier on node chattiness, default 1.0) and
    ``initial_exposure`` (default 0.0; useful for silent-running decay).

    Returns a JSON-serialisable dict with ``coverage``, ``mean_error``
    (``None`` if nothing is known), ``t50``/``t90`` (first tick coverage
    reached 50%/90%, else ``None``), ``peak_exposure``,
    ``final_exposure``, ``compromised``, ``messages`` (pings/queries the
    observer sent), plus ``strategy``, ``seed``, ``ticks``, ``known``,
    ``n_nodes``, ``surface_coverage`` and ``deep_coverage``.
    """
    if strategy not in STRATEGIES:
        raise ValueError(
            "unknown strategy %r; expected one of %s"
            % (strategy, ", ".join(STRATEGIES)))
    if ticks < 0:
        raise ValueError("ticks must be >= 0")

    power = kw.pop("power", 1.0)
    ping_interval = kw.pop("ping_interval", None)
    emission_rate = kw.pop("emission_rate", 1.0)
    initial_exposure = kw.pop("initial_exposure", 0.0)
    world_kwargs = {}
    for key in ("n_nodes", "size", "thermocline_depth", "deep_fraction",
                "observer_layer", "adversary_close", "adversary_distance"):
        if key in kw:
            world_kwargs[key] = kw.pop(key)
    if kw:
        raise TypeError("unexpected keyword arguments: %s"
                        % ", ".join(sorted(kw)))
    if not 0.0 <= initial_exposure <= 1.0:
        raise ValueError("initial_exposure must be in [0, 1]")

    world = World(seed, **world_kwargs)
    # Independent RNG streams: emissions are identical across strategies
    # for a given seed; measurement noise is strategy-local.
    emit_rng = random.Random(World._stream_seed(seed, 2))
    measure_rng = random.Random(World._stream_seed(seed, 3))

    # node id -> [estimated x, estimated y, best error scale seen]
    estimates = {}
    exposure = float(initial_exposure)
    peak_exposure = exposure
    exposure_floor = 0.0
    messages = 0
    t50 = None
    t90 = None

    def record(node, error_scale, weight=1.0):
        """Store/blend a position estimate for ``node``."""
        angle = measure_rng.uniform(0.0, 2.0 * math.pi)
        magnitude = abs(measure_rng.gauss(0.0, error_scale))
        est_x = node.x + magnitude * math.cos(angle)
        est_y = node.y + magnitude * math.sin(angle)
        existing = estimates.get(node.id)
        if existing is None or error_scale < existing[2]:
            estimates[node.id] = [est_x, est_y, error_scale]
        else:
            blend = 0.3 * weight
            existing[0] += blend * (est_x - existing[0])
            existing[1] += blend * (est_y - existing[1])

    def coverage():
        return len(estimates) / len(world.nodes)

    def ping(ping_power):
        nonlocal exposure, messages
        messages += 1
        exposure = min(1.0, exposure + exposure_gain(
            ping_power, world.adversary_distance))
        for node in world.nodes:
            distance = world.distance_to_observer(node)
            cross = world.cross_layer(node)
            if measure_rng.random() < echo_probability(
                    distance, ping_power, cross):
                record(node, echo_error(distance, cross))

    def listen(faint=False):
        for node in world.nodes:
            if emit_rng.random() >= node.emit_prob * emission_rate:
                continue
            distance = world.distance_to_observer(node)
            cross = world.cross_layer(node)
            if measure_rng.random() < hearing_probability(
                    distance, cross, faint=faint):
                record(node, passive_error(distance, cross))

    def gossip_round():
        nonlocal exposure, messages
        # Bootstrap from the nearest nodes if we know nobody yet; after
        # that, ask nodes we already know. Queries are visible.
        if estimates:
            known_ids = sorted(estimates)
            measure_rng.shuffle(known_ids)
            ask_ids = known_ids[:_GOSSIP_ASK]
        else:
            nearest = sorted(world.nodes,
                             key=world.distance_to_observer)
            ask_ids = [node.id for node in nearest[:_GOSSIP_ASK]]
            for node_id in ask_ids:
                node = world.node(node_id)
                record(node, passive_error(
                    world.distance_to_observer(node),
                    world.cross_layer(node)))
        exposure = min(1.0, exposure + _GOSSIP_EXPOSURE)
        for node_id in ask_ids:
            messages += 1
            peers = list(world.node(node_id).peers)
            measure_rng.shuffle(peers)
            for peer_id in peers[:_GOSSIP_SHARE]:
                if measure_rng.random() < _GOSSIP_STALE_DROP:
                    continue  # stale entry: node gone / list outdated
                # Stale positions: peer lists carry where a node was,
                # not where it is. Error is several field units.
                record(world.node(peer_id),
                       3.0 + measure_rng.uniform(0.0, 7.0), weight=0.5)

    def registry_query():
        nonlocal exposure, exposure_floor, messages
        messages += 1
        exposure = max(exposure, _REGISTRY_EXPOSURE)
        exposure_floor = _REGISTRY_FLOOR
        for node in world.nodes:
            record(node, _REGISTRY_ERROR)

    if ping_interval is None:
        ping_interval = (_MIXED_PING_INTERVAL if strategy == "mixed"
                         else _ACTIVE_PING_INTERVAL)
    if ping_interval <= 0:
        raise ValueError("ping_interval must be positive")

    for tick in range(1, ticks + 1):
        decay = (SILENT_EXPOSURE_DECAY if strategy == "silent"
                 else EXPOSURE_DECAY)
        exposure = max(exposure_floor, exposure * decay)

        if strategy == "active":
            if tick == 1 or tick % ping_interval == 0:
                ping(power)
            listen()
        elif strategy == "passive":
            listen()
        elif strategy == "mixed":
            if tick == 1 or tick % ping_interval == 0:
                ping(_MIXED_POWER)
            listen()
        elif strategy == "silent":
            listen(faint=True)
        elif strategy == "gossip":
            if tick == 1 or tick % _GOSSIP_INTERVAL == 0:
                gossip_round()
            listen()
        elif strategy == "registry":
            if tick == 1:
                registry_query()

        peak_exposure = max(peak_exposure, exposure)
        current = coverage()
        if t50 is None and current >= 0.5:
            t50 = tick
        if t90 is None and current >= 0.9:
            t90 = tick

    if estimates:
        errors = []
        for node_id, (est_x, est_y, _scale) in estimates.items():
            node = world.node(node_id)
            errors.append(math.hypot(est_x - node.x, est_y - node.y))
        mean_error = sum(errors) / len(errors)
    else:
        mean_error = None

    def layer_coverage(layer):
        layer_nodes = [n for n in world.nodes if n.layer == layer]
        if not layer_nodes:
            return None
        known = sum(1 for n in layer_nodes if n.id in estimates)
        return known / len(layer_nodes)

    return {
        "strategy": strategy,
        "seed": seed,
        "ticks": ticks,
        "coverage": coverage(),
        "mean_error": mean_error,
        "t50": t50,
        "t90": t90,
        "peak_exposure": peak_exposure,
        "final_exposure": exposure,
        "compromised": peak_exposure >= COMPROMISED_THRESHOLD,
        "messages": messages,
        "known": len(estimates),
        "n_nodes": len(world.nodes),
        "surface_coverage": layer_coverage(SURFACE),
        "deep_coverage": layer_coverage(DEEP),
    }
