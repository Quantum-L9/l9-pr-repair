"""Answer one resolver request with one signed proposal, and nothing else.

The proposer is deliberately small. It validates the request against the
resolver's own schema, enforces the request's constraints locally (fail closed),
and signs the proposal the way the resolver verifies it: HMAC-SHA256 over the
unsigned document as sorted-key compact JSON. Lists the resolver sorts when it
loads a proposal are emitted sorted, so the signed bytes survive its re-parse.

Every operation must cite evidence the request states
(``classification.evidence_id_hashes``): the resolver accepts no other. One
limit is not checked here, because it cannot be. ``maximum_changed_lines``
counts lines against the original text, which a request never carries, so the
resolver counts them when it accepts the proposal.

Without operations it answers ``unsupported``, which the protocol defines as a
complete, honest answer. It never reads a repository, generates a patch, writes
a file, pushes, reruns or verifies.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

REQUEST_CONTRACT = "l9.pr-repair-request/v2"
PROPOSAL_CONTRACT = "l9.pr-repair-proposal/v1"
REQUIRED_VALIDATION_CLASSES = frozenset(
    {"original_failure", "targeted_test", "affected_contract", "graph_delta"}
)
_SCHEMAS = Path(__file__).resolve().parent / "schemas"
_MINIMUM_KEY_BYTES = 32


class ProposalRefused(ValueError):
    """The request cannot be answered within its own constraints."""


@dataclass(frozen=True)
class ProposedOperation:
    """One bounded replacement, addressed only by the request's path token."""

    path_token: str
    expected_file_sha256: str
    expected_text_sha256: str
    replacement_text: str
    evidence_id_hashes: tuple[str, ...]
    justification: str

    def as_dict(self) -> dict[str, Any]:
        replacement_sha256 = hashlib.sha256(self.replacement_text.encode("utf-8")).hexdigest()
        body = {
            "path_token": self.path_token,
            "expected_file_sha256": self.expected_file_sha256,
            "expected_text_sha256": self.expected_text_sha256,
            "replacement_sha256": replacement_sha256,
            "evidence_id_hashes": sorted(set(self.evidence_id_hashes)),
            "justification": self.justification,
        }
        return {
            "operation_id": "pr_operation_" + _digest(body),
            **body,
            "replacement_text": self.replacement_text,
        }


def propose(
    request: Mapping[str, Any],
    *,
    callback_key: bytes,
    now: datetime,
    remediation_class: str | None = None,
    operations: Sequence[ProposedOperation] = (),
    requested_validation_classes: Sequence[str] = (),
    rationale: str,
    limitations: Sequence[str] = (),
) -> dict[str, Any]:
    """Return a signed ``l9.pr-repair-proposal/v1`` answering ``request``."""
    if len(callback_key) < _MINIMUM_KEY_BYTES:
        raise ValueError("callback key must be at least 32 bytes")
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    _validator("pr-repair-request.schema.json").validate(dict(request))
    if _parse_time(request["expires_at"]) <= now:
        raise ProposalRefused("request has expired")

    rendered = [operation.as_dict() for operation in operations]
    if rendered:
        status = "proposed"
        _enforce_constraints(
            request, remediation_class, rendered, set(requested_validation_classes)
        )
    else:
        status = "unsupported"
        if remediation_class is not None:
            raise ProposalRefused("an unsupported proposal carries no remediation class")

    unsigned: dict[str, Any] = {
        "schema_version": PROPOSAL_CONTRACT,
        "request_id": request["request_id"],
        "failure_fingerprint": request["failure_fingerprint"],
        "snapshot_id_hash": request["repository_context"]["snapshot_id_hash"],
        "status": status,
        "remediation_class": remediation_class,
        "operations": rendered,
        "requested_validation_classes": sorted(set(requested_validation_classes)),
        "rationale": rationale,
        "limitations": sorted(set(limitations)),
        "issued_at": now.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "callback_nonce": request["callback"]["nonce"],
    }
    unsigned["proposal_id"] = "pr_repair_proposal_" + _digest(
        {
            "request_id": unsigned["request_id"],
            "status": status,
            "remediation_class": remediation_class,
            "operation_ids": [item["operation_id"] for item in rendered],
        }
    )
    proposal = {**unsigned, "signature": sign(unsigned, callback_key=callback_key)}
    _validator("pr-repair-proposal.schema.json").validate(proposal)
    return proposal


def sign(unsigned_document: Mapping[str, Any], *, callback_key: bytes) -> str:
    """HMAC-SHA256 over the sorted-key compact JSON, as the resolver verifies it."""
    if len(callback_key) < _MINIMUM_KEY_BYTES:
        raise ValueError("callback key must be at least 32 bytes")
    canonical = json.dumps(
        dict(unsigned_document), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hmac.new(callback_key, canonical, hashlib.sha256).hexdigest()


def _enforce_constraints(
    request: Mapping[str, Any],
    remediation_class: str | None,
    operations: list[dict[str, Any]],
    validation_classes: set[str],
) -> None:
    constraints = request["constraints"]
    if remediation_class not in set(constraints["allowed_remediation_classes"]):
        raise ProposalRefused("remediation class is not allowed by the request")
    if len(operations) > int(constraints["maximum_operations"]):
        raise ProposalRefused("proposal exceeds the request's operation limit")
    allowed_tokens = set(request["repository_context"]["allowed_path_tokens"])
    if any(item["path_token"] not in allowed_tokens for item in operations):
        raise ProposalRefused("proposal references a path token the request did not allow")
    if len({item["path_token"] for item in operations}) > int(constraints["maximum_changed_files"]):
        raise ProposalRefused("proposal exceeds the request's changed-file limit")
    stated = set(request["classification"]["evidence_id_hashes"])
    for item in operations:
        cited = set(item["evidence_id_hashes"])
        if not cited or not cited <= stated:
            raise ProposalRefused("each operation must cite only evidence the request states")
    if not REQUIRED_VALIDATION_CLASSES <= validation_classes:
        raise ProposalRefused("proposal must request every required validation class")


def _digest(value: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        dict(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((_SCHEMAS / name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
