"""Approved BECMI source retrieval. Historical readings stay outside the text index."""
from contextlib import ExitStack
import json

import ladybug
from build_database import HERE, OPTIONS, ROOT
from rc_database import BASE, SOURCE, checksum
from source_rag import Sources, digest, encode, require, stamp

REV = "r04"
APPROVAL = "sha256:70f3e7f43fadd4239fc9643490e948eb283934e826d494b186c58d52a70e2598"
METADATA = "sha256:25af39f2532b3debf8557be84491d6a9e2fd50bd78c5f5b0d573c74eaeccac84"
DATABASE = HERE / "databases" / f"basicdnd-rc-{REV}.lbug"


class RCSources(Sources):
    def __init__(self, database=DATABASE):
        folder = BASE / "jsonl/candidates" / SOURCE / REV
        approval = BASE / "jsonl/validations" / SOURCE / (REV + ".json")
        passages = folder / "passages.jsonl"
        metadata = folder / "passage_metadata.jsonl"
        self.files = {p: stamp(p) for p in (database, approval, passages, metadata)}
        require(checksum(approval) == APPROVAL, "RC approval changed")
        record = json.loads(approval.read_bytes())
        require(record["review"]["disposition"] == "approved", "Unapproved RC")
        pins = {approval: APPROVAL, passages: record["passages"]["checksum"], metadata: METADATA}
        require(all(checksum(p) == pin for p, pin in pins.items()), "RC release changed")
        with ExitStack() as stack:
            db = stack.enter_context(ladybug.Database(database, read_only=True, **OPTIONS))
            self.conn = stack.enter_context(ladybug.Connection(db))
            release, = self.conn.execute("MATCH (r:Release) RETURN r.id,r.pins").get_all()
            stored = json.loads(release[1])
            require(release[0] == REV and all(stored.get(str(p.relative_to(ROOT))) == v
                    for p, v in pins.items()), "Wrong RC database release")
            # Verify the exact properties used by the server before indexing in book order.
            data = self.conn.execute("MATCH (p:Passage) RETURN p.id,p.passage_json,p.metadata_json").get_all()
            keyed = {k: (p, m) for k, p, m in data}
            require(len(keyed) == len(data) == record["counts"]["passages"], "RC count mismatch")
            self.rows, self.details, self.meta_hash = {}, {}, {}
            with passages.open() as primary, metadata.open() as companion:
                for a, b in zip(primary, companion, strict=True):
                    key = json.loads(a)["passage_id"]
                    raw, auxiliary = keyed.pop(key)
                    require((raw, auxiliary) == (a.rstrip("\n"), b.rstrip("\n")), "RC database drift")
                    row, meta = json.loads(raw), json.loads(auxiliary)
                    require(meta["passage_id"] == key and meta["text_sha256"] == digest(row["text"].encode()),
                            "RC metadata mismatch")
                    self.rows[key] = row
                    self.meta_hash[key] = digest(auxiliary.encode())
                    self.details[key] = {"pages": meta["pages"], "errata_ids": list(meta["errata"]),
                                         **({"spell": meta["spell"]} if meta.get("spell") else {})}
            require(not keyed, "Unexpected RC records")
            self.ids = list(self.rows)
            self.books = {"rc": {"count": len(self.ids), "sha256": pins[passages][7:],
                                 "metadata_sha256": METADATA[7:], "validation": APPROVAL, "revision": REV}}
            self._index()
            stack.callback(self.db.close)
            self.stack = stack.pop_all()

    def close(self):
        self.stack.close()

    def _page(self, matches, spec, limit, cursor):
        result = super()._page(matches, spec, limit, cursor)
        for hit in result["results"]:
            hit.update(self.details[hit["id"]])
        return result

    def get(self, key, start=0, length=2400):
        return {**super().get(key, start, length), **self.details[key]}

    def search(self, query="", mode="literal", field="text", page=None, unit=None,
               optional=None, tradition=None, level=None, section=None, erratum=None,
               limit=6, cursor=None):
        spec = [query, mode, field, page, unit, optional, tradition, level, section, erratum]
        results = []
        for hit in self._matches(query, mode, field, "rc", None, unit):
            key = hit["id"]
            detail = self.details[key]
            spell = detail.get("spell", {})
            if ((page is not None and page not in detail["pages"])
                    or (optional is not None and optional != hit["optional"])
                    or (tradition is not None and tradition != spell.get("tradition"))
                    or (level is not None and level != spell.get("level"))
                    or (section is not None and section.casefold() != self.rows[key]["section"].casefold())
                    or (erratum is not None and erratum not in detail["errata_ids"])):
                continue
            results.append(hit)
        return self._page(results, ["search", *spec], limit, cursor)

    def metadata(self, key, full=False, start=0, length=4000):
        self.lookup(key)
        raw, = self.conn.execute("MATCH (p:Passage {id:$key}) RETURN p.metadata_json",
                                 {"key": key}).get_next()
        require(digest(raw.encode()) == self.meta_hash[key], "Changed client metadata")
        meta = json.loads(raw)
        if not full:
            return {"snapshot": self.snapshot, "id": key, "text_sha256": meta["text_sha256"],
                    "optionality_basis": meta["optionality_basis"], "errata": meta["errata"],
                    "changes": [dict(c, block_id=b["block_id"]) for b in meta["blocks"] for c in b["changes"]]}
        require(0 <= start < len(raw) and 1 <= length <= 8000, "Invalid metadata window")
        end = start + length
        return {"snapshot": self.snapshot, "id": key, "start": start, "json": raw[start:end],
                "next_start": end if end < len(raw) else None, "sha256": self.meta_hash[key]}
