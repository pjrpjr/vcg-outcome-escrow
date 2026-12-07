"""Zero-dependency exact-rational VCG clearing, outcome auction, black-box verifier, and conservation escrow."""

from __future__ import annotations

from vcg_escrow.core import (
    ConservationEscrow,
    ConservationViolationError,
    DeliverableVerificationError,
    clear_outcome_auction,
    clear_position_vcg,
    clear_vcg_inbox,
    to_exact_fraction,
    verify_deliverable_blackbox,
    verify_dsic,
)

__version__ = "1.1.0"

__all__ = [
    "__version__",
    "ConservationEscrow",
    "ConservationViolationError",
    "DeliverableVerificationError",
    "clear_outcome_auction",
    "clear_position_vcg",
    "clear_vcg_inbox",
    "to_exact_fraction",
    "verify_deliverable_blackbox",
    "verify_dsic",
]
