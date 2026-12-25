"""Trusted preparer exports a scoped blind-reader bundle from verified sources."""
import argparse
import hashlib
import json
from pathlib import Path

from source_rag import Sources

parser = argparse.ArgumentParser()
parser.add_argument("scope", type=Path, help="Ordered passage IDs, one per line")
parser.add_argument("output", type=Path, help="New bundle path")
args = parser.parse_args()
raw = args.scope.read_bytes()
scope = raw.decode("utf-8").splitlines()
if not scope or any(not x or x != x.strip() for x in scope) or len(scope) != len(set(scope)):
    parser.error("Scope must contain unique, nonempty passage IDs")
sources = Sources()
try:
    rows = [sources.lookup(key) for key in scope]
    payload = json.dumps({"scope": scope, "passages": rows}, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    sources.check()
    with args.output.open("xb") as output:
        output.write(payload)
    print(json.dumps({"bundle_sha256": hashlib.sha256(payload).hexdigest(),
                      "scope_sha256": hashlib.sha256(raw).hexdigest(),
                      "source_snapshot": sources.snapshot, "passages": len(rows)}))
finally:
    sources.close()
