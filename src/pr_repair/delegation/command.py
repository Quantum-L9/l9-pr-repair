"""``pr-repair propose``: answer one resolver request file with one signed proposal file.

Opt-in and inert unless invoked. It reads files, signs through the bounded
proposer (ADR-002) and writes one JSON document; it never reads a repository,
applies an operation, pushes, reruns or verifies. With a review, a diagnosis and
a pin it cites the reviewed diagnosis (ADR-003); the pin is an explicit argument
because no active-review register exists for it to be read from.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jsonschema.exceptions import ValidationError

from .incident import propose_with_diagnosis
from .proposer import _MINIMUM_KEY_BYTES, ProposalRefused, ProposedOperation, propose

CALLBACK_KEY_ENVIRONMENT = "PR_REPAIR_CALLBACK_KEY"
REVIEW_OPT_IN = "PR_REPAIR_REVIEW_CITATION_ENABLED"
REFUSED = 2
_OPERATION_FIELDS = frozenset(
    {
        "path_token",
        "expected_file_sha256",
        "expected_text_sha256",
        "replacement_text",
        "evidence_id_hashes",
        "justification",
    }
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--request", required=True, help="Path to an l9.pr-repair-request/v2 JSON file."
    )
    parser.add_argument("--rationale", required=True, help="Locally written rationale text.")
    parser.add_argument(
        "--operations",
        default=None,
        help=(
            "Path to a JSON array of operations, each an object with exactly path_token, "
            "expected_file_sha256, expected_text_sha256, replacement_text, "
            "evidence_id_hashes (array of the request's classification.evidence_id_hashes) "
            "and justification. "
            "Omitted or empty: the answer is 'unsupported'."
        ),
    )
    parser.add_argument("--remediation-class", default=None)
    parser.add_argument(
        "--validation-class",
        action="append",
        default=[],
        help="A requested validation class; repeat for each.",
    )
    parser.add_argument(
        "--limitation", action="append", default=[], help="A limitation; repeat for each."
    )
    parser.add_argument(
        "--review", default=None, help="Path to an l9.incident-review/v1 JSON file (ADR-003)."
    )
    parser.add_argument(
        "--diagnosis",
        default=None,
        help="Path to the diagnosis document whose bytes the review's diagnosis_sha256 binds.",
    )
    parser.add_argument(
        "--trusted-review-sha256",
        default=None,
        help=(
            "The pin: SHA-256 of the review's canonical JSON. No active-review register "
            "exists, so the caller supplies it and answers for its origin; it must come "
            "from the operator's independent record, never from the review file itself."
        ),
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Path the signed l9.pr-repair-proposal/v1 is written to; must not exist yet.",
    )


def run(args: argparse.Namespace) -> int:
    """Write one signed proposal, or refuse with a non-zero status and no output file."""
    try:
        proposal = _build(args)
        text = json.dumps(proposal, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        with Path(args.output).open("x", encoding="utf-8") as handle:
            handle.write(text)
    except (ProposalRefused, ValidationError, ValueError, TypeError, KeyError, OSError) as error:
        message = error.message if isinstance(error, ValidationError) else str(error)
        sys.stderr.write(f"propose refused: {message}\n")
        return REFUSED
    return 0


def _now() -> datetime:
    return datetime.now(UTC)


def _build(args: argparse.Namespace) -> dict[str, Any]:
    key = os.environ.get(CALLBACK_KEY_ENVIRONMENT, "").encode("utf-8")
    if len(key) < _MINIMUM_KEY_BYTES:
        raise ProposalRefused(
            f"{CALLBACK_KEY_ENVIRONMENT} must hold at least {_MINIMUM_KEY_BYTES} bytes"
        )
    shared = (args.review, args.diagnosis, args.trusted_review_sha256)
    # Unwired by default (ADR-003 note of 2026-12-21, FO-21).
    if any(item is not None for item in shared) and os.environ.get(REVIEW_OPT_IN) != "1":
        raise ProposalRefused(
            "--review, --diagnosis and --trusted-review-sha256 are off; "
            f"set {REVIEW_OPT_IN}=1 to opt in"
        )
    if any(item is not None for item in shared) and not all(item is not None for item in shared):
        raise ProposalRefused(
            "--review, --diagnosis and --trusted-review-sha256 are given together or not at all"
        )
    if not args.rationale.strip():
        raise ProposalRefused("a local rationale is required")
    request = _json_object(args.request, "request")
    arguments: dict[str, Any] = {
        "callback_key": key,
        "now": _now(),
        "rationale": args.rationale,
        "operations": _operations(args.operations),
        "remediation_class": args.remediation_class,
        "requested_validation_classes": tuple(args.validation_class),
        "limitations": tuple(args.limitation),
    }
    if args.review is None:
        return propose(request, **arguments)
    if not re.fullmatch("[a-f0-9]{64}", args.trusted_review_sha256):
        raise ProposalRefused("--trusted-review-sha256 must be 64 lowercase hex characters")
    return propose_with_diagnosis(
        request,
        _json_object(args.review, "review"),
        diagnosis=Path(args.diagnosis).read_bytes(),
        trusted_review_sha256=args.trusted_review_sha256,
        **arguments,
    )


def _json_object(path: str, name: str) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ProposalRefused(f"{name} file must hold a JSON object")
    return value


def _operations(path: str | None) -> tuple[ProposedOperation, ...]:
    if path is None:
        return ()
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ProposalRefused("operations file must hold a JSON array")
    operations = []
    for item in value:
        if not isinstance(item, dict) or set(item) != _OPERATION_FIELDS:
            raise ProposalRefused(
                "each operation is an object with exactly: " + ", ".join(sorted(_OPERATION_FIELDS))
            )
        hashes = item["evidence_id_hashes"]
        texts = [item[name] for name in sorted(_OPERATION_FIELDS - {"evidence_id_hashes"})]
        if not isinstance(hashes, list) or not all(isinstance(v, str) for v in [*hashes, *texts]):
            raise ProposalRefused("operation fields must be strings; evidence_id_hashes an array")
        operations.append(ProposedOperation(**{**item, "evidence_id_hashes": tuple(hashes)}))
    return tuple(operations)
