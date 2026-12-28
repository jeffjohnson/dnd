# Mechanical Relationship Graph Agents

A repository-first, multi-agent pipeline for building mechanical relationship graphs from tabletop role-playing game literature.

## Workstation setup

Run `./bootstrap-mcp` to build and test local source retrieval and register the
Shadowdark and BECMI servers with Codex. See [Resume on another workstation](RESUME.md)
for prerequisites, the current handoff and branch transfer instructions.

## Roles

The Architect governs shared contracts and ruleset-specific ontology. Six other roles operate two workflows.

| Workflow | Role | Responsibility |
|---|---|---|
| Passage ingestion | [Ingestor](agents/ingestor/INSTRUCTIONS.md) | Map source boundaries, convert and check JSONL |
| Passage ingestion | [Validator](agents/validator/INSTRUCTIONS.md) | Independently review source fidelity and sign off on a passage release |
| Graph | [Analyst](agents/analyst/INSTRUCTIONS.md) | Assemble a logical analysis packet from approved passages and propose a GUR |
| Graph | [Builder](agents/builder/INSTRUCTIONS.md) | Compile a schema-valid GUP |
| Graph | [Graph Reviewer](agents/reviewer/INSTRUCTIONS.md) | Independently review graph assertions and approve graph bundles |
| Graph | [Integrator](agents/integrator/INSTRUCTIONS.md) | Apply approved changes transactionally |

Use [manual handoffs](contracts/PASSAGE_INGESTION.md). Graph Reviewer keeps the ID `reviewer`. Only the Validator signs off on JSONL. Approved passages can also feed retrieval independently of the graph.

## Namespace model

Repository data is organized by compatible **ruleset**, then by source **book**:

```text
books/<ruleset-id>/<book-id>/...
schemas/<ruleset-id>/books/<book-id>/...
rulesets/<ruleset-id>/...
```

A ruleset is the graph and ontology shared by a compatible body of literature. For example, `adnd1e` may include the PHB, DMG, Monster Manual, Unearthed Arcana, and later compatible AD&D 1e publications.

A book workspace contains source files and intermediate artifacts for one work. It does not own a separate graph. Approved work from every book is integrated into the ruleset-wide canonical graph.

## Start here

The [passage ingestion runbook](tooling/common/ingestion/README.md) covers structure proposals, conversion, independent validation and packet selection.

1. Read `REPOSITORY_STRUCTURE.md`.
2. Initialize each console with one file under `agents/<role>/INSTRUCTIONS.md`.
3. Assign the agent a repository task containing `ruleset_id`, `book_id`, `source_id`, and `packet_id` as applicable.
4. Keep decisions and state in repository artifacts, not chat history.

## Initial ruleset

`adnd1e` is initialized with four book workspaces:

- `phb`
- `dmg`
- `mm`
- `ua`

The prior combined dump is preserved under `migrations/adnd1e/legacy-import/`. It is not yet canonical under Constitution v1.2.
