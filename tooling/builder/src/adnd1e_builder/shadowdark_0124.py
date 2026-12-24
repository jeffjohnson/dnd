"""Project DEC-2026-0124 against the pinned Shadowdark release without live edits."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
import yaml
from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
from adnd1e_integrator.release_cleanup import verify_historical_core
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry, RegistryRow, read_csv_rows
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, preflight_create_only

ROOT = Path(__file__).resolve().parents[4]
SD = "rulesets/shadowdark"
KEY = "DEC-2026-0124"
DEC = f"{SD}/escalations/decisions/{KEY}.yaml"
PIN = "sha256:e451d7e95c11a2aba813288a64eea654e9a8eeb41315f20924bf9726f21c791f"
GID = f"GUP-MIG-{KEY}-r01"
GUP = ROOT / f"books/shadowdark/sd/artifacts/gup/{GID}.yaml"
REPORT = ROOT / f"build/reports/{GID}.validation.json"
BASE = f"{SD}/manifests/INT-20261222-003.json"
REDIRECTS = f"{SD}/registries/identity_redirects.yaml"
REG = f"{SD}/registries/nodes.csv"
EDGES = f"{SD}/canonical/edges_master.csv"
OLD, WATER, WEAPON = "spell_control_weather", "spell_control_water", "item_weapon"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def inputs():
    raw = (ROOT / DEC).read_bytes()
    require(digest(raw) == PIN, "Decision drift")
    doc = yaml.safe_load(raw)
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update(doc["baseline"])
    pins[DEC] = PIN
    verify_inputs(ROOT, pins)
    signed_path = "books/shadowdark/sd/jsonl/validations/sd-steward-intake/r01.json"
    verify_historical_core(ROOT)
    release = json.loads((ROOT / signed_path).read_bytes())
    source = release["passages"]
    require(pins[source["path"]] == source["checksum"], "Passage drift")
    passages = {p["passage_id"]: p["text"] for p in map(json.loads, (ROOT / source["path"]).read_text().splitlines())}
    for d in doc["display_rebuild"].values():
        require(d["excerpt"] in passages[d["passage_id"]].splitlines(), d)
    redirects = yaml.safe_load((ROOT / REDIRECTS).read_bytes())["redirects"]
    require({r["from_id"]: r["to_id"] for r in redirects}.get(OLD) == WATER, "Redirect drift")
    return doc, pins


def reconcile(graph, registry, displays):
    before = [r.values.copy() for r in registry.rows]
    nodes = {n["id"]: n for n in graph.nodes}
    incoming = Counter(e["target_id"] for e in graph.edges)
    outgoing = Counter(e["source_id"] for e in graph.edges)
    degrees = incoming + outgoing
    require(len(graph.edges) == 1967 and len(nodes) == 762 and nodes.keys() == degrees.keys(), "Endpoint drift")
    require(len(registry.ids) == len(before) == 1056 and nodes.keys() - registry.ids == {WATER, WEAPON}
            and OLD not in degrees, "Retired endpoint or destination conflict")
    row = next(r for r in registry.rows if r.values["id"] == OLD)
    require(row.values == dict(id=OLD, label="Control Weather", kind="spell", degree="2", roles="", subtype=""), OLD)
    row.values = dict(id=WATER, label="Control Water", kind="spell", degree="5", roles="", subtype="")
    # DEC requires an in-place replacement and a final appended row, bypass sorted insertion.
    registry.rows.append(RegistryRow(dict(id=WEAPON, label="Weapons", kind="category", degree="42", roles="", subtype="")))
    changes, labels = {}, {}
    for r in registry.rows:
        v = r.values
        i = v["id"]
        if i not in nodes:
            require(v["degree"] == "0", i)
            continue
        n = nodes[i]
        require((int(n["in_degree"]), int(n["out_degree"]), int(n["degree"])) ==
                (incoming[i], outgoing[i], degrees[i]), i)
        if int(v["degree"]) != degrees[i]:
            changes[i] = dict(before=int(v["degree"]), after=degrees[i], incoming=incoming[i], outgoing=outgoing[i])
            v["degree"] = str(degrees[i])
        if v["label"] != n["label"]:
            d = displays[i]
            require((n["label"], v["label"]) == (d["canonical"], d["registry"]), i)
            labels[i] = dict(before=n.copy(), evidence=d)
            n["label"] = v["label"]
            labels[i]["after"] = n.copy()
    require(len(registry.ids) == 1057 and not nodes.keys() - registry.ids and OLD not in registry.ids
            and labels.keys() == displays.keys(), "Incomplete reconciliation")
    report = read_csv_rows(ROOT / "reports/SHADOWDARK_REGISTRY_DEGREES_INT-20261222-003.csv")
    require(len(report) == 222 and changes == {
        r["node_id"]: dict(before=int(r["registry_degree"]), after=int(r["canonical_degree"]),
                           incoming=int(r["incoming"]), outgoing=int(r["outgoing"])) for r in report}, "Recount drift")
    return dict(registry_before=before, registry_after=[r.values for r in registry.rows],
                degree_projection=changes, display_projection=labels)


def project():
    doc, pins = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    projection = reconcile(graph, registry, doc["display_rebuild"])
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    expected = json.loads(paths.graph_json.read_bytes())
    for n in expected["nodes"]:
        if n["id"] in doc["display_rebuild"]:
            n["label"] = doc["display_rebuild"][n["id"]]["registry"]
    require(expected == graph.to_graph_json(), "Graph parity")
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        validator = jsonschema.Draft202012Validator(json.loads(
            (ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes()))
        for record in expected[key]:
            validator.validate(record)
    with TemporaryDirectory() as tmp:
        staged = CanonicalPaths(Path(tmp), "shadowdark")
        staged.registry.parent.mkdir(parents=True)
        registry.save(staged.registry)
        graph.save(staged)
        require(read_csv_rows(staged.registry) == projection["registry_after"], "Registry serialization")
        require(staged.edges.read_bytes() == paths.edges.read_bytes(), "Edge mutation")
        projection["projected_checksums"] = {str(p.relative_to(tmp)): digest(p.read_bytes())
                                             for p in (staged.registry, staged.nodes, staged.graph_json)}
    projection["projection_checksums"] = {k: digest(json_bytes(v)) for k, v in projection.items()
                                           if k != "projected_checksums"}
    return doc, pins, projection


def outputs(projection, tests):
    doc, pins, details = projection
    require(tests.get("ran") and tests.get("passed"), "Builder tests failed")
    provenance = dict(
        builder_tool=TOOL_NAME, builder_version=TOOL_VERSION, test_result=tests,
        decision_inputs=[dict(id=KEY, path=DEC, checksum=PIN)],
        canonical_source=EDGES, canonical_checksum=pins[EDGES], canonical_rows_read=1967,
        registry_source=REG, registry_checksum=pins[REG], registry_rows_read=1056,
        integrated_baseline=BASE, integrated_baseline_checksum=pins[BASE],
        identity_redirects_source=REDIRECTS, identity_redirects_checksum=pins[REDIRECTS],
    )
    envelope = {k: doc[k] for k in ("schema_version", "constitution_version", "ruleset_id", "book_id",
                                    "source_id", "packet_id", "revision", "supersedes")}
    report = json_bytes(dict(**envelope, gup_id=GID, inputs=pins, input_provenance=provenance,
                             test_result=tests, findings=[], graph_invariants="passed",
                             signed_sd_replay="1.8 historical manifest verified", **details))
    changes = [dict(csv_row=i, before=a, after=b) for i, (a, b) in enumerate(zip(
        details["registry_before"] + [None], details["registry_after"], strict=True), 2) if a != b]
    require(len(changes) == 224, "Unexpected changed registry rows")
    gup = dict(
        **doc["approved_plan"], id=GID, status="proposed", schema_version="1.0", constitution_version="1.9",
        revision=1, supersedes=None, provenance=provenance,
        validation_report=str(REPORT.relative_to(ROOT)), validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0), findings=[], unresolved_escalations=[], approval_ready=True,
        registry_changes_audit=changes,
        **{k: v for k, v in details.items() if not k.startswith("registry_")},
        mechanical_coverage=[dict(source_ref=KEY, effect="Registry and derived node metadata only",
                                  disposition="excluded", basis="All 1967 assertions and their evidence remain unchanged.")],
        handoff=dict(next_role="reviewer", readiness="ready", blocking_ids=[],
                     reason="Verify the pinned registry reconciliation and both derived node views before approval."),
    )
    return [Output(REPORT, report), Output(GUP, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark"))]


def validate_plan(gup, projection):
    expected = outputs(projection, gup["provenance"]["test_result"])
    require(gup == yaml.safe_load(expected[-1].content), "GUP differs from pinned projection")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    validate_plan(yaml.safe_load(files[-1].content), projection)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    companions = [GUP.with_suffix(s) for s in (".edges.csv", ".pending.csv", ".blocked.csv", ".nodes.csv")]
    if create:
        preflight_create_only([f.path for f in files] + companions, GID)
        publish(ROOT, files, companions=companions, expected_inputs=projection[1])
    require(not any(p.exists() for p in companions), "Unexpected companion")
    for f in files:
        require(f.path.read_bytes() == f.content, f.path)
        print(f.path.relative_to(ROOT), digest(f.content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests
        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads(REPORT.read_bytes())["test_result"]
    finish(projection, tests, args.publish)
