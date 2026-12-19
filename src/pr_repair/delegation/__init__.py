"""Bounded proposer for the debt resolver's delegation protocol (ADR-002).

This package answers an ``l9.pr-repair-request/v1`` with an
``l9.pr-repair-proposal/v1`` and concludes nothing: it writes no file, pushes no
branch, reruns no job and verifies no fix. The resolver owns both contracts and
re-verifies every proposal before anything is applied (resolver
ADR-RESOLVER-025..030).
"""

from __future__ import annotations

from .incident import diagnosis_reference, propose_with_diagnosis
from .proposer import (
    PROPOSAL_CONTRACT,
    REQUEST_CONTRACT,
    REQUIRED_VALIDATION_CLASSES,
    ProposalRefused,
    ProposedOperation,
    propose,
)

__all__ = [
    "PROPOSAL_CONTRACT",
    "REQUEST_CONTRACT",
    "REQUIRED_VALIDATION_CLASSES",
    "ProposalRefused",
    "ProposedOperation",
    "diagnosis_reference",
    "propose",
    "propose_with_diagnosis",
]
