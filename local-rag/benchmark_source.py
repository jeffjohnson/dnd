"""Offline source lookup experiment apart from tiktoken's initial encoding cache."""
import json
from statistics import median
from time import perf_counter

import tiktoken

from source_rag import ROOT, Sources, digest, encode, require

KEYS = (
    "shadowdark:SD:gameplay:luck-tokens",
    "shadowdark:CS1:characters:witch",
    "shadowdark:CS3:characters:seer-class",
    "shadowdark:SD:gameplay:resting:campfire",
)


def main():
    tokenizer = tiktoken.get_encoding("o200k_base")
    start = perf_counter()
    db = Sources()
    report = {"startup_ms": round(1000 * (perf_counter() - start), 2),
              "snapshot": db.snapshot, "encoding": tokenizer.name, "cases": []}
    try:
        for key in KEYS:
            row = db.rows[key]
            folder = ROOT / "books/shadowdark" / row["book_id"] / "packets/incoming"
            packet = (folder / row["source_file"]).read_bytes()
            require(digest(packet) == row["source_sha256"], "Stale source packet")
            result = db.get(key, length=8000)
            require(result["next_start"] is None and result["text"] == row["text"], "Incomplete passage")
            report["cases"].append({"id": key,
                "file_tokens": len(tokenizer.encode_ordinary(packet.decode())),
                "response_tokens": len(tokenizer.encode_ordinary(encode(result)))})
        for metric in ("file_tokens", "response_tokens"):
            report[metric] = sum(r[metric] for r in report["cases"])
        report["median_ms"] = {}
        for name, call in (("get", lambda: db.get(KEYS[0])),
                           ("phrase", lambda: db.search("luck token", mode="phrase")),
                           ("literal", lambda: db.search("luck token"))):
            times = []
            for _ in range(100):
                start = perf_counter()
                encode(call())
                times.append((perf_counter() - start) * 1000)
            report["median_ms"][name] = round(median(times), 3)
        print(json.dumps(report, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
