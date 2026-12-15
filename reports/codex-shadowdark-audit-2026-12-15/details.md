# Findings by ID

[Audit summary](README.md) · [Finding register](findings.csv) · [Edge index](edges.csv) · [Source index](passages.csv)

Rows refer to the canonical edge CSV with the header on line 1. For missing relationships, they identify related claims. Each finding in the CSV includes source passage IDs when applicable.

## Citation checks

### C01 · Equipment points to the character names table

Core p. 38 contains character names. These 142 equipment classifications have candidate evidence elsewhere in Core. Review each proposed location and category separately. Row 568 is counted under C02.

142 entries in [edges.csv](edges.csv) under C01 · See [findings.csv](findings.csv) for all 30 page ranges

### C02 · Round Shield has the wrong book and status

Round Shield is marked Core on p. 38. Its armor entry and other graph relationships are optional CS3. Review book, page and optionality together against CS3 p. 20 and rows 569–571.

Row 568 · SD 38, CS3 20

### C03 · Spell descriptions lie beyond the cited page

These Core p. 54 rows name spells described on other pages. Their class or tier is present in the spell list. Use the exact spell list or matching description. Seven other rows genuinely land on p. 54.

66 entries in [edges.csv](edges.csv) under C03 · SD 55, SD 56, SD 57, SD 58, SD 59, SD 60, SD 61, SD 62

### C04 · Six citations are one page late

The named description occurs one page earlier than cited. Compare the cited section to the exact passage and correct the locator.

Rows 236, 759, 865, 1178, 1183, 1184 · SD 56, SD 58

### C05 · Spell lists provide incomplete evidence for casting mechanics

These lists establish spell membership. Casting permission and resolution are explained in class text. Cite the class rule for access and checks. Keep the list for membership.

Rows 194, 211, 1411, 1481 · CS3 12-13, CS1 14-15, CS1 24, CS3 30

## Source reconciliation

### S01 · Sending

Sending is tier 3 in the Wizard list and scroll table but tier 5 in its heading. The graph follows the list. Verify source transcription on Core p. 70 before resolving tier.

Row 1413 · SD 53, SD 70, SD 289

`spell_sending`

### S02 · Shapechange

Shapechange is Wizard 5 in the Core list and Priest 1 in its description. The separate CS1 Witch version is tier 5. Check the Core original. Keep the supplement distinct when checking duration.

Rows 1417, 1418 · SD 53, SD 70, SD 289, CS1 25, CS1 36

`spell_shapechange`

### S03 · Shield of Faith

Shield of Faith is Priest 1 in the list and Wizard 3 in its description. The random Priest list also names it. Check the Core original. These three headers appear to be rotated. Confirm duration and range independently.

Rows 1420, 1421 · SD 51, SD 70, SD 40-41

`spell_shield_of_faith`

### S04 · Control Water and Control Weather

Control Water has support in both lists and the scroll table. The water effect on p. 57 is headed Control Weather. Row 863 already relies on that identification. Review the heading with the steward. Rows 1194–1196 cite p. 54. Use the lists until identity is resolved.

Rows 863, 1194, 1195, 1196 · SD 51, SD 53, SD 57, SD 289

`spell_control_water`

### S05 · Judgment and Judgement

Judgment in the Priest list and Judgement in the heading share class and tier. Support both spellings in search without duplicating the node.

Rows 1298, 1299 · SD 51, SD 63

`spell_judgement`

## Graph behavior and scope

### G01 · Core spell tiers disappear under a Core filter

Five Core spells lose their sole tier relationship when CS1 is disabled. The same tier is printed in Core. Restore Core provenance for the single tier relationship and keep optional class evidence separate. Do not duplicate the assertion.

Rows 1136, 1148, 1175, 1212, 1222 · SD 54, SD 55, SD 56, SD 59, CS1 26, CS1 29, CS1 30

`spell_alter_self` `spell_augury` `spell_charm_person` `spell_dimension_door` `spell_divination`

### G02 · Wind tables share one identity

The desert and sea Wind tables share one node. A roll of two indicates sandstorm in the desert and tempest at sea. The night columns also differ. Keep originating activity and book on both steps of traversal. Review separate identities.

Rows 994, 1102, 1712, 1713, 1714, 1715, 1716, 1717, 1718, 1719, 1720, 1721 · CS2 32, CS3 38

`tbl_wind`

### G03 · Gambling and pit fighting share four identities

Four stakes nodes join Core gambling to CS2 pit rewards. A graph walk from Wizards and Thieves can incorrectly pick up a pit fight carousing bonus. Keep originating activity and book on both steps of traversal. Review separate identities.

Rows 1125, 1126, 1127, 1128, 1571, 1587, 1603, 1614, 1631, 1632, 1633, 1634 · SD 94-95, CS2 20-21, CS2 21

`tbl_low_stakes` `tbl_mid_stakes` `tbl_high_stakes` `tbl_epic_stakes`

### G04 · Boat carrying capacity uses HP as input

The edge sends Boats into Hit Points for passenger capacity. The rule uses boat HP to determine passenger capacity. Model HP as the input and carrying capacity as the result. Avoid reversing unrelated boat edges.

Row 733 · CS3 21

`rule_boats` `rule_hit_points`

### G05 · Mount morale has two missing qualifications

The morale trigger omits first wound and susceptibility to spooking. The Desert Rider mount never spooks. Qualify the trigger and preserve the explicit exception.

Row 790 · CS2 28-29, CS2 10

`rule_morale` `abil_mount`

### G06 · Last Stand expands the recovery roll

Last Stand expands recovery beyond a natural 20. The condition “on critical natural roll” can restrict it to the default trigger. Express the expanded recovery condition without encoding a numerical threshold.

Row 55 · CS2 12, SD 89, SD 78

`abil_last_stand`

### G07 · Shield Wall needs an action

The graph condition mentions wielding a shield. The change requires spending an action to enter the defensive stance. Keep the stance and action requirement in retrieval. Do not treat the effect as passive.

Row 71 · CS3 10

`abil_shield_wall`

### G08 · Relentless depends on success

Row 70 omits the successful check required for Relentless. Row 44 acknowledges the check in another context. Include the successful Constitution check and consult the passage for usage limits.

Row 70 · CS2 12

`abil_relentless`

### G09 · Level restricts eligibility

The graph sends Poison into Monster Level. In the passage, level and living status restrict eligibility for the effect. Review direction against the level-as-input precedent in rows 236–247.

Row 964 · CS2 27

`rule_poison` `mstat_monster_level`

### G10 · Optional sentence inside a Core passage

The optional reroll sits inside a Core passage marked nonoptional. The edge is correctly optional. Keep the edge flag when filtering. Passage-level optionality alone cannot isolate this sentence.

Row 1043 · SD 15

`rule_stat_reroll`

### G11 · Two equipment classifications need stronger evidence

The campfire is described as a stationary light and mithral as an armor option. The candidate passages do not explicitly classify either as generic gear. Require a source-backed classification or record that this is a retrieval convention.

Rows 353, 478 · SD 86, SD 36

`item_campfire` `item_mithral`

## Coverage candidates

### M01 · Power Word Kill lacks the terminal effect

Core models eligibility, tier, class and failed casting but omits the lethal effect when the eligible target hears the word. Compare the death relationships for Cloudkill and Disintegrate. Include hearing as a condition.

Rows 242, 567, 806, 1367, 1368, 1369 · SD 67

`spell_power_word_kill`

### M02 · Knight access to Witch spells

The Knight uses Witch magic. Its Charisma input exists in row 10 but the class lacks a casting access path to Witch spells. Review the class gate together with level-based spells known. Avoid implying access from first level.

Rows 10, 159, 160, 161, 162, 211 · CS1 10-11, CS1 14-15

`class_knight_of_st_ydris` `spell_witch_spells`

### M03 · Two distinct progressions in CS1

The Knight and Witch have separate progression tables with different starting levels and tier ranges. Neither table is represented in the canonical table nodes. Distinguish both progressions. Compare the level inputs for Priest, Seer and Wizard.

Rows 10, 11, 211 · CS1 10-11, CS1 14-15

`class_knight_of_st_ydris` `class_witch`

### M04 · Seer progression has no output

The Seer progression table receives level and tier inputs but has no edge connecting it to the Seer or its spells. Review class access and the spells-known output against Core precedents 178, 223, 1642 and 1725.

Rows 194, 271, 1017, 1411 · CS3 12-13

`class_seer` `tbl_seer_spells_known` `spell_seer_spells`

### M05 · Patron and Patron Boon

Warlock receives both features. The chosen patron selects the boon table and can withhold gifts. The Patron node has no outgoing relationship. Review conditional loss of granted talents and the optional substitution for a talent roll.

Rows 64, 65, 66, 67, 68, 69, 203, 204 · CS1 12

`abil_patron` `abil_patron_boon`

### M06 · Flourish and hit point recovery

The Pit Fighter gains Flourish and a talent can improve it. Its healing effect on a qualifying melee hit is absent. Check for a conditional hit-point recovery relationship.

Rows 165, 1636 · CS2 12

`abil_flourish`

### M07 · Omen and Destined

The Seer gains both features. Neither reaches the luck token mechanic. Omen can award a token after a Wisdom check and Destined affects the roll when spending one. Review the two separate effects, the check and the token cap.

Rows 192, 193, 1667, 1668 · CS3 12-13

`abil_destined` `abil_omen`

### M08 · Seafarer and checks

Seafarer is granted but has no effect path to checks for navigation or crewing. Review the scoped check benefit.

Row 188 · CS3 10

`abil_seafarer`

### M09 · Benefits of the Old Gods

The daily choice links to three deities. The graph stops short of the selected healing, luck or check benefits. Keep the choice and rest boundary when modeling effects.

Rows 61, 62, 63, 187, 1662 · CS3 10, CS3 17

`abil_old_gods`

### M10 · Trained alternative to the Thief

The graph records the Thief access path. The passage also permits characters trained in tinkering. Avoid interpreting the class gate as exclusive. Preserve the trained alternative.

Rows 199, 755, 769 · SD 114

`rule_traps`

### M11 · Pushing a mount

Pushing a mount has a movement edge. The Constitution check, escalating difficulty and possible loss of next-day travel are absent. Review the check and the consequence separately.

Row 928 · CS2 28-29

`rule_mounts`

### M12 · Sinking triggers

Wind can produce a sinking hazard in the graph, but capsizing and depleted boat HP also initiate sinking. Review both general triggers independently of weather.

Rows 731, 733, 1714 · CS3 21, CS3 38

`rule_boats`

### M13 · Finger of Death

Only class and tier are modeled. The level limit, lethal result and failed-casting consequences are absent. Compare to the Core spell in M01 while preserving distinct eligibility conditions.

Rows 1245, 1246 · CS1 31

`spell_finger_of_death`

### M14 · Moonbeam and Thor’s Thunder

Both spell descriptions expressly deal damage. Neither graph node has relationships beyond class and tier. Review direct damage against the Core pattern in row 1314.

Rows 1339, 1340, 1453, 1454 · CS1 32, CS3 34

`spell_moonbeam` `spell_thors_thunder`

### M15 · World Serpent

The spell changes attack damage and distinguishes critical hits. Only class and tier are present. Review the conditional damage change separately from focus.

Rows 1488, 1489 · CS3 35

`spell_world_serpent`

### M16 · Witch spell Focus requirements

15 CS1 spells explicitly require Focus and lack the corresponding relationship. Compare to Core rows 857–880. Shapechange is handled separately in M18.

30 entries in [edges.csv](edges.csv) under M16 · See [findings.csv](findings.csv) for all 10 page ranges

`spell_beguile` `spell_broomstick` `spell_cacklerot` `spell_cats_eye` `spell_fog` `spell_glassbones` `spell_hypnotize` `spell_nightmare` `spell_oak_ash_thorn` `spell_pin_doll` `spell_puppet` `spell_spidersilk` `spell_swarm` `spell_void_stare` `spell_witchlight`

### M17 · Seer spell Focus requirements

7 CS3 spells explicitly require Focus and lack the corresponding relationship. Compare to Core rows 857–880. Shapechange is handled separately in M18.

Rows 1165, 1166, 1171, 1172, 1273, 1274, 1432, 1433, 1486, 1487, 1488, 1489, 1490, 1491 · SD 50, CS3 31, CS3 32, CS3 34, CS3 35

`spell_cast_out` `spell_chant` `spell_hallucinate` `spell_soulbind` `spell_wolfshape` `spell_world_serpent` `spell_world_tree`

### M18 · Shapechange has different durations

The Core duration is fixed. The CS1 version requires Focus. A single unconditional focus relationship would apply the supplement rule to Core. Retain book-specific context and verify the Core heading before modeling variants.

Rows 1416, 1417, 1418, 1419 · SD 70, CS1 36

`spell_shapechange`

## Structure and governance

### D01 · Override rows fail invariant 19

All five OVERRIDES rows set general_rule_id to the target node with pass=1. The Integrator reports invariant 19 five times. The general rule register is empty. Reconcile the field with the constitution and integration check. Preserve the override basis.

Rows 729, 854, 903, 1043, 1077 · SD 14, SD 111, SD 88-89, SD 15, SD 116

### D02 · Display labels diverge

93 endpoint labels across 90 rows differ from their canonical node labels. Nine display raw spell IDs. Join by ID. Separate aliases from display defects before changing labels.

90 entries in [edges.csv](edges.csv) under D02

### D03 · Registry and canonical nodes differ

The node registry lacks two canonical IDs and retains 305 additional IDs. Three shared labels and 256 shared degrees differ. Determine whether this registry is consumed as a current graph view before reconciling it.

`item_weapon` `spell_control_water`

### D04 · Five roles under one kind

The 38 abil nodes cover six primary attributes, one derived modifier, six ancestry traits, 24 class features and one monster trait. Use abilities.csv to review roles. Preserve stable IDs and avoid assuming all granted benefits are class features.

SD 15, SD 189, SD 16, SD 18

### D05 · Supplement authority pending

The three supplements remain pending_source_review in books.yaml. Their 416 graph rows are optional. Confirm source authority separately from graph inclusion. Avoid automatically treating supplements as Core.

### D06 · Published classification scope

Section 2.4 lists the original casting classes and classification forms. The graph also has 66 Witch or Seer casting classifications and 169 equipment category rows. Reconcile published authority with the later migrations. This is a documentation check and does not by itself disprove any rule.
