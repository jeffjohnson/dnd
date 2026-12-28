"""Rules Cyclopedia editorial boundaries for the shared bookset reader."""
import re
from ingestion.bookset import plain, clean, caption_text

# Reviewed word breaks across pages. Preserve hyphens that are part of a word.
WORD_ENDS = {65, 88, 96, 98, 100, 103, 153, 221, 242, 244, 249, 252, 260, 54, 248}
CLASSES = ['Cleric','Fighter','Magic-User','Thief','Dwarf','Elf','Halfling',
           'Druid (Optional)','Mystic (Optional)']


def separator(page, node):
    if page in WORD_ENDS:
        return ""
    if node.tag == "table" or (node.tag in ("ul","ol") and node[0].get("overflow")!="fromPrev"):
        return "\n"
    if node.tag=="spell" and node.find("description")[0].get("overflow")!="fromPrev":
        return "\n\n"
    return " "


def organize(chapter, path, node, item, page):
    kind = "rule"
    if not chapter and path[0] in ("Contents","Credits","Front cover"):
        kind = "front_matter"
    if chapter=="2" and len(path)>1 and path[1] in CLASSES:
        kind = "class" if len(path)==2 else "feature"
    if chapter=="2" and node.tag=="table":
        caption = node.findtext("caption","")
        owner = next((s for s in CLASSES if caption.startswith(s.split(" (")[0]+" ")), None)
        if owner and ("Experience Table" in caption or "Saving Throws Table" in caption):
            path = [path[0],owner]
        if "Unarmed Attack Equivalents" not in caption:
            kind = "table"
    if chapter=="3" and len(path)>1:
        if path[1]=="Introduction to Spellcasting" and len(path)>2:
            path = [path[0], *path[2:]]
        heading = path[1]
        if "Spells List" in path[-1]:
            path = [path[0],path[-1].split()[0]+" Spells",path[-1]]
        elif heading in ("Number and Types of Spells", "List of Clerical Spells"):
            path = [path[0],"Clerical Spells",*path[1:]]
        elif heading=="Reversible Spells" and page in (34,44):
            # The two later headings use the same rank as their owning tradition.
            path = [path[0],"Clerical Spells" if page==34 else "Magical Spells",heading]
    if chapter in ("4","5","16") and path[-1].endswith(" Descriptions"):
        if node.tag=="p" and not clean(node.text) and len(node) and node[0].tag=="b":
            label = plain(node[0]).rstrip(":.* ")
            if label and label not in ("Snake","Slithering","White Wedge","Black Wedge"):
                item = label
        if item:
            path = path+[item]
            kind = "feature" if chapter=="5" else "item"
            if node.tag=="table" and node.findtext("caption") not in (None,"Nets Table","Piloting Skill: Types of Vessels Table"):
                path = path[:-1]
                kind = "table"
    path = topic_owner(chapter, path, node)
    optional = chapter=="19" or any(re.search(r"\boptional\b", t, re.I) for t in path)
    basis = "Variant Rules chapter" if chapter=="19" else None
    if chapter == "5":
        optional, basis = True, "p. 75 explicitly makes weapon mastery and general skills optional"
    if chapter == "3" and (node.get("type") == "druidic" or any("Druidic Spells" in t for t in path)):
        optional, basis = True, "Druid (Optional) p. 28 and druid-exclusive list p. 41"
    if (page, path[-1]) in {(116, "General Skills"), (133, "General Skills"),
                              (148, "Multiple Characters"), (152, "Morale (ML)")}:
        optional, basis = True, "Explicit optionality in the governing prose"
    if chapter=="14" and len(path)>2 and path[1]=="Changing Monsters" and path[2] in {
            "Monster Intelligence", "Size", "Age", "Environmental Variations"}:
        optional, basis = True, "Optional monster variations introduced on p. 214"
    if path[0].startswith("Appendix 4") and kind=="rule":
        kind="glossary"
    return path, kind, optional, basis, item


def optional_form(desc):
    for i, p in enumerate(desc):
        if "Touch Dispel (Optional)" in plain(p):
            if not all(e.get("ref")=="r031" for e in desc[i:]):
                raise ValueError("Unexpected Touch Dispel layout")
            return i, "Touch Dispel (Optional)"
    return None, None


# Floating tables often occur before their governing text or in another topic.
# Use exact printed captions rather than carrying the last heading across columns.
TABLE_OWNERS = {
    "Treasure": ["Character Record Sheet"],
    "Attack Rolls": ["Character Record Sheet"],
    "Converting Monsters Table": ["Monsters"],
    "Short Bibliography of D&D® and AD&D® Products": [],
    "Thief Special Abilities Table (Percentages)": ["Thief","Special Abilities"],
    "Mystic Special Abilities Table": ["Mystic (Optional)","Special Abilities"],
    "Ruler Reactions Table": ["Dealing With the Authorities","Independent Strongholds","Settling the Wilderness"],
    "Attack Rolls Table: All Characters": ["Combat Maneuvers","Attack Rolls Table (All Characters)"],
    "Attack Rolls Table: All Monsters": ["The Attack Roll","Attack Rolls Table (All Monsters)"],
    "Dungeon Encounters Level 1 Table": ["Wandering Monster Encounters","Dungeon Encounters"],
    "Abilities and Adjustments Table": ["Note Adjustments for Ability Scores"],
    "Ammunition Table": ["Weapons", "Ammunition"],
    "Barding Encumbrance Table": ["Armor", "Barding", "Barding and Encumbrance"],
    "Training Times and Costs Table": ["Weapon Mastery","Training"],
    "Weapon Mastery Table": ["Weapon Mastery"],
    "Abbreviations on the Weapons Mastery Table": ["Weapon Mastery"],
    "Encounter Distances Table": ["Encounters","Encounter Distance"],
    "Castle Reactions Table": ["Wandering Monster Encounters","Wilderness Encounters","Special Castle Encounters"],
    "Evasion Table": ["Evasion and Pursuit"],
    "Combat Maneuvers Table": ["Combat Maneuvers"],
    "Saving Throws Table: All Characters": ["Magic","Character Saving Throws"],
    "War Machine Combat Results Table": ["The War Machine","Step 4: Determine combat results","Results"],
    "Tactics Table (Optional)": ["The War Machine","Optional Rules","Tactics (Optional)"],
    "Forced Marches Table": ["The War Machine","Troop Movement","Forced March"],
    "Mercenaries Table": ["Mercenaries"],
    "Undead Attempts to Control Other Undead Table": ["Undead Lieges and Pawns","Procedure"],
    "Immortal Responses Table": ["PCs Becoming Immortals","Finding a Sponsor","Immortal Response"],
    "Jewelry Value Table": ["Jewelry"],
    "Jewelry Type Table": ["Jewelry","Types of Jewelry"],
    "Special Treasure Value Table": ["Special Treasure"],
    "Magical Items Main Table": ["Magical Items","Using the Magical Items Main Table"],
    "Spell Scrolls*": ["Magical Items","Magical Item Subtables"],
    "Extended Experience Table": ["Demihuman and Mystic Experience Levels"],
}


def topic_owner(chapter, path, node):
    if chapter == "1" and len(path)>1 and path[1]=="Law (or Lawful)":
        return [path[0], "Choose Character Alignment", *path[1 if len(path)==2 else 2:]]
    if chapter == "8" and path[1:3]==["Morale (Optional)", "Movement"]:
        return [path[0], *path[2:]]
    if node.tag != "table":
        return path
    caption = caption_text(node)
    if chapter=="7" and caption.startswith("Dungeon Encounters Level"):
        return [path[0],"Wandering Monster Encounters","Dungeon Encounters"]
    if chapter=="7" and caption.startswith("Subtable:"):
        return [path[0],"Wandering Monster Encounters","Wilderness Encounters"]
    if chapter=="16":
        if caption.startswith("Magical Item Subtable:"):
            return [path[0],"Magical Items","Magical Item Subtables"]
        if caption.startswith("Treasure Types Table:"):
            return [path[0],"Choosing Treasures","Random Treasure Choice","Treasure in Lairs vs. Treasure Carried"]
        if caption.startswith("Variable Gem Size"):
            return [path[0],"Gems","Variable Gem Size and Quality"]
    return [path[0], *TABLE_OWNERS[caption]] if caption in TABLE_OWNERS else path
