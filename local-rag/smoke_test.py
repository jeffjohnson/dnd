"""Verify LadybugDB persistence and Cypher traversal with temporary test data."""
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import ladybug


def main():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "sample.lbug"
        options = dict(buffer_pool_size=128 * 1024**2, max_num_threads=2)
        with ladybug.Database(path, **options) as db, ladybug.Connection(db) as conn:
            conn.execute("CREATE NODE TABLE Rule(id STRING PRIMARY KEY)")
            conn.execute("CREATE NODE TABLE Passage(id STRING PRIMARY KEY, page INT64)")
            conn.execute("CREATE REL TABLE CITES(FROM Rule TO Passage)")
            conn.execute("CREATE (:Rule {id: 'sample'})-[:CITES]->(:Passage {id: 'p1', page: 7})")
        with ladybug.Database(path, read_only=True, **options) as db, ladybug.Connection(db) as conn:
            result = conn.execute(
                "MATCH (r:Rule)-[:CITES]->(p:Passage) RETURN r.id, p.id, p.page"
            )
            if not result.has_next() or result.get_next() != ["sample", "p1", 7] or result.has_next():
                raise RuntimeError("Unexpected result after reopening the database")
    print(f"LadybugDB {version('ladybug')} passed the write, reopen and traversal test.")


if __name__ == "__main__":
    main()
