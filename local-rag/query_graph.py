"""Read-only Shadowdark Core queries for the fixed benchmark intents."""
import ladybug
from build_database import OPTIONS, database_path, encode, fingerprints

# The labels and filters are supplied by the benchmark, not inferred by an LLM.
MECHANICS = """
MATCH (n:Entity)-[:SUBJECT_OF]->(a:Assertion)-[c:CITATION]->(p:Passage)
WHERE n.label=$label AND a.book='SD' AND p.book='SD' AND c.selected
AND NOT a.citation_defect AND a.semantic_warning=''
AND ($kind='' OR a.edge_type=$kind) AND ($aspect='' OR a.aspect=$aspect)
AND ($unit='' OR p.unit_type=$unit)
RETURN DISTINCT p.section, p.page_start, p.page_end, p.text ORDER BY p.section
"""
FAMILY = """
MATCH (family:Passage)-[:PARENT_OF]->(p:Passage)
WHERE family.book='SD' AND family.section=$family AND p.book='SD' AND p.unit_type='monster'
RETURN p.section,p.page_start,p.page_end,p.text ORDER BY p.section
"""
IMPACT = """
MATCH (n:Entity)-[:SUBJECT_OF|OBJECT_OF]->(a:Assertion)-[c:CITATION]->(p:Passage)
WHERE n.label=$label AND a.book='SD' AND p.book='SD' AND c.selected
RETURN DISTINCT p.id,p.section,p.page_start,p.page_end,p.text
"""
MENTIONS = """
MATCH (p:Passage)
WHERE p.book='SD' AND p.unit_type <> 'front_matter' AND lower(p.text) CONTAINS $term
RETURN p.id,p.section,p.page_start,p.page_end,p.text
"""


class Reader:
    def __init__(self, integration=None):
        self.db = ladybug.Database(database_path(integration), read_only=True, **OPTIONS)
        self.conn = ladybug.Connection(self.db)
        if integration is not None:
            try:
                pins = fingerprints()
                stored = self.conn.execute("MATCH (s:Snapshot) RETURN s.inputs").get_all()
                if (f"rulesets/shadowdark/manifests/{integration}.json" not in pins
                        or stored != [[encode(pins)]]):
                    raise ValueError(f"Database does not match live integration {integration}")
            except Exception:
                self.close()
                raise

    def fetch(self, intent, label):
        if intent in ("impact", "direct"):
            hits = self.conn.execute(IMPACT, {"label": label}).get_all()
            if intent == "impact":
                hits.extend(self.conn.execute(MENTIONS, {"term": label.lower()}).get_all())
            return sorted({pid: row for pid, *row in hits}.values())
        if intent == "attacks":
            return self.conn.execute(FAMILY, {"family": label.upper()}).get_all()
        params = {"label": label, "kind": {"failure": "TRIGGERS", "spell": "CLASSIFIED_AS"}.get(intent, ""),
                  "aspect": "sustained duration" if intent == "focus" else "",
                  "unit": "spell" if intent == "focus" else ""}
        return self.conn.execute(MECHANICS, params).get_all()

    def close(self):
        self.conn.close()
        self.db.close()
