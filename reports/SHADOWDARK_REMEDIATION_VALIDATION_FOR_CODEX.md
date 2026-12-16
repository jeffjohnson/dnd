# AGY Independent Validation — Shadowdark Remediation Round 1

**Date:** 2026-12-15  
**Scope:** Read-only adversarial validation of Codex Round-1 implementation, evidence sidecar, and 11-row + table-split preview (`reports/SHADOWDARK_GRAPH_REMEDIATION_PLAN.md`, `reports/SHADOWDARK_REMEDIATION_PREVIEW.json`, `rulesets/shadowdark/cross-book/assertion_evidence.jsonl`).  
**Verdict:** **PASS WITH ONE PRE-MIGRATION BLOCKER (D01 vs. `test_sd_013`) + TWO MINOR HARDENING ITEMS.** The Round-1 tooling, assertion identity unification, 30 shared-tier lookups, and table-path scoping are solid and independently verified. Do **not** apply the 5 `D01` override edits to canonical until `test_sd_013_overrides_have_general_rule_id` is reconciled against Integrator Invariant 19.

---

## 1. Independent Verification Matrix

| Claim / Area | Verdict | Independent Evidence |
|---|---|---|
| Canonical & registry untouched | **PASS** | `git status --short rulesets/shadowdark/canonical rulesets/shadowdark/registries` is empty. SHA-256 unchanged: `edges_master.csv` (`b6d6781a…`), `nodes_master.csv` (`8c21e68e…`), `registries/nodes.csv` (`9d985e99…`). |
| Assertion identity (`assertions.py`) | **PASS** | `0` mismatches across all **1,809** Shadowdark rows across Builder (`duplicates.assertion_key`), Integrator (`invariants.assertion_key`), and Linker (`link_edges.assertion_key`), for both 1-arg and explicit `"shadowdark"` calls (`1,809` unique keys). Zero drift on AD&D 1e (`5,179` rows) and Basic D&D (`754` rows). Fallback codes match `rulesets/shadowdark/registries/books.yaml` (6/6) with zero overlap against AD&D/RC. `SYMMETRIC_EDGE_TYPES` = `{'ALTERNATIVE_TO'}` across all tools. |
| Published Core citations preserved | **PASS** | `link_edges.py` reproduces `books/shadowdark/sd/jsonl/edge_passage_links.jsonl` (`0a5f2f74…`, all **1,393** SD `assertion_id`s) and `edge_link_report.json` (`25bafc48…`) byte-for-byte. |
| Shared spell tiers (`retrieval.py` + `assertion_evidence.jsonl`) | **PASS** | `retrieval.py check` passes (`OK: 41 evidence records for 10 shared tiers` with full SD + CS1 source replay). All **30** lookups pass (`SD` alone, `CS1` alone, both); `SD` alone never grants Witch; `spell_shapechange` surfaces the SD p. 70 Tier 1 conflict when `SD` is enabled and omits it for `CS1` alone. |
| Ambiguous table paths (`retrieval.py`) | **PASS** | Independently verified across all `tbl_*` nodes in `edges_master.csv`: **only** those 5 tables (`tbl_wind`, `tbl_{low,mid,high,epic}_stakes`, 24 total edges) span multiple books, and **only** those 4 starts (`rule_sea_travel`, `rule_travel_in_the_sands`, `rule_wizards_and_thieves`, `tbl_pit_fight_stakes`) enter them. Verified CLI & API: `rule_sea_travel` → 6 CS3 wind paths, `rule_travel_in_the_sands` → 4 CS2 wind + 3 CS2 temp paths, `rule_wizards_and_thieves` → 0 carousing paths, `tbl_pit_fight_stakes` → 4 CS2 carousing paths. |
| 11-row preview & table-split proposal | **PASS*** | `preview_remediation.py` reproduces `reports/SHADOWDARK_REMEDIATION_PREVIEW.json` byte-for-byte (no apply mode). All 11 before/after rows verified against JSONL passages, preserving `assertion_id` on all 11 rows; Invariant 19 drops `5 → 0`; `core_degree` deltas match `Degrees(..., tier2_enabled=False)`; projected Core linker yields `1,397` SD edges (`222` defects, `0` on the 5 moved tiers). All 10 proposed split table IDs have zero collisions against `nodes_master.csv` + `registries/nodes.csv` and cover all 24 edges. *See Blocker #1 below for `D01`.* |
| Test suites & 3 unrelated failures | **PASS** | `tooling/tests`: **67/67 passed** (incl. 11 new remediation tests). Reviewer regressions: **35/35 passed**. Integrator (`test_invariants` 27 + `test_vocabulary` 20): **47/47 passed**. Builder (`test_builder_tooling_audit` 19 + `test_duplicates` 13 + `test_migration` 14 + `test_shadowdark_ancestry` non-`jsonschema` 89): **135/135 passed** (25 `jsonschema` subtests skipped/errored only because this Linux env lacks `jsonschema`). Confirmed the 3 unrelated failures (`BasicdndCliCompileCase` asserting `not canonical.exists()`, and `test_admission.TestAnyOtherUnreadableReview`) predate Codex's work. |

---

## 2. Findings to Address Before Canonical Migration

### F1 — [BLOCKER before applying `D01`] Direct contradiction between `D01` preview edits and Reviewer regression `test_sd_013_overrides_have_general_rule_id`
- **Where:** `reports/SHADOWDARK_REMEDIATION_PREVIEW.json` (lines 729, 854, 903, 1043, 1077 — clearing `general_rule_id` to `""`) vs. `tooling/reviewer/tests/test_remediation_regressions.py:310-320` (`test_sd_013_overrides_have_general_rule_id`).
- **Why both passed today:** `test_remediation_regressions.py` ran against the **unmodified** canonical `graph.json` (where `general_rule_id == target_id` is still populated), while `preview_remediation.py` ran Integrator `invariants.check()` against the **projected** edges (where `general_rule_id == ""`).
- **Impact:** Applying the 5 `D01` edits from the preview to canonical will immediately fail `test_sd_013_overrides_have_general_rule_id`, which asserts:
  ```python
  self.assertTrue(len(e.get("general_rule_id", "")) > 0)
  self.assertEqual(e["general_rule_id"], e["target_id"])
  ```
- **Action required:** Resolve with Architect/Reviewer before canonical migration: either **Invariant 19 wins** (clear `general_rule_id` on `pass=1` `OVERRIDES` and update/retire `test_sd_013` to assert `target_id` + `supersession_basis` instead), or **`SD-013` wins** (populate `registries/general_rules.json` and migrate those rows to `pass=2`).

### F2 — [MINOR — Code Hardening] `rules_retrieval.py` relies on implicit `sys.path` mutation from `adnd1e_builder/__init__.py`
- **Where:** `tooling/builder/src/adnd1e_builder/rules_retrieval.py:16` (`from shadowdark import retrieval as sd_retrieval`).
- **Issue:** `rules_retrieval.py` does not add `tooling/common` to `sys.path`. It succeeds only because importing `adnd1e_builder` triggers `__init__.py` → `compiler.py` → `duplicates.py`, which runs `sys.path.insert(0, ".../tooling/common")`. Direct module loading (e.g., `importlib.util.spec_from_file_location`) raises `ModuleNotFoundError: No module named 'shadowdark'`.
- **Suggested fix:** Add a guarded `common_dir` path check in `rules_retrieval.py` (and guard `if common_dir not in sys.path:` in `duplicates.py` and `invariants.py` to avoid duplicate `sys.path` entries).

### F3 — [MINOR — Defense-in-Depth] `lookup_tier()` does not verify all `support` records agree on `observed_tier`
- **Where:** `tooling/common/shadowdark/retrieval.py:195-200`.
- **Issue:** `lookup_tier()` checks that `hits` share one `assertion_id` and returns `support[0]["observed_tier"]`. If synthetic or tampered `records` passed directly to `lookup_tier()` contain two `role == "support"` entries with differing `observed_tier` values (e.g., `2` and `3`), it silently returns `2`. (Already prevented on disk reads by `verified_snapshot()`, so low risk.)
- **Suggested fix:** Add `if len({r["observed_tier"] for r in support}) != 1: raise ValueError(f"Conflicting supporting tiers for {spell_id}")`.

### F4 — [OPERATIONAL NOTE] Atomic sidecar rebuild & downstream test updates during migration
1. **Atomic rebuild on 11-row migration:** When the approved update bundle lands in `rulesets/shadowdark/canonical/`, regenerate `rulesets/shadowdark/cross-book/assertion_evidence.jsonl` (`retrieval.py build` — updating `snapshot_sha256` and moving the 5 `G01` `primary` flags from `CS1` to `SD`) **and** `books/shadowdark/sd/jsonl/edge_passage_links.jsonl` (`1,393 → 1,397` SD edges) in the same release. Otherwise `verified_snapshot()` fails closed as designed.
2. **Future `table_split_proposal` impact:** Splitting the 5 colliding tables into 10 increases canonical nodes `737 → 742`; `tooling/reviewer/tests/test_november6_audit_regressions.py` hardcodes `737` in `test_replay_01` (line 220) and `test_exp_01` (line 244), so update those alongside any approved table split.
3. **Perf note:** `RulesRetrievalEngine._shadowdark_snapshot()` runs full SD + CS1 markdown source replay on every query call (~1–2s/call). Safe and fail-closed for low-volume checks; worth noting if callers later run batch queries.

---

## 3. Follow-Up Recheck & Sign-Off (2026-12-15)

**Verdict: APPROVED — READY FOR GOVERNANCE / CANONICAL MIGRATION.** All four Round-1 findings (F1–F4) are resolved and independently verified. Canonical files and registries remain untouched.

| Finding | Status | Verification |
|---|---|---|
| **F1** (`D01` vs. `SD-013`) | **RESOLVED** | Constitution §§5 & 7 + Invariants 18–20 confirm `general_rule_id` is forbidden on pass-1 overrides. `test_sd_013_overrides_resolve_targets_and_basis` now checks all 5 known overrides' `(source, target, aspect, supersession_basis)` and endpoint resolution, and runs directly against the Integrator's in-memory projected rows inside `test_shadowdark_remediation.py:215-222`. Legacy writer in `batch_4a_taxonomy_migration.py` cleaned up (not run). |
| **F2** (Standalone import) | **RESOLVED** | Guarded `_COMMON not in sys.path` added in `rules_retrieval.py`, `duplicates.py`, and `invariants.py`. Standalone `importlib` load verified in isolated interpreter (`python3 -I -B`) and covered by `test_standalone_retrieval_import`. |
| **F3** (`lookup_tier` conflict) | **RESOLVED** | `retrieval.py:200-203` rejects disagreeing supporting tiers in both orders; verified directly and via `test_disagreeing_support_is_rejected_in_either_order`. |
| **F4** (Release staging) | **RESOLVED** | Staged atomic rebuild procedure (`assertion_evidence.jsonl` + Core links/report) and future `737 → 742` `REPLAY-01`/`EXP-01` update documented in `SHADOWDARK_GRAPH_REMEDIATION_PLAN.md`; live Core links pinned by `test_published_core_evidence_matches_this_release`. |

**Rerun verification:** `retrieval.py check` OK (`41` records / `10` tiers); `preview_remediation.py` diff empty; `tooling/tests` **70/70** OK; Reviewer regressions **35/35** OK; Integrator `invariants + vocabulary` **47/47** OK.

