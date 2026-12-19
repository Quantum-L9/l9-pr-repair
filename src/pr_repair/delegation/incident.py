"""Read an independently approved diagnosis for a specific live request.

Consumes ``l9.incident-review/v1``, owned by Quantum-L9/l9-ci-debt-intelligence
(ADR-INTEL-034) and copied byte-identically into ``schemas/`` (PROVENANCE.json).
pr-repair never owns or edits that contract (ADR-003).
"""

import hashlib
import hmac
import re
from datetime import datetime, timedelta
from typing import Any

from jsonschema.exceptions import ValidationError

from .proposer import ProposalRefused, ProposedOperation, _digest, _parse_time, _validator, propose

REVIEW_CONTRACT = "l9.incident-review/v1"
CANDIDATE_CONTRACT = "l9.incident-candidate/v1"
OBSERVATION_CONTRACT = "l9.incident-observation/v1"
REVIEW_SCHEMA = "incident-review.schema.json"


def diagnosis_reference(
    request: dict[str, Any],
    review: dict[str, Any],
    *,
    diagnosis: bytes,
    trusted_review_sha256: str,
    now: datetime,
) -> str:
    """Pin must come from the active trusted review register, never the candidate."""
    _validator("pr-repair-request.schema.json").validate(request)
    try:
        _validator(REVIEW_SCHEMA).validate(review)
    except ValidationError as error:
        raise ProposalRefused(f"review violates {REVIEW_CONTRACT}: {error.message}") from error
    if not hmac.compare_digest(_digest(review), trusted_review_sha256):
        raise ProposalRefused("untrusted review")
    created, expires = _parse_time(review["issued_at"]), _parse_time(review["expires_at"])
    if not (
        review["schema_version"] == REVIEW_CONTRACT
        and review["decision"] == "confirmed"
        and created <= now < expires <= created + timedelta(hours=1)
        and _parse_time(request["created_at"]) <= created
        and now < _parse_time(request["expires_at"])
        and not request["limitations"]
        and request["constraints"]["validation_required"] is True
        and request["constraints"]["protected_paths_enforced"] is True
        and request["constraints"]["remote_authority_granted"] is False
    ):
        raise ProposalRefused("inactive review or unsafe request")
    group = review["candidate"]
    members = group["members"]
    if (
        group["schema_version"] != CANDIDATE_CONTRACT
        or len(members) < 2
        or not re.fullmatch("[a-f0-9]{64}", group["symptom"])
        or len({m["repo"] for m in members}) != len(members)
        or len({m["request"] for m in members}) != len(members)
        or len({m["evidence"] for m in members}) != len(members)
        or any(
            _parse_time(m["expires"]) < expires
            or m["schema_version"] != OBSERVATION_CONTRACT
            or m["symptom"] != group["symptom"]
            or not re.fullmatch("repository_[a-f0-9]{64}", m["repo"])
            or not all(
                re.fullmatch("[a-f0-9]{64}", m[k]) for k in ("request", "snapshot", "evidence")
            )
            for m in members
        )
    ):
        raise ProposalRefused("invalid group")
    targets = [
        m
        for m in members
        if m["request"] == _digest(request)
        and m["repo"] == request["repository_pseudonym"]
        and m["snapshot"] == request["repository_context"]["snapshot_id_hash"]
    ]
    if len(targets) != 1 or not re.fullmatch("[a-f0-9]{64}", review["diagnosis_sha256"]):
        raise ProposalRefused("request not covered")
    if not diagnosis or not hmac.compare_digest(
        hashlib.sha256(diagnosis).hexdigest(), review["diagnosis_sha256"]
    ):
        raise ProposalRefused("diagnosis bytes do not match review")
    return f"Reviewed diagnosis sha256={review['diagnosis_sha256']} local evidence={targets[0]['evidence']}"


def propose_with_diagnosis(
    request: dict[str, Any],
    review: dict[str, Any],
    *,
    diagnosis: bytes,
    trusted_review_sha256: str,
    now: datetime,
    callback_key: bytes,
    rationale: str,
    operations: tuple[ProposedOperation, ...] = (),
    remediation_class: str | None = None,
    requested_validation_classes: tuple[str, ...] = (),
    limitations: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Sign a local proposal citing a reviewed incident. No operation comes from the review."""
    reference = diagnosis_reference(
        request, review, diagnosis=diagnosis, trusted_review_sha256=trusted_review_sha256, now=now
    )
    if not rationale.strip():
        raise ProposalRefused("a local rationale is required")
    return propose(
        request,
        callback_key=callback_key,
        now=now,
        rationale=rationale + " " + reference,
        operations=operations,
        remediation_class=remediation_class,
        requested_validation_classes=requested_validation_classes,
        limitations=limitations,
    )
