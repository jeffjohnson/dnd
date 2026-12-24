"""Fixed-intent retrieval benchmark. Run workers in fresh interpreters, without model calls."""
import argparse
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

CASES = [
    ("feature", "Weapon Mastery", "What does a fighter's Weapon Mastery grant?"),
    ("feature", "Backstab", "How does a thief's Backstab work?"),
    ("failure", "Spellcasting Check", "What happens when a wizard fails a spellcasting check?"),
    ("spell", "Sending", "How long does Sending last?"),
    ("spell", "Shapechange", "What can Shapechange turn you into, and how long does it last?"),
    ("focus", "Focus", "Which Core spells require Focus to sustain?"),
    ("attacks", "Giants", "Which giants have multiple attacks?"),
    ("impact", "Luck Token", "What happens if I get rid of luck tokens because I hate how they work, especially giving them away."),
]


def excerpt(intent, label, block):
    if intent == "impact":
        lines = block.splitlines()
        # Keep intact rule and item qualifications. Trim long tables and stat blocks.
        if any(line.startswith(("|", "**ATTACK:**")) for line in lines):
            return "\n".join(" ".join(line.split()) for line in lines if label.lower() in line.lower())
        return "\n".join(line.rstrip() for line in lines)
    if intent == "feature":
        return next(line for line in block.splitlines() if line.startswith(f"**{label}.**"))
    if intent == "failure":
        parts = re.split(r"(?m)^### ", block)
        return "\n".join(part.strip() for part in parts if part.startswith(("RESULTS", "CRITICAL FAILURE")))
    if intent == "focus":
        return re.search(r"\*\*Duration:\*\*\s+\w+", block)[0]
    if intent == "attacks":
        return next(line for line in block.splitlines() if line.startswith("**ATTACK:**"))
    return block


def render(rows, intent, label, compact):
    def cite(page, end):
        return f"SD p. {page}" if page == end else f"SD pp. {page}–{end}"
    return "\n\n".join(f"{cite(page, end)} | {title}\n" +
                        (excerpt(intent, label, block) if compact else block).strip()
                        for title, page, end, block in rows)


def worker(method, repeats, integration=None):
    start = perf_counter_ns()
    if method == "graph":
        from query_graph import Reader
    else:
        from query_markdown import Reader
    if method == "graph":
        reader = Reader(integration=integration)
    else:
        reader = Reader(cached=method == "cached")
    setup = (perf_counter_ns() - start) / 1e6
    results = [{} for _ in CASES]
    rng = random.Random(42)
    direct = None
    try:
        for iteration in range(repeats+1):
            order = list(range(len(CASES)))
            rng.shuffle(order)
            for i in order:
                intent, label, question = CASES[i]
                t = perf_counter_ns()
                rows = reader.fetch(intent, label)
                context = render(rows, intent, label, True)
                elapsed = (perf_counter_ns()-t) / 1e6
                if not iteration:
                    results[i] = dict(question=question, context=context, full=render(rows, intent, label, False),
                                      refs=[row[:3] for row in rows], samples=[])
                    if method == "markdown":
                        results[i]["packets"] = [str(path) for path in sorted(reader.matched_files)]
                else:
                    if context != results[i]["context"]:
                        raise ValueError(f"Unstable results for {question}")
                    results[i]["samples"].append(elapsed)
        if method == "graph":
            # Score relationship traversal independently of the text fallback.
            intent, label, question = next(case for case in CASES if case[0] == "impact")
            samples = []
            for _ in range(repeats+1):
                t = perf_counter_ns()
                rows = reader.fetch("direct", label)
                context = render(rows, intent, label, True)
                samples.append((perf_counter_ns()-t) / 1e6)
            direct = dict(question=question, refs=[row[:3] for row in rows], context=context,
                          median_ms=round(median(samples[1:]), 3))
    finally:
        reader.close()
    return dict(setup_ms=setup, results=results, direct=direct)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=["graph", "markdown", "cached"])
    parser.add_argument("--repeats", type=int, default=50)
    parser.add_argument("--integration", help="Read the named database and check it against live inputs")
    parser.add_argument("--contexts", type=Path, help="Optional directory for private question and context files")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    if args.worker:
        print(json.dumps(worker(args.worker, args.repeats, args.integration)))
        return
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    report = dict(repeats=args.repeats, encoding=enc.name, methods={})
    if args.integration:
        report["integration"] = args.integration
    contexts = []
    for method in ("graph", "markdown", "cached"):
        command = [sys.executable, "-B", __file__, "--worker", method, "--repeats", str(args.repeats)]
        if method == "graph" and args.integration is not None:
            command.extend(["--integration", args.integration])
        output = subprocess.check_output(command)
        data = json.loads(output)
        direct = data.pop("direct")
        if direct:
            if args.contexts:
                args.contexts.mkdir(parents=True, exist_ok=True)
                (args.contexts / "direct.json").write_text(json.dumps(direct, ensure_ascii=False), encoding="utf-8")
            direct["context_tokens"] = len(enc.encode_ordinary(direct.pop("context")))
            report["direct_impact"] = direct
        contexts.append([row["context"] for row in data["results"]])
        if args.contexts:
            args.contexts.mkdir(parents=True, exist_ok=True)
            (args.contexts / f"{method}.json").write_text(json.dumps(
                [{k: row[k] for k in ("question", "context")} for row in data["results"]],
                ensure_ascii=False, indent=2), encoding="utf-8")
        totals = [sum(v) for v in zip(*(r["samples"] for r in data["results"]), strict=True)]
        data["median_suite_ms"] = round(median(totals), 3)
        data["setup_ms"] = round(data["setup_ms"], 3)
        for row in data["results"]:
            row["median_ms"] = round(median(row.pop("samples")), 3)
            if "packets" in row:
                files = [Path(p) for p in row.pop("packets")]
                row["packet_tokens"] = sum(len(enc.encode_ordinary(p.read_text(encoding="utf-8"))) for p in files)
            for key in ("context", "full"):
                row[key+"_tokens"] = len(enc.encode_ordinary(row.pop(key)))
        for key in ("context_tokens", "full_tokens", "packet_tokens"):
            if key in data["results"][0]:
                data[key] = sum(row[key] for row in data["results"])
        report["methods"][method] = data
    a, b, cached = report["methods"].values()
    report["identical_excerpts"] = [x == y == z for x,y,z in zip(*contexts, strict=True)]
    report["matching_references"] = [
        bool(x["refs"]) and x["refs"] == y["refs"] == z["refs"]
        for x, y, z in zip(a["results"], b["results"], cached["results"], strict=True)]
    print(json.dumps(report, indent=2))
    if not all(report["matching_references"] + report["identical_excerpts"]):
        raise SystemExit("Retrieval parity failed")


if __name__ == "__main__":
    main()
