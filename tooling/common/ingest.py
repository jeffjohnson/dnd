#!/usr/bin/env python3
"""Manual, book-scoped ingestion. See contracts/PASSAGE_INGESTION.md."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree.ElementTree import ParseError

try:
    import yaml
    from ingestion.workflow import Job, ROOT, actor, decode, require
    from ingestion.review import inspect, packet, review, verify_release
except ModuleNotFoundError as exc:
    if exc.name not in ("yaml", "jsonschema", "pypandoc"):
        raise
    sys.exit("Install tooling/common/ingestion/requirements.txt in your Python environment.")


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository data root")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="Print a structure proposal as JSON without writing a candidate")
    for flag in ("ruleset","book","source","source-dir"):
        plan.add_argument("--"+flag, required=True)
    plan.add_argument("--revision", type=int, default=1)
    plan.add_argument("--coverage", choices=("partial","whole_book"), required=True)
    plan.add_argument("--xsd", help="XML schema filename in the source directory")
    plan.add_argument("--adjustments", type=Path, help="Markdown split/join instructions (JSON array)")
    plan.add_argument("--adopt", action="store_true", help="Require byte equality with existing passages.jsonl")
    build = sub.add_parser("build", help="Reproduce a plan and publish a candidate for validation")
    check = sub.add_parser("check", help="Read-only replay of a pinned conversion report")
    approve = sub.add_parser("review", help="Publish a separate Validator's authored decision")
    verify = sub.add_parser("verify-release", help="Verify an approved record, its pins and full replay")
    select = sub.add_parser("packet", help="Print a draft selection from one pinned release")
    for cmd in (plan, build, approve):
        cmd.add_argument("--actor", required=True, help="Stable actor slug")
        cmd.add_argument("--session-id", help="Session identifier when CODEX_THREAD_ID is unavailable")
    for cmd in (build, check, approve, verify, select):
        cmd.add_argument("path", type=Path, help="Plan, conversion or validation JSON, as appropriate")
    for cmd in (check, verify, select):
        cmd.add_argument("--checksum", required=True, help="sha256:... from independent handoff")
    approve.add_argument("--decision", type=Path, required=True)
    select.add_argument("--packet-id", required=True)
    select.add_argument("--primary", action="append", required=True)
    select.add_argument("--context", action="append", default=[])
    return parser.parse_args()


def run(args):
    root = args.root.resolve()
    if args.command in ("plan","build","review"):
        live = os.getenv("CODEX_THREAD_ID")
        require(not live or not args.session_id or live == args.session_id, "Cannot override live session")
        who = actor(args.actor, live or args.session_id)
    if args.command == "plan":
        job = Job(root, args.ruleset, args.book, args.source, args.revision)
        edits = decode(args.adjustments.read_bytes()) if args.adjustments else []
        doc, _ = job.plan(who, args.source_dir, args.coverage, xsd=args.xsd, adopt=args.adopt, adjustments=edits)
        return doc
    path = args.path.absolute()
    if args.command == "build":
        doc = decode(path.read_bytes())
        return Job.from_doc(root, doc).build(doc, who)
    if args.command == "check":
        _, report, _ = inspect(root, path, args.checksum)
        require(not report["replay_errors"], report["replay_errors"])
        return report
    if args.command == "review":
        return review(root, path, decode(args.decision.read_bytes()), who)
    if args.command == "verify-release":
        return verify_release(root, path, args.checksum)
    if args.command == "packet":
        return packet(root, path, args.checksum, args.packet_id, args.primary, args.context)


if __name__ == "__main__":
    try:
        print(json.dumps(run(arguments()), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError,
            ParseError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"Ingestion stopped: {exc}", file=sys.stderr)
        sys.exit(2)
