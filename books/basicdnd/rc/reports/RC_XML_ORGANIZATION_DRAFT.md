# Rules Cyclopedia XML — preliminary topical organization

28 December 2026 · Ingestor · basicdnd / rc · Whole book, no graph packet

**Preliminary organization only.** This is a planning aid. No passage release, structure manifest, ID allocation or graph decision is implied. Recheck the outline against the final XML before conversion.

[Browse the draft topic index](RC_XML_TOPIC_INDEX_DRAFT.csv) · [Errata lookup by use](RC_XML_ERRATA_INDEX_DRAFT.csv) · [Prior partial Markdown review](../jsonl/validations/rc-steward-intake/r01.json)

## Retrieval design

Keep a single reading-order chain for RC. Use the chapter, topic and named unit as the context header. Provide topic navigation as a second view over the same passages. A saving throw lookup, for example, should find the procedure and the applicable class tables without copying every table into the procedure. Allow the caller to fetch related material separately and cite its original pages. Keep this book in Basic D&D even when the conversion appendix discusses AD&D.

| Topic view | Printed pages | Proposed retrieval units |
|---|---|---|
| Orientation | 1–5 | Cover, contents, credits and introduction. Keep navigational material distinct from rules. |
| Creating a character | 6–12 | Each creation step with associated adjustments and exceptions |
| Classes | 13–31 | Class overview, restrictions, features, advancement and saving throw tables |
| Magic | 32–61 | Casting procedures, list tables, tradition, level and individual spell |
| Equipment | 62–74 | Price lists and named equipment, weapons, armor, transport and siege gear |
| Weapon mastery and skills | 75–86 | Training, choices, mastery tables and individual skills |
| Travel and encounters | 87–101 | Movement, encounter procedure, surprise, reactions, pursuit and evasion |
| Combat | 102–116 | Procedure, maneuvers, attack and damage rules, special environments |
| Mass combat | 117–126 | War Machine and Siege Machine as separate procedures with subordinate tables |
| Advancement and NPCs | 127–133 | Separate experience calculation and awards from NPC rules |
| Strongholds and dominions | 134–142 | Building, staffing, administration and domain procedures |
| DM procedures | 143–151 | Independently addressable rulings by subject |
| Monsters | 152–218 | Stat definitions, bestiary, shared family descriptions, references and customization |
| Immortals | 219–223 | Spheres, interactions, statistics and advancement |
| Treasure | 224–255 | Generation procedures, roll tables, individual named item entries and crafting |
| Campaigns and planes | 256–265 | Campaign procedures and planar rules under distinct chapter roots |
| Variants | 266–267 | Separate alternatives, scoped to their subjects. Keep the original rule discoverable. |
| Appendices | 268–304 | World, conversions, record sheets and indices in four distinct branches |

## Changes from the 27 December draft

The 19 chapter ranges and four appendix ranges still match. The added terminal book/refs registry has no printed page and belongs outside the reading sequence. The old page-based traversal would fail on this element. Thirty-three old element locators no longer even select the expected element type. Replace the complete index rather than appending rows.

- Add Creature Attacks on p. 116 (r225) and Poison and Traps on p. 151 (r258, r260). Use Damage to Magical and Normal Items on p. 145 (r251).
- Preserve current monster markers on Dragon Turtle, Sphinx* and Yellow Mold*. Treat marker changes separately from identity when matching records.
- Count 37 reversible spell entries, previously 34. Both Dispel Magic entries and druidic Dissolve now carry the flag. Explicitly distinguish the optional Touch Dispel material (r031, pp. 37 and 48) from the ordinary Dispel Magic rules and its p. 300 index pointer. Plan separate optional child units with exact spans. Do not mark the entire spell optional or count Touch Dispel as a new spell.
- Keep both nested table fragments on pp. 53–54 with Reincarnation despite their different captions. The 138 toNext and 138 fromPrev markers balance by element type across each page boundary. This checks counts, not the wording of every join.

## Errata and retrieval

Use the corrected body as the default reading. Preserve print evidence and editorial reasoning separately for explicit comparison and replay. A citation should identify RC, page, corrected source snapshot and applicable reference IDs. Material with no printed counterpart needs an explicit addition label so the page locator cannot be mistaken for evidence of verbatim print. Do not assume a correction is official or optional solely from the presence of a reference.

The new errata CSV maps each use of an XML ref attribute to the corresponding book/refs/ref definition, including both exact locators. It is independent of the 14 monsterReference redirects. An empty text element denotes an addition under the supplied schema. A rationale explains the choice and must not enter rules or graph evidence as operative prose.

| Reference check | Result |
|---|---:|
| Unique definitions with a rationale | 510 |
| Definitions containing printed text | 479 |
| Additions without printed text | 31 |
| Body uses, including 69 uses of additions | 795 |
| IDs shared by more than one use | 81 |
| Duplicate IDs, dangling links or unused definitions | 0 |

The topic CSV's contained_ref_ids column covers each indexed XML subtree, including both fragments of a split spell. A heading alone does not own subsequent sibling prose. The errata CSV's enclosing_topic_order points to the nearest indexed XML ancestor or the element itself. The 188 blank entries are outside indexed subtrees and retain their own exact locators. Assign them by actual spans during passage planning. Never infer passage ownership from the nearest heading alone.

For example, clerical Wish and magical Wish share r043–r045, while magical Wish also cites r091 and r092. Retain those distinct sets. A single ID may span multiple corrected elements or topics. Never replace every use with its entire printed text to recreate an original edition. Treat the text as cited comparison evidence.

## How to use the index

The CSV lists 1,782 navigation entries, **not** a predicted passage count. Filter by chapter, label, structural context or element. Its 1,798 locators use one-based element positions under the default urn:bookset namespace. A plus sign joins two source fragments. Positions are specific to these bytes. Never use positions, CSV row numbers or page numbers as permanent IDs.

- 982 headings directly under page sections. Keep the heading stack across pages, reset at chapter or appendix boundaries, and allow a chapter to start at h2. The context column reflects XML heading ranks. It cannot establish thematic ownership of floating tables or scopes by itself.
- 201 spell entries from 217 spell elements, with 16 adjacent type-and-level-matched continuation pairs. There are 56 clerical, 28 druidic and 117 magical spells. Keep each spell's fields, description, reverse and embedded effects together. Distinguish clerical Wish (level 7, p. 40) from magical Wish (level 9, p. 61) by tradition, level and name. A bare-name query should offer both.
- 314 monster stat blocks, including 138 standalone and 176 in 43 groups. Cite the enclosing span for grouped members unless finer evidence exists. Preserve common descriptions once and retrieve them alongside the selected member. Keep 14 reference entries as pointers, e.g. Amir to Efreeti, Greater. Verify targets before treating them as aliases.
- 228 direct section tables. Of 310 total table elements, 41 sit inside cells, 38 in descriptions and 3 in boxes. Keep those with their owners by default. Retain headers, captions, notes and row associations. Join the continuing conversion table on pp. 292–293. The index shows both source fragments.
- 29 section headings contain “optional”. These are review cues. Inspect prose qualifiers, variants and inherited scope before assigning optionality. Keep optional Druid and Mystic rules scoped to their branches. Review Druidic spell applicability separately.
- Paragraphs, lists, boxes, images, inline item names, nested headings and index entries still need a complete span inventory. The CSV does not replace that step.

## Conversion and replay checks

1. Refresh source and schema hashes after owner review. The repository registers rc-steward-intake with unspecified printing. Resolve the XML transcription's identity and bring its matching schema into the approved source inventory before publishing. The 1991 date alone does not identify a printing.
2. The current XML adapter expects a different section format. Plan a dedicated bookset adapter and independent replay from XML, without intermediate Markdown. Preserve mixed text, tails, lists, line breaks and the order of nested blocks. Treat column breaks as layout.
3. Verify all 247 page sections and 195 direct bestiary entries together. They cover printed page labels 1–304. Page 156 contains both the introduction and the first monster. Pages 157–213 use bestiary elements. The earlier partial review mentioned 306 pages. Reconcile that historical count without inventing missing content.
4. Validate continuation partners at each nesting level. A paragraph on p. 96 explicitly resumes on p. 98 in the middle of the word “demonstrate”. Keep both exact source locators and leave p. 97 independently covered. Do not concatenate unrelated prose or insert a space inside the word.
5. Replay the eight r01 findings against the new structure. Check Prismatic Wall with its effects table, Learning Spells under Clerical Spells on p. 33, tradition-specific rule ownership, class-wide table ownership, prose interrupted by floating tables, Understanding the Tables as a rule, nearest real parent links, and clean display headings. Compare prior IDs and document any remaps.
6. Require complete span coverage, deterministic replay, citation and hierarchy checks and independent Validator approval before enabling MCP ingestion or graph packet selection.

## Snapshot checked

- RC.xml SHA-256 `d936f446e42c098ce532ad01ff00c82c500760a59414c701d8710375dbf44095`
- Neighboring project schema ../rctoxml/bookset.xsd SHA-256 `a8eeeb34d0e668556d80e2b2a151af04c0199df7ad02e0382148df90f170bb7a`
- xmllint --nonet schema validation passed. All 1,798 index locators resolved to their stated element types. Structural checks do not certify semantics.
