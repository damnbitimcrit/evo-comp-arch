"""Plan templates the default policy selects from, by what the registry's
descriptors offer. Each strategy only proposes transitions to the mechanism."""
from .direct import DirectStrategy

STRATEGIES = [DirectStrategy]

__all__ = ["DirectStrategy", "STRATEGIES"]
