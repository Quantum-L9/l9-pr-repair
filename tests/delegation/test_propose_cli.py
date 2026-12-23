"""``pr-repair propose``: one request file in, one signed proposal file out, or a refusal.

Every refusal exits non-zero and writes no output file. The clock is the real UTC
clock in production; here it is pinned inside the recorded request's lifetime.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from pr_repair import cli
from pr_repair.delegation import command
from pr_repair.delegation.proposer import _digest, _parse_time

ROOT = Path(__file__).resolve().parents[2]
REQUEST: dict[str, Any] = json.loads(
    (ROOT / "tests/fixtures/delegation/pr-repair-request.recorded.json").read_text(encoding="utf-8")
)
NOW = _parse_time(REQUEST["created_at"]) + timedelta(minutes=1)
KEY = "k" * 32
DIAGNOSIS = b"Fixture only. Shared contract v2 rejects the legacy default."
SYMPTOM = hashlib.sha256(b"symptom").hexdigest()
TOKEN = REQUEST["repository_context"]["allowed_path_tokens"][0]
VALIDATION = ("original_failure", "targeted_test", "affected_contract", "graph_delta")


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


def _other(seed: str) -> dict[str, str]:
    return _member(
        repo="repository_" + hashlib.sha256(f"repo-{seed}".encode()).hexdigest(),
        snapshot=hashlib.sha256(f"snapshot-{seed}".encode()).hexdigest(),
        request=hashlib.sha256(f"request-{seed}".encode()).hexdigest(),
        evidence=hashlib.sha256(f"evidence-{seed}".encode()).hexdigest(),
    )


def _review(members: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "schema_version": "l9.incident-review/v1",
        "decision": "confirmed",
        "candidate": {
            "schema_version": "l9.incident-candidate/v1",
            "symptom": SYMPTOM,
            "members": members if members is not None else [_member(), _other("b")],
        },
        "issued_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(minutes=5)).isoformat(),
        "diagnosis_sha256": hashlib.sha256(DIAGNOSIS).hexdigest(),
    }


@pytest.fixture
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(command.CALLBACK_KEY_ENVIRONMENT, KEY)
    monkeypatch.setenv(command.REVIEW_OPT_IN, "1")
    monkeypatch.setattr(command, "_now", lambda: NOW)
    (tmp_path / "request.json").write_text(json.dumps(REQUEST), encoding="utf-8")
    (tmp_path / "diagnosis.md").write_bytes(DIAGNOSIS)
    return tmp_path


def _run(monkeypatch: pytest.MonkeyPatch, files: Path, *extra: str) -> int:
    argv = ["pr-repair", "propose", "--request", str(files / "request.json")]
    argv += ["--rationale", "Local triage.", "--output", str(files / "proposal.json"), *extra]
    monkeypatch.setattr(sys, "argv", argv)
    # The proposer path must never need the bot's runtime configuration.
    monkeypatch.setattr(cli, "load_config", lambda: pytest.fail("propose loaded bot config"))
    return cli.main()


def _shared(files: Path, review: dict[str, Any], pin: str | None = None) -> list[str]:
    (files / "review.json").write_text(json.dumps(review), encoding="utf-8")
    return [
        "--review",
        str(files / "review.json"),
        "--diagnosis",
        str(files / "diagnosis.md"),
        "--trusted-review-sha256",
        pin if pin is not None else _digest(review),
    ]


def _proposal(files: Path) -> dict[str, Any]:
    value: dict[str, Any] = json.loads((files / "proposal.json").read_text(encoding="utf-8"))
    return value


def _assert_signed(proposal: dict[str, Any]) -> None:
    unsigned = {name: value for name, value in proposal.items() if name != "signature"}
    canonical = json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    expected = hmac.new(KEY.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(expected, proposal["signature"])
    assert proposal["callback_nonce"] == REQUEST["callback"]["nonce"]
    assert proposal["request_id"] == REQUEST["request_id"]
    assert _parse_time(proposal["issued_at"]) == NOW


def _assert_refused(files: Path, capsys: pytest.CaptureFixture[str], result: int) -> str:
    assert result != 0
    assert not (files / "proposal.json").exists()
    message = capsys.readouterr().err
    assert message.startswith("propose refused: ")
    assert KEY not in message
    return message


def test_plain_propose_writes_a_signed_unsupported_answer(
    files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _run(monkeypatch, files) == 0
    proposal = _proposal(files)
    _assert_signed(proposal)
    assert proposal["status"] == "unsupported"
    assert proposal["operations"] == []
    assert proposal["rationale"] == "Local triage."


def test_plain_propose_with_operations_is_proposed(
    files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = {
        **REQUEST,
        "classification": {
            **REQUEST["classification"],
            "evidence_id_hashes": ["c" * 64, "d" * 64],
        },
    }
    (files / "request.json").write_text(json.dumps(request), encoding="utf-8")
    operation = {
        "path_token": TOKEN,
        "expected_file_sha256": "a" * 64,
        "expected_text_sha256": "b" * 64,
        "replacement_text": "return value\n",
        "evidence_id_hashes": ["d" * 64, "c" * 64],
        "justification": "replace the asserted value",
    }
    (files / "operations.json").write_text(json.dumps([operation]), encoding="utf-8")
    extra = ["--operations", str(files / "operations.json")]
    extra += ["--remediation-class", "bounded_source", "--limitation", "fixture only"]
    for name in VALIDATION:
        extra += ["--validation-class", name]
    assert _run(monkeypatch, files, *extra) == 0
    proposal = _proposal(files)
    _assert_signed(proposal)
    assert proposal["status"] == "proposed"
    assert proposal["remediation_class"] == "bounded_source"
    assert proposal["limitations"] == ["fixture only"]
    assert proposal["requested_validation_classes"] == sorted(VALIDATION)
    [rendered] = proposal["operations"]
    assert rendered["path_token"] == TOKEN
    assert rendered["replacement_text"] == "return value\n"
    assert rendered["evidence_id_hashes"] == ["c" * 64, "d" * 64]


def test_propose_with_a_pinned_review_cites_the_diagnosis(
    files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    review = _review()
    assert _run(monkeypatch, files, *_shared(files, review)) == 0
    proposal = _proposal(files)
    _assert_signed(proposal)
    assert proposal["operations"] == []
    assert proposal["rationale"].startswith("Local triage. Reviewed diagnosis sha256=")
    assert review["diagnosis_sha256"] in proposal["rationale"]
    assert _member()["evidence"] in proposal["rationale"]


@pytest.mark.parametrize("value", [None, "0", "true"])
@pytest.mark.parametrize("kept", [slice(0, 2), slice(2, 4), slice(4, 6), slice(0, 6)])
def test_review_arguments_are_off_by_default(
    files: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kept: slice,
    value: str | None,
) -> None:
    """FO-21: a valid, pinned review is refused too, without the explicit opt-in."""
    if value is None:
        monkeypatch.delenv(command.REVIEW_OPT_IN)
    else:
        monkeypatch.setenv(command.REVIEW_OPT_IN, value)
    arguments = _shared(files, _review())[kept]
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *arguments))
    assert command.REVIEW_OPT_IN in message


def test_plain_propose_needs_no_review_opt_in(files: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(command.REVIEW_OPT_IN)
    assert _run(monkeypatch, files) == 0
    _assert_signed(_proposal(files))


@pytest.mark.parametrize("key", [None, "", "k" * 31])
def test_a_missing_or_short_callback_key_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], key: Any
) -> None:
    if key is None:
        monkeypatch.delenv(command.CALLBACK_KEY_ENVIRONMENT)
    else:
        monkeypatch.setenv(command.CALLBACK_KEY_ENVIRONMENT, key)
    message = _assert_refused(files, capsys, _run(monkeypatch, files))
    assert command.CALLBACK_KEY_ENVIRONMENT in message


@pytest.mark.parametrize("kept", [(0,), (1,), (2,), (0, 1), (0, 2), (1, 2)])
def test_a_partial_review_argument_set_is_refused(
    files: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kept: tuple[int, ...],
) -> None:
    shared = _shared(files, _review())
    extra = [item for index in kept for item in shared[2 * index : 2 * index + 2]]
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *extra))
    assert "together or not at all" in message


def test_an_expired_review_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shared = _shared(files, _review())
    monkeypatch.setattr(command, "_now", lambda: NOW + timedelta(minutes=6))
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *shared))
    assert "inactive review" in message


def test_a_review_with_no_member_for_this_request_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _review([_other("b"), _other("c")])
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *_shared(files, review)))
    assert "request not covered" in message


def test_changed_diagnosis_bytes_are_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shared = _shared(files, _review())
    (files / "diagnosis.md").write_bytes(DIAGNOSIS + b" changed")
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *shared))
    assert "diagnosis bytes" in message


@pytest.mark.parametrize("pin", ["0" * 64, "not-a-digest"])
def test_a_wrong_pin_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], pin: str
) -> None:
    shared = _shared(files, _review(), pin=pin)
    _assert_refused(files, capsys, _run(monkeypatch, files, *shared))


def test_a_pin_computed_before_the_review_changed_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pinned = _review()
    changed = copy.deepcopy(pinned)
    changed["diagnosis_sha256"] = hashlib.sha256(b"another diagnosis").hexdigest()
    shared = _shared(files, changed, pin=_digest(pinned))
    message = _assert_refused(files, capsys, _run(monkeypatch, files, *shared))
    assert "untrusted review" in message


def test_an_expired_request_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(command, "_now", lambda: _parse_time(REQUEST["expires_at"]))
    message = _assert_refused(files, capsys, _run(monkeypatch, files))
    assert "expired" in message


def test_an_existing_output_file_is_never_overwritten(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (files / "proposal.json").write_text("earlier", encoding="utf-8")
    assert _run(monkeypatch, files) != 0
    assert (files / "proposal.json").read_text(encoding="utf-8") == "earlier"
    assert capsys.readouterr().err.startswith("propose refused: ")


def test_a_malformed_operations_file_is_refused(
    files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (files / "operations.json").write_text(json.dumps([{"path_token": TOKEN}]), encoding="utf-8")
    extra = ["--operations", str(files / "operations.json")]
    _assert_refused(files, capsys, _run(monkeypatch, files, *extra))


def test_the_real_clock_is_utc_and_current() -> None:
    from datetime import UTC, datetime

    stamp = command._now()
    assert stamp.utcoffset() == timedelta(0)
    assert abs((datetime.now(UTC) - stamp).total_seconds()) < 5


def test_the_propose_command_imports_no_mutation_machinery() -> None:
    """Like the proposer, the command concludes nothing: no executor, no network."""
    for name in ("command.py", "incident.py", "__init__.py"):
        source = (ROOT / "src" / "pr_repair" / "delegation" / name).read_text("utf-8")
        for forbidden in (
            "pr_repair.patching",
            "pr_repair.repair",
            "pr_repair.rollback",
            "pr_repair.verification",
            "pr_repair.connectors",
            "pr_repair.workspace",
            "pr_repair.pipeline",
            "subprocess",
            "requests",
            "urllib",
            "socket",
        ):
            assert f"import {forbidden}" not in source and f"from {forbidden}" not in source
