"""Cross-repository witness: a resolver-built request is answered by a valid proposal.

The request is the resolver's own recorded output (``tests/fixtures/delegation``,
byte-identical to l9-ci-debt-resolver's fixture and pinned by SHA-256). Each proposal
is validated against the resolver's proposal schema and checked against every
invariant the resolver's ``validate_proposal_contract`` enforces, with the signature
recomputed here independently of the proposer, over the document exactly as the
resolver's loader re-sorts it.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from pr_repair.delegation import (
    REQUIRED_VALIDATION_CLASSES,
    ProposalRefused,
    ProposedOperation,
    propose,
)
from pr_repair.delegation.proposer import _parse_time

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "delegation"
SCHEMAS = ROOT / "src" / "pr_repair" / "delegation" / "schemas"
KEY = b"k" * 32


def _load(path: Path) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return value


REQUEST = _load(FIXTURES / "pr-repair-request.recorded.json")
NOW = _parse_time(REQUEST["created_at"]) + timedelta(minutes=1)


def _resolver_checks(request: dict[str, Any], proposal: dict[str, Any]) -> None:
    """The resolver's acceptance checks, restated (l9-ci-debt-resolver
    delegation/proposal.py ``load_proposal`` + ``validate_proposal_contract``)."""
    Draft202012Validator(_load(SCHEMAS / "pr-repair-proposal.schema.json")).validate(proposal)
    assert proposal["request_id"] == request["request_id"]
    assert proposal["failure_fingerprint"] == request["failure_fingerprint"]
    assert proposal["snapshot_id_hash"] == request["repository_context"]["snapshot_id_hash"]
    assert proposal["callback_nonce"] == request["callback"]["nonce"]
    reloaded = {key: value for key, value in proposal.items() if key != "signature"}
    reloaded["requested_validation_classes"] = sorted(reloaded["requested_validation_classes"])
    reloaded["limitations"] = sorted(reloaded["limitations"])
    for operation in reloaded["operations"]:
        operation["evidence_id_hashes"] = sorted(operation["evidence_id_hashes"])
        assert (
            hashlib.sha256(operation["replacement_text"].encode()).hexdigest()
            == operation["replacement_sha256"]
        )
    canonical = json.dumps(
        reloaded, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    expected = hmac.new(KEY, canonical, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(expected, proposal["signature"])
    if proposal["status"] == "unsupported":
        assert proposal["operations"] == []
    else:
        assert (
            proposal["remediation_class"] in request["constraints"]["allowed_remediation_classes"]
        )
        assert set(proposal["requested_validation_classes"]) >= REQUIRED_VALIDATION_CLASSES
        allowed = set(request["repository_context"]["allowed_path_tokens"])
        assert all(item["path_token"] in allowed for item in proposal["operations"])


def _operation(token: str) -> ProposedOperation:
    return ProposedOperation(
        path_token=token,
        expected_file_sha256="a" * 64,
        expected_text_sha256="b" * 64,
        replacement_text="return value\n",
        evidence_id_hashes=tuple(REQUEST["classification"]["evidence_id_hashes"]),
        justification="replace the asserted value",
    )


def test_request_fixture_is_the_recorded_resolver_bytes() -> None:
    provenance = _load(FIXTURES / "PROVENANCE.json")
    for item in provenance["fixtures"]:
        data = (FIXTURES / item["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha256"]


def test_vendored_contracts_are_the_recorded_resolver_bytes() -> None:
    provenance = _load(SCHEMAS / "PROVENANCE.json")
    for item in provenance["schemas"]:
        data = (SCHEMAS / item["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha256"]


def test_unsupported_answer_round_trips() -> None:
    proposal = propose(
        REQUEST,
        callback_key=KEY,
        now=NOW,
        rationale="no bounded repair is available for this failure",
    )
    assert proposal["status"] == "unsupported"
    _resolver_checks(REQUEST, proposal)


def test_proposed_answer_round_trips() -> None:
    token = REQUEST["repository_context"]["allowed_path_tokens"][0]
    proposal = propose(
        REQUEST,
        callback_key=KEY,
        now=NOW,
        remediation_class="bounded_source",
        operations=[_operation(token)],
        requested_validation_classes=sorted(REQUIRED_VALIDATION_CLASSES, reverse=True),
        rationale="a bounded single-file replacement",
        limitations=("z limitation", "a limitation"),
    )
    assert proposal["status"] == "proposed"
    _resolver_checks(REQUEST, proposal)


def test_proposal_identity_is_deterministic() -> None:
    first = propose(REQUEST, callback_key=KEY, now=NOW, rationale="none")
    second = propose(REQUEST, callback_key=KEY, now=NOW, rationale="none")
    assert first == second


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"remediation_class": "workflow"}, "remediation class"),
        ({"requested_validation_classes": ["original_failure"]}, "validation class"),
        ({"operations": "unknown-token"}, "path token"),
    ],
)
def test_requests_constraints_are_enforced_before_signing(
    overrides: dict[str, Any], message: str
) -> None:
    token = REQUEST["repository_context"]["allowed_path_tokens"][0]
    arguments: dict[str, Any] = {
        "remediation_class": "bounded_source",
        "operations": [_operation(token)],
        "requested_validation_classes": sorted(REQUIRED_VALIDATION_CLASSES),
    }
    if overrides.get("operations") == "unknown-token":
        overrides = {"operations": [_operation("path_" + "0" * 64)]}
    arguments.update(overrides)
    with pytest.raises(ProposalRefused, match=message):
        propose(REQUEST, callback_key=KEY, now=NOW, rationale="refused", **arguments)


def test_the_request_alone_says_what_an_operation_must_cite() -> None:
    """F-1: under v1 this digest had to be handed over outside the contract."""
    token = REQUEST["repository_context"]["allowed_path_tokens"][0]
    proposal = propose(
        REQUEST,
        callback_key=KEY,
        now=NOW,
        remediation_class="bounded_source",
        operations=[_operation(token)],
        requested_validation_classes=sorted(REQUIRED_VALIDATION_CLASSES),
        rationale="answered from the request alone",
    )
    [operation] = proposal["operations"]
    assert operation["evidence_id_hashes"] == REQUEST["classification"]["evidence_id_hashes"]


@pytest.mark.parametrize(
    "extra",
    [(), ("f" * 64,)],
    ids=["cites-nothing", "cites-evidence-the-request-does-not-state"],
)
def test_an_operation_with_other_evidence_is_never_signed(extra: tuple[str, ...]) -> None:
    token = REQUEST["repository_context"]["allowed_path_tokens"][0]
    stated = tuple(REQUEST["classification"]["evidence_id_hashes"]) if extra else ()
    operation = replace(_operation(token), evidence_id_hashes=(*stated, *extra))
    with pytest.raises(ProposalRefused, match="evidence the request states"):
        propose(
            REQUEST,
            callback_key=KEY,
            now=NOW,
            remediation_class="bounded_source",
            operations=[operation],
            requested_validation_classes=sorted(REQUIRED_VALIDATION_CLASSES),
            rationale="refused",
        )


def test_a_version_one_request_is_refused_by_the_schema() -> None:
    request = copy.deepcopy(REQUEST)
    request["schema_version"] = "l9.pr-repair-request/v1"
    del request["classification"]["evidence_id_hashes"]
    with pytest.raises(ValidationError):
        propose(request, callback_key=KEY, now=NOW, rationale="x")


def test_expired_request_is_refused() -> None:
    with pytest.raises(ProposalRefused, match="expired"):
        propose(REQUEST, callback_key=KEY, now=_parse_time(REQUEST["expires_at"]), rationale="x")


def test_request_granting_remote_authority_is_refused_by_the_schema() -> None:
    request = copy.deepcopy(REQUEST)
    request["constraints"]["remote_authority_granted"] = True
    with pytest.raises(ValidationError):
        propose(request, callback_key=KEY, now=NOW, rationale="x")


def test_short_callback_key_is_refused() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        propose(REQUEST, callback_key=b"short", now=NOW, rationale="x")


def test_proposer_imports_no_mutation_machinery() -> None:
    """The proposer concludes nothing: it must not reach the executor or a network."""
    source = (ROOT / "src" / "pr_repair" / "delegation" / "proposer.py").read_text("utf-8")
    for forbidden in (
        "pr_repair.patching",
        "pr_repair.repair",
        "pr_repair.rollback",
        "pr_repair.verification",
        "pr_repair.connectors",
        "pr_repair.workspace",
        "subprocess",
        "requests",
        "urllib",
        "socket",
    ):
        assert f"import {forbidden}" not in source and f"from {forbidden}" not in source
