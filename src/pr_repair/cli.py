# --- L9_META ---
# l9_schema: 1
# origin: pr_repair_pipeline
# engine: pr_repair
# layer: [entrypoint]
# tags: [cli, dispatch]
# owner: platform
# status: active
# --- /L9_META ---

from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path
from typing import Any

from pr_repair.delegation import command as propose_command
from pr_repair.types import ExecutionMode

# The executor, verification and review-ingest paths load only when a command
# that needs them runs, so `propose` (the bounded proposer, ADR-002) never
# imports patching, push or rollback machinery. The names remain attributes of
# this module (PEP 562), so callers and tests that patch them keep working.
_LAZY_ATTRIBUTES: dict[str, tuple[str, str | None]] = {
    "review_ingest": ("pr_repair.review_ingest", None),
    "load_config": ("pr_repair.config", "load_config"),
    "resolve_verify_command": ("pr_repair.config", "resolve_verify_command"),
    "run_pipeline": ("pr_repair.pipeline.run_pipeline", "run_pipeline"),
    "StateStore": ("pr_repair.state_store", "StateStore"),
    "run_verification": ("pr_repair.verification.native_runner", "run_verification"),
    "build_verification_markdown": (
        "pr_repair.verification.report_builder",
        "build_verification_markdown",
    ),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_ATTRIBUTES:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    module_name, attribute = _LAZY_ATTRIBUTES[name]
    module = importlib.import_module(module_name)
    value = module if attribute is None else getattr(module, attribute)
    globals()[name] = value
    return value


def _lazy(name: str) -> Any:
    """Resolve through the module, so a value patched onto it is the one used."""
    return getattr(sys.modules[__name__], name)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pr-repair")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument(
        "--mode",
        choices=[mode.value for mode in ExecutionMode],
        default=None,
    )
    run_parser.add_argument(
        "--payload-path",
        default=None,
        help="Path to agent_review_payload.json (default: artifacts/agent_review_payload.json).",
    )

    subparsers.add_parser("verify")
    subparsers.add_parser("learn")

    ingest_parser = subparsers.add_parser(
        "ingest-review",
        help="Normalize a live PR review into agent_review_payload.json.",
    )
    ingest_parser.add_argument("--output", required=True)
    ingest_parser.add_argument("--context", default=None)
    ingest_parser.add_argument("--event-path", default=None)
    ingest_parser.add_argument(
        "--event-name",
        default=os.getenv("GITHUB_EVENT_NAME", "pull_request_review"),
    )
    ingest_parser.add_argument("--enabled-tools", default=None)

    propose_parser = subparsers.add_parser(
        "propose",
        help=(
            "Answer one resolver request file with one signed proposal file (ADR-002/003). "
            f"The callback key is read only from {propose_command.CALLBACK_KEY_ENVIRONMENT}."
        ),
    )
    propose_command.add_arguments(propose_parser)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Review ingestion is a standalone entrypoint: it produces the payload the
    # rest of the pipeline consumes, so it must not require the bot's full runtime
    # config (GITHUB_REPOSITORY etc.). Handle it before load_config().
    if args.command == "ingest-review":
        enabled_tools = (
            {tool.strip() for tool in args.enabled_tools.split(",") if tool.strip()}
            if args.enabled_tools is not None
            else None
        )
        return int(
            _lazy("review_ingest").run(
                output=args.output,
                context=args.context,
                event_path=args.event_path,
                event_name=args.event_name,
                enabled_tools=enabled_tools,
            )
        )

    # The bounded proposer reads files and signs; it needs no bot runtime config
    # and never reaches the executor.
    if args.command == "propose":
        return propose_command.run(args)

    config = _lazy("load_config")()

    if args.command == "run":
        updates: dict[str, object] = {}
        if args.mode is not None:
            updates["mode"] = ExecutionMode(args.mode)
        if args.payload_path is not None:
            updates["payload_path"] = Path(args.payload_path)
        if updates:
            config = config.model_copy(update=updates)
        return int(_lazy("run_pipeline")(config))

    if args.command == "verify":
        report = _lazy("run_verification")(_lazy("resolve_verify_command")(config))
        store = _lazy("StateStore")(config.output_dir)
        store.write_markdown("verification_report.md", _lazy("build_verification_markdown")(report))
        return 0 if report.success else int(report.exit_code)

    if args.command == "learn":
        config = config.model_copy(update={"mode": ExecutionMode.learn_only})
        return int(_lazy("run_pipeline")(config))

    msg = f"Unsupported command: {args.command}"
    raise ValueError(msg)
