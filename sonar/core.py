"""Core model for the Sonar Protocol simulation.

Simulation only. A 2-D field of nodes split by a thermocline into a
``surface`` layer and a ``deep`` layer, one observer (us) and one adversary
listener. Everything is seeded and deterministic: no global random state,
no wall clock.

The trade-off the model encodes:

- Active pinging reveals topology fast and accurately, but the ping is
  loud -- the adversary hears it far beyond echo range and gains a fix
  on the observer (exposure).
- Passive listening costs no exposure, but discovery is slow, biased
  toward chatty surface nodes, and positions are bearing-only estimates
  with large error. Silent and deep nodes stay hidden.
- The thermocline refracts/blocks cross-layer signals: hearing and echo
  range shrink, detection probability drops, position error grows.
- Silent running emits nothing; exposure decays; only faint passive
  contacts arrive.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

SURFACE = "surface"
DEEP = "deep"
LAYERS = (SURFACE, DEEP)

#: Exposure at or above this counts as compromised (firing-quality fix).
COMPROMISED_THRESHOLD = 0.9

#: How far passive emissions can be heard, same layer, in field units.
PASSIVE_RANGE = 48.0
#: Cross-layer passive range multiplier (thermocline attenuation).
CROSS_LAYER_RANGE_FACTOR = 0.55
#: Cross-layer active echo range multiplier.
CROSS_LAYER_ECHO_FACTOR = 0.6

#: Per-tick multiplicative exposure decay while not pinging.
EXPOSURE_DECAY = 0.997
#: Silent running decays exposure faster (slow movement, no emissions).
SILENT_EXPOSURE_DECAY = 0.985


def ping_range(power: float) -> float:
    """Effective same-layer echo range for a ping of the given power.

    Power is a dimensionless level: ~0.45 is a low-power ping, 1.0 is
    standard, 1.5+ is a loud sweep. Range grows sub-linearly so doubling
    power never doubles reach -- but exposure (see :func:`exposure_gain`)
    grows super-linearly. That asymmetry is the protocol's core tension.
    """
    if power <= 0:
        raise ValueError("ping power must be positive")
    return 30.0 + 50.0 * math.sqrt(power)


def exposure_gain(power: float, adversary_distance: float) -> float:
    """Exposure the adversary gains from hearing one ping.

    The ping is audible to the adversary at far greater range than echoes
    return from. Gain grows super-linearly with power and falls off with
    adversary distance, but never to zero while the ping is audible.
    """
    if power <= 0:
        raise ValueError("ping power must be positive")
    audible_range = 170.0 * power
    if adversary_distance >= audible_range:
        return 0.0
    closeness = 1.2 - adversary_distance / audible_range
    return 0.11 * (power ** 1.5) * max(0.15, min(1.0, closeness))


def echo_error(distance: float, cross_layer: bool = False) -> float:
    """Expected position-error scale of an active echo, in field units.

    Grows with distance; cross-layer refraction adds a fixed penalty.
    """
    error = 0.5 + 0.04 * distance
    if cross_layer:
        error += 3.5
    return error


def passive_error(distance: float, cross_layer: bool = False) -> float:
    """Expected position-error scale of a passive bearing-only estimate.

    Much larger than an echo at the same distance: hearing a beacon gives
    a bearing, not a range.
    """
    error = 6.0 + 0.25 * distance
    if cross_layer:
        error += 8.0
    return error


def hearing_probability(distance: float, cross_layer: bool = False,
                        faint: bool = False) -> float:
    """Probability a passive emission at ``distance`` is heard.

    Zero beyond effective range; the thermocline shrinks that range for
    cross-layer emissions, and silent running (``faint``) halves it.
    """
    effective = PASSIVE_RANGE
    if cross_layer:
        effective *= CROSS_LAYER_RANGE_FACTOR
    if faint:
        effective *= 0.5
    if distance >= effective:
        return 0.0
    probability = 0.05 + 0.85 * (1.0 - distance / effective)
    if faint:
        probability *= 0.5
    return probability


def echo_probability(distance: float, power: float,
                     cross_layer: bool = False) -> float:
    """Probability an active ping returns a usable echo from a node."""
    effective = ping_range(power)
    if cross_layer:
        effective *= CROSS_LAYER_ECHO_FACTOR
    if distance >= effective:
        return 0.0
    fraction = distance / effective
    if cross_layer:
        return 0.60 - 0.30 * fraction
    return 0.97 - 0.35 * fraction


@dataclass(frozen=True)
class Node:
    """One node in the field."""

    id: int
    x: float
    y: float
    layer: str
    depth: float
    #: Per-tick probability of emitting a beacon/traffic burst.
    emit_prob: float
    #: Peer ids this node would share in a gossip exchange.
    peers: tuple = field(default_factory=tuple)


@dataclass(frozen=True)
class Actor:
    """The observer or the adversary."""

    x: float
    y: float
    layer: str = SURFACE


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class World:
    """A seeded, deterministic field of nodes plus observer/adversary.

    The same seed always produces the same world, so strategies can be
    compared on identical ground truth.
    """

    def __init__(self, seed, n_nodes: int = 60, size: float = 100.0,
                 thermocline_depth: float = 30.0,
                 deep_fraction: float = 0.4,
                 observer_layer: str = SURFACE,
                 adversary_close: bool = False,
                 adversary_distance=None):
        if n_nodes <= 0:
            raise ValueError("n_nodes must be positive")
        if size <= 0:
            raise ValueError("size must be positive")
        if not 0.0 <= deep_fraction <= 1.0:
            raise ValueError("deep_fraction must be in [0, 1]")
        if observer_layer not in LAYERS:
            raise ValueError("observer_layer must be 'surface' or 'deep'")

        self.seed = seed
        self.size = float(size)
        self.thermocline_depth = float(thermocline_depth)
        rng = random.Random(self._stream_seed(seed, 1))

        # Observer near the centre of the field.
        ox = self.size * rng.uniform(0.4, 0.6)
        oy = self.size * rng.uniform(0.4, 0.6)
        self.observer = Actor(ox, oy, observer_layer)

        # Adversary at a seeded bearing; distance is scenario-controlled.
        if adversary_distance is None:
            adversary_distance = 22.0 if adversary_close else 55.0
        angle = rng.uniform(0.0, 2.0 * math.pi)
        ax = _clamp(ox + adversary_distance * math.cos(angle), 0.0, self.size)
        ay = _clamp(oy + adversary_distance * math.sin(angle), 0.0, self.size)
        self.adversary = Actor(ax, ay, SURFACE)

        raw = []
        for node_id in range(n_nodes):
            x = rng.uniform(0.0, self.size)
            y = rng.uniform(0.0, self.size)
            if rng.random() < deep_fraction:
                layer = DEEP
                depth = rng.uniform(self.thermocline_depth + 5.0,
                                    self.thermocline_depth + 50.0)
            else:
                layer = SURFACE
                depth = rng.uniform(0.0, self.thermocline_depth)
            # Chattiness is skewed: ~20% of nodes are near-silent, the
            # rest beacon at varying rates. Passive discovery is biased
            # toward the chatty ones -- that bias is the point.
            if rng.random() < 0.2:
                emit_prob = rng.uniform(0.001, 0.005)
            else:
                emit_prob = rng.uniform(0.01, 0.08)
            raw.append([node_id, x, y, layer, depth, emit_prob])

        # Peer lists for gossip: mostly nearby nodes, a few random ones.
        # Each node only knows a subset of the field, so gossip discovery
        # is inherently partial.
        nodes = []
        for node_id, x, y, layer, depth, emit_prob in raw:
            peers = []
            for other_id, ox2, oy2, _layer, _depth, _emit in raw:
                if other_id == node_id:
                    continue
                dist = math.hypot(x - ox2, y - oy2)
                if dist <= 45.0 and rng.random() < 0.7:
                    peers.append(other_id)
            for _ in range(5):
                candidate = rng.randrange(n_nodes)
                if candidate != node_id and candidate not in peers:
                    peers.append(candidate)
            nodes.append(Node(node_id, x, y, layer, depth, emit_prob,
                              tuple(peers)))
        self.nodes = tuple(nodes)
        self._by_id = {node.id: node for node in self.nodes}

    @staticmethod
    def _stream_seed(seed, stream: int) -> int:
        """Derive an independent integer seed per RNG stream."""
        return (int(seed) * 1000003 + stream * 9176) % (2 ** 63)

    def node(self, node_id: int) -> Node:
        return self._by_id[node_id]

    def distance_to_observer(self, node: Node) -> float:
        return math.hypot(node.x - self.observer.x,
                          node.y - self.observer.y)

    @property
    def adversary_distance(self) -> float:
        return math.hypot(self.adversary.x - self.observer.x,
                          self.adversary.y - self.observer.y)

    def cross_layer(self, node: Node) -> bool:
        """True when the thermocline sits between observer and node."""
        return node.layer != self.observer.layer
