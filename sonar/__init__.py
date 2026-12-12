"""Sonar Protocol -- discovery by ping and echo (simulation only).

Active sonar reveals topology but announces you; passive listening stays
stealthy; thermoclines refract signals; silent running trades knowledge
for safety. See CONTRACT.md and SPEC.md.
"""

from .core import (COMPROMISED_THRESHOLD, DEEP, SURFACE, Actor, Node,
                   World, echo_error, echo_probability, exposure_gain,
                   hearing_probability, passive_error, ping_range)
from .sim import STRATEGIES, run_scenario

__all__ = [
    "COMPROMISED_THRESHOLD",
    "DEEP",
    "SURFACE",
    "Actor",
    "Node",
    "World",
    "echo_error",
    "echo_probability",
    "exposure_gain",
    "hearing_probability",
    "passive_error",
    "ping_range",
    "STRATEGIES",
    "run_scenario",
]
