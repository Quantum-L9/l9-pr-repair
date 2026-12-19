"""ADR-003: cite a reviewed diagnosis only through a pinned, schema-valid review.

The review contract (l9.incident-review/v1) is owned by
l9-ci-debt-intelligence (ADR-INTEL-034); the request is the recorded
l9-ci-debt-resolver fixture used by the bounded-proposer tests.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from pr_repair.delegation.incident import diagnosis_reference, propose_with_diagnosis
from pr_repair.delegation.proposer import ProposalRefused, _digest, _parse_time

ROOT = Path(__file__).resolve().parents[2]
REQUEST: dict[str, Any] = json.loads(
    (ROOT / "tests/fixtures/delegation/pr-repair-request.recorded.json").read_text(encoding="utf-8")
)
NOW = _parse_time(REQUEST["created_at"]) + timedelta(minutes=1)
DIAGNOSIS = b"Fixture only. Shared contract v2 rejects the legacy default."
SYMPTOM = hashlib.sha256(b"symptom").hexdigest()


def _member(**override: str) -> dict[str, str]:
    member = {
        "schema_version": "l9.incident-observation/v1",
        "repo": REQUEST["repository_pseudonym"],
        "expires": REQUEST["expires_at"],
        "snapshot": REQUEST["repository_context"]["snapshot_id_hash"],
        "request": _digest(REQUEST),
        "evidence": hashlib.sha256(b"evidence-a").hexdigest(),
        "symptom": SYMPTOM,
    }
    member.update(override)
    return member


def _review() -> dict[str, Any]:
    other = _member(
        repo="repository_" + hashlib.sha256(b"other").hexdigest(),
        snapshot=hashlib.sha256(b"snapshot-b").hexdigest(),
        request=hashlib.sha256(b"request-b").hexdigest(),
        evidence=hashlib.sha256(b"evidence-b").hexdigest(),
    )
    return {
        "schema_version": "l9.incident-review/v1",
        "decision": "confirmed",
        "candidate": {
            "schema_version": "l9.incident-candidate/v1",
            "symptom": SYMPTOM,
            "members": [_member(), other],
        },
        "issued_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(minutes=5)).isoformat(),
        "diagnosis_sha256": hashlib.sha256(DIAGNOSIS).hexdigest(),
    }


def _reference(review: dict[str, Any], **override: Any) -> str:
    arguments: dict[str, Any] = {
        "diagnosis": DIAGNOSIS,
        "trusted_review_sha256": _digest(review),
        "now": NOW,
    }
    arguments.update(override)
    return diagnosis_reference(REQUEST, review, **arguments)


def test_a_pinned_valid_review_is_cited() -> None:
    review = _review()
    reference = _reference(review)
    assert review["diagnosis_sha256"] in reference
    proposal = propose_with_diagnosis(
        REQUEST,
        review,
        diagnosis=DIAGNOSIS,
        trusted_review_sha256=_digest(review),
        now=NOW,
        callback_key=b"k" * 32,
        rationale="Local triage.",
    )
    assert reference in proposal["rationale"]
    assert proposal["operations"] == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(schema_version="review-v1"),
        lambda r: r.update(decision="rejected"),
        lambda r: r.update(operations=[{"op": "replace_line"}]),
        lambda r: r["candidate"]["members"].pop(),
        lambda r: r["candidate"]["members"][0].update(version="observation-v1"),
        lambda r: r["candidate"].update(schema_version="candidate-v1"),
    ],
)
def test_a_review_off_its_contract_is_refused_even_when_pinned(mutate: Any) -> None:
    review = _review()
    mutate(review)
    with pytest.raises(ProposalRefused, match="l9.incident-review/v1"):
        _reference(review)


def test_a_review_without_the_active_pin_is_refused() -> None:
    with pytest.raises(ProposalRefused, match="untrusted"):
        _reference(_review(), trusted_review_sha256="0" * 64)


def test_an_expired_review_is_refused() -> None:
    with pytest.raises(ProposalRefused):
        _reference(_review(), now=NOW + timedelta(minutes=6))


def test_changed_diagnosis_bytes_are_refused() -> None:
    with pytest.raises(ProposalRefused, match="diagnosis bytes"):
        _reference(_review(), diagnosis=b"changed")


def test_a_request_the_review_does_not_cover_is_refused() -> None:
    review = _review()
    moved = copy.deepcopy(REQUEST)
    moved["repository_context"]["snapshot_id_hash"] = "1" * 64
    with pytest.raises(ProposalRefused, match="not covered"):
        diagnosis_reference(
            moved, review, diagnosis=DIAGNOSIS, trusted_review_sha256=_digest(review), now=NOW
        )
