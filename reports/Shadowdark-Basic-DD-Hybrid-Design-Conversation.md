# Shadowdark and Basic D&D hybrid — design conversation

26 December 2026 · 40 messages · Original discussion in chronological order

## Reading guide for a new conversation

This is a brainstorming transcript. Later user revisions supersede earlier preferences. Assistant proposals, example tables, and calculations remain drafts unless explicitly adopted. The speaker labels and this guide are editorial additions. The original messages follow verbatim, including progress notes and timestamps.

| Messages | Design topic |
|---|---|
| [01–03](#message-01) | Ring of Spell Storing |
| [04–06](#message-04) | First proposal for seven spell tiers and moving Wish |
| [07–13](#message-07) | Classic saves, class bonuses, spell DCs and roll-to-cast |
| [14–19](#message-14) | Source checks, Constitution, recovery and Surviving Death |
| [20–31](#message-20) | Gear capacity and revisions to the Fighter’s Hauler talent |
| [32–34](#message-32) | Revised level 1–25 campaign, name level and high-level magic |
| [35–37](#message-35) | Talent dice, frequency and tables by stage of play |
| [38–40](#message-38) | Four boxed sets and a shared campaign setting |

## Transcript

<a id="message-01"></a>

### 01 · User

How would you create a ring of spell storing for shadowdark?

---

<a id="message-02"></a>

### 02 · Assistant · progress note

I’ll check Shadowdark’s scroll, wand, and spellcasting rules so the ring fits the existing magic system.

---

<a id="message-03"></a>

### 03 · Assistant

I'd make it a powerful, versatile magic item that allows non-spellcasters to participate in magic while preserving Shadowdark's risk-based spellcasting system.

## RING OF SPELL STORING

*Three tiny sapphires adorn a silver band engraved with interlocking arcane runes. Each glows with an inner light when filled with magic.*

**Benefit.** The ring can hold up to three tiers of spells in any combination.

A spellcaster touching the ring can cast a spell into it by succeeding on a normal spellcasting check. The spell is stored instead of taking effect. Failure and critical failure have their normal consequences.

The wearer may use an action to release a stored spell without making a spellcasting check, even if they are not a spellcaster. The spell is then expended.

The spell uses the original caster's level and spellcasting modifier. The wearer determines its targets and direction.

**Restriction.** The ring cannot store focus spells.

---

### How it works

| Stored spells | Capacity used |
|---|---:|
| Three tier 1 spells | 3/3 |
| One tier 1 and one tier 2 spell | 3/3 |
| One tier 3 spell | 3/3 |

### Example uses

- A fighter carries *Cure Wounds* for emergencies.
- A thief carries *Invisibility* for infiltration.
- A wizard prepares *Fireball* before entering a dangerous dungeon.
- A priest stores healing magic before risking the loss of a spell.

### Why I designed it this way

- **Three tiers** keep higher-tier magic valuable and relatively scarce.
- **Normal spellcasting checks when storing** preserve the risk of spell loss, mishaps and penance.
- **Automatic release** rewards preparation and allows any character to use the ring.
- **No focus spells** avoids introducing additional rules for maintaining focus by non-spellcasters.

### One potential balance problem

Unlike traditional spell-slot systems, Shadowdark allows repeated successful casting. A wizard could fill the ring every morning without sacrificing anything beyond the risk of failure.

If you want to make it more restrictive, I'd add this property:

**Quirk.** Once a spell is released, the sapphire that held it cannot store another spell until the next dawn.

Personally, I'd include that restriction and classify the ring as **Fabulous treasure (3 XP)**.

*Homebrew design informed by Shadowdark Core pp. 44–45, 49–50, 117 and 309.*

2026-12-26 11:18:37

---

<a id="message-04"></a>

### 04 · User

I love it. I think that's fantastic and better than what I came up with.

How could I extend the spellcasting system of Shadowdark to have 7 tiers instead of 5? I know 10th level is the cap, so we would need to extend class max level too. Wish should really be a tier 7 spell.

---

<a id="message-05"></a>

### 05 · Assistant · progress note

I’ll check the class progression tables and *Wish* so the new tiers fit Shadowdark’s existing pace.

---

<a id="message-06"></a>

### 06 · Assistant

I would extend Shadowdark to **14 character levels and seven spell tiers**. The existing progression makes this surprisingly natural, and I'd preserve as much of the original system as possible.

I'd also move *Wish* to tier 7. Reality-altering magic deserves to sit at the absolute pinnacle of mortal spellcasting.

# Shadowdark: Beyond Level 10

*Proposed house rules*

## 1. Character advancement

Shadowdark already introduces a new spell tier every odd character level. Simply continue that progression.

| Level | XP to advance | Talent roll | Highest spell tier |
|---:|---:|:---:|:---:|
| 1 | 10 | ✓ | 1 |
| 2 | 20 | | 1 |
| 3 | 30 | ✓ | 2 |
| 4 | 40 | | 2 |
| 5 | 50 | ✓ | 3 |
| 6 | 60 | | 3 |
| 7 | 70 | ✓ | 4 |
| 8 | 80 | | 4 |
| 9 | 90 | ✓ | 5 |
| 10 | 100 | | 5 |
| **11** | **110** | **✓** | **6** |
| **12** | **120** | | **6** |
| **13** | **130** | **✓** | **7** |
| **14** | — | | **7** |

All classes advance to level 14, gaining HP and level-based improvements normally.

## 2. Wizard spell progression

I would extend the existing spells-known table as follows.

| Level | T1 | T2 | T3 | T4 | T5 | T6 | T7 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 9 | 4 | 4 | 3 | 2 | 1 | — | — |
| 10 | 4 | 4 | 4 | 2 | 2 | — | — |
| **11** | 4 | 4 | 4 | 3 | 2 | 1 | — |
| **12** | 4 | 4 | 4 | 4 | 2 | 2 | — |
| **13** | 4 | 4 | 4 | 4 | 3 | 2 | 1 |
| **14** | 4 | 4 | 4 | 4 | 4 | 2 | 2 |

## 3. Priest spell progression

| Level | T1 | T2 | T3 | T4 | T5 | T6 | T7 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 9 | 3 | 3 | 2 | 2 | 1 | — | — |
| 10 | 3 | 3 | 3 | 2 | 2 | — | — |
| **11** | 3 | 3 | 3 | 3 | 2 | 1 | — |
| **12** | 3 | 3 | 3 | 3 | 2 | 2 | — |
| **13** | 3 | 3 | 3 | 3 | 3 | 2 | 1 |
| **14** | 3 | 3 | 3 | 3 | 3 | 2 | 2 |

This preserves the wizard's broader magical repertoire.

*Existing progression sourced from Shadowdark Core, pp. 20–25.*

## 4. Spellcasting difficulty

Keep the existing formula of DC 10 + spell tier.

| Tier | DC | Success with +5 | Success with +7 |
|---:|---:|---:|---:|
| 1 | 11 | 75% | 85% |
| 2 | 12 | 70% | 80% |
| 3 | 13 | 65% | 75% |
| 4 | 14 | 60% | 70% |
| 5 | 15 | 55% | 65% |
| **6** | **16** | **50%** | **60%** |
| **7** | **17** | **45%** | **55%** |

I wouldn't introduce spell slots, mana points or additional casting resources. Shadowdark's existing spellcasting mechanics scale quite well here.

## 5. Establish a power ceiling for each tier

This is where I'd spend most of the design effort.

| Tier | Scope of magical influence |
|---:|---|
| 1 | Immediate, localized effects |
| 2 | Significant tactical advantages |
| 3 | Encounter-changing magic |
| 4 | Adventure-changing magic |
| 5 | Extraordinary supernatural feats |
| **6** | **Regional, planar and legendary magic** |
| **7** | **Reality-altering, mythic and divine magic** |

### Potential tier 6 spells

| Wizard | Priest |
|---|---|
| Disintegrate | Resurrection |
| Chain Lightning | Blade Barrier |
| Flesh to Stone | Heal |
| Globe of Invulnerability | Holy Word |
| Planar Binding | Divine Sanctuary |
| Control Weather | Earthquake |

### Potential tier 7 spells

| Wizard | Priest |
|---|---|
| Wish | Miracle |
| Time Stop | True Resurrection |
| Gate | Divine Intervention |
| Meteor Swarm | Judgment |
| Imprisonment | Mass Resurrection |
| Power Word Kill | Hallow |

These are proposed spell concepts. I'd review existing Shadowdark equivalents individually before introducing or relocating them.

## 6. Make high-tier magic dangerous

Shadowdark already has wizard mishap tables for tiers 1–2, 3–4 and 5.

I'd reorganize them into:

- Tiers 1–2
- Tiers 3–4
- Tiers 5–6
- Tier 7

Tier 7 deserves its own particularly frightening mishap table.

| d6 | Example tier 7 mishap |
|---:|---|
| 1 | Permanently age 2d10 years. |
| 2 | Lose a randomly determined spell until you recover its knowledge through adventuring. |
| 3 | An extraplanar entity becomes aware of you and desires your destruction. |
| 4 | Magic ceases to function within near distance of you for 1d6 days. |
| 5 | A hostile duplicate of yourself appears somewhere in the world. |
| 6 | Tear open a permanent gateway to a randomly determined plane. |

For priests, extend the existing sacrifice table.

| Spell tier | Sacrifice |
|---:|---:|
| 5 | 150 gp |
| **6** | **300 gp** |
| **7** | **600 gp** |

I'd also allow deities to demand an actual holy quest for tier 7 penance.

## 7. Rework Wish

Shadowdark's existing *Wish* already treats a failed casting check as a critical failure and imposes disadvantage on the mishap roll (p. 73).

I'd retain that and add one important restriction.

### WISH

*Tier 7, wizard*  
**Duration:** Instant  
**Range:** Self

You speak a single wish, reshaping reality according to your precise words. The GM determines how reality accommodates your desire.

A failed spellcasting check is a critical failure. Roll twice on the tier 7 mishap table and suffer the worse result.

**Price of Power.** After successfully casting this spell, roll 1d6. On a 1, you permanently lose the ability to cast *Wish*. This loss cannot be reversed by mortal magic.

---

The important consideration is that a 13th-level wizard could otherwise successfully cast *Wish* repeatedly in a single day. Shadowdark's spellcasting system makes that a very real possibility.

## 8. Don't forget martial characters

This would be my biggest concern with the expansion.

A fighter gaining another two talent rolls while a wizard gains the ability to reshape reality creates a significant disparity.

I'd introduce an optional **Legendary Talent** system beginning at level 11.

At levels 11 and 13, characters could choose to roll on their normal class talent table or a new legendary talent table specific to their class.

Examples:

| Class | Legendary talent |
|---|---|
| Fighter | Make a second melee attack on your turn. |
| Fighter | Once per rest, treat a successful attack as a critical hit. |
| Thief | Once per rest, automatically succeed on a nonmagical task associated with Thievery. |
| Thief | Move through an enemy's reach without provoking its reactions, where applicable. |
| Priest | Once per rest, maximize the healing provided by a spell. |
| Wizard | Once per rest, reroll a failed spellcasting check of tier 5 or lower. |

These would require playtesting, particularly the fighter's second attack.

---

## What the rules graph would need to investigate

This is actually an excellent example of the **third-tier client-level supplement** we were discussing earlier.

Extending the level cap has dependencies beyond spellcasting:

- Class advancement tables
- Class titles
- Talent progression
- Level-dependent class abilities
- Spellcasting DCs and spells known
- Wizard mishaps
- Priest penance
- Scroll and wand generation
- Magic item generation
- Treasure tables
- Monster spellcasting
- Encounter difficulty
- Supplement classes such as the Witch and Seer

The original Shadowdark graph would remain intact. Your extension would supply additional rules and explicit overrides.

**My recommendation would be to develop this as a standalone, optional 11th–14th level expansion.** Characters playing levels 1–10 would experience almost entirely standard Shadowdark, with the deliberate exception of relocated high-tier spells. That preserves compatibility with the existing adventure library while giving veteran characters somewhere to go.

2026-12-26 11:21:11

---

<a id="message-07"></a>

### 07 · User

Not bad. One thing I love about old school D&D is Saving Throws. How could i fit that into Shadowdark? Right now, if a wizard casts fireball, then it either works or doesn't. Enemies don't get saving throws. And very few spells have contesting checks (Confusion is an example). So how could I fit in Saving Throws while still keeping the "roll to cast" and it not messing up spellcasting?

---

<a id="message-08"></a>

### 08 · Assistant · progress note

I’ll check *Fireball*, *Confusion*, and the existing resistance rules before suggesting how to add saves without making casters roll twice for the same result.

---

<a id="message-09"></a>

### 09 · User

I don't want it to be ability score based. At all. I want it to be based on the ones from AD&D and Basic D&D.

---

<a id="message-10"></a>

### 10 · Assistant

Ah, yes. You're talking about **traditional categorical saving throws**, where a character's ability to survive extraordinary dangers improves with experience and varies by class.

I actually think those would fit Shadowdark remarkably well.

I'd bring back the five classic saving throw categories.

# Shadowdark: Saving Throws

## 1. Saving throw categories

| Saving Throw | Applies to |
|---|---|
| **Death or Poison** | Poison, instant death, lethal supernatural effects |
| **Wands** | Magical effects produced by wands |
| **Paralysis or Petrification** | Paralysis, petrification and bodily transformation |
| **Breath Attacks** | Dragon breath and similar monster attacks |
| **Spells** | Spells, rods, staves and miscellaneous magical effects |

Roll 1d20. Meet or exceed the listed number to succeed.

- No ability modifiers.
- No spellcasting modifiers.
- No proficiency bonuses.
- Natural 1 always fails.
- Natural 20 always succeeds.
- Advantage and disadvantage apply where appropriate.

## 2. Class saving throw tables

These are proposed Shadowdark-specific numbers inspired by Basic and AD&D, adjusted to accommodate your proposed 14-level progression.

### Fighter

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–3 | 12 | 13 | 14 | 15 | 16 |
| 4–6 | 10 | 11 | 12 | 13 | 14 |
| 7–9 | 8 | 9 | 10 | 10 | 12 |
| 10–12 | 6 | 7 | 8 | 8 | 10 |
| 13–14 | 4 | 5 | 6 | 5 | 8 |

### Priest

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–3 | 10 | 13 | 13 | 16 | 15 |
| 4–6 | 8 | 11 | 11 | 14 | 13 |
| 7–9 | 6 | 9 | 9 | 12 | 11 |
| 10–12 | 4 | 7 | 7 | 10 | 9 |
| 13–14 | 3 | 5 | 5 | 8 | 7 |

### Thief

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–3 | 13 | 14 | 13 | 16 | 15 |
| 4–6 | 11 | 12 | 11 | 13 | 13 |
| 7–9 | 9 | 10 | 9 | 10 | 11 |
| 10–12 | 7 | 8 | 7 | 7 | 9 |
| 13–14 | 5 | 6 | 5 | 4 | 7 |

### Wizard

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–3 | 13 | 14 | 13 | 16 | 14 |
| 4–6 | 12 | 12 | 12 | 15 | 12 |
| 7–9 | 10 | 10 | 10 | 13 | 10 |
| 10–12 | 8 | 8 | 8 | 11 | 7 |
| 13–14 | 6 | 6 | 6 | 9 | 4 |

This gives each class a recognizable defensive identity.

- **Fighters** become exceptionally resilient against physical dangers.
- **Priests** excel against death and supernatural afflictions.
- **Thieves** excel at escaping devastating area attacks.
- **Wizards** develop exceptional resistance to magic.

## 3. Monster saving throws

Here's where I'd embrace Shadowdark's simplicity. I wouldn't add five new statistics to every monster entry.

Instead, monsters use a single saving throw based on their existing level.

| Monster level | Saving throw |
|---|---:|
| 0–1 | 18 |
| 2–3 | 17 |
| 4–5 | 16 |
| 6–7 | 15 |
| 8–9 | 14 |
| 10–11 | 13 |
| 12–13 | 12 |
| 14–15 | 11 |
| 16–17 | 10 |
| 18–19 | 9 |
| 20+ | 8 |

Monsters with character classes can use their appropriate class table instead.

Particularly resistant monsters might have advantage on specific categories.

This makes the entire existing bestiary compatible without rewriting individual stat blocks.

# 4. Preserving roll-to-cast

This is the most important part of the design.

Shadowdark already imposes a significant cost on spellcasting failure. Adding a second opportunity for every spell to fail would substantially weaken spellcasters.

I'd introduce three saving throw outcomes.

| Save type | Successful save |
|---|---|
| **Half** | Suffer half damage, rounded down. |
| **Partial** | Suffer a reduced effect or duration. |
| **Negates** | Avoid the effect entirely. |

**A successful saving throw never causes the caster to lose the spell.** Only the original spellcasting check determines spell loss.

### Example spell conversions

| Spell | Saving throw | Success |
|---|---|---|
| Fireball | Spells | Half |
| Lightning Bolt | Spells | Half |
| Magic Missile | None | — |
| Hold Person | Paralysis | Negates |
| Confusion | Spells | Partial |
| Sleep | None | — |
| Charm Person | Spells | Negates |
| Burning Hands | Spells | Half |
| Disintegrate | Death | Partial |
| Power Word Kill | None | — |

I'd retain spells with existing level-based protections without adding another save unless individually warranted.

## 5. What happens to Fireball?

Consider a wizard with a +4 spellcasting modifier attempting to cast *Fireball* against a group of goblins.

### Existing Shadowdark

- Spellcasting DC 13.
- 60% chance of successfully casting.
- 4d6 damage, averaging 14.
- Expected damage per target per casting attempt is **8.4**.

### With saving throws

- Same 60% chance of successfully casting.
- Goblins save on an 18+, giving them a 15% chance.
- Successful saves take half damage.
- Expected damage per target per casting attempt is approximately **7.75**.

That's only about an **8% reduction in effectiveness**.

Now consider a more powerful opponent.

| Monster level | Save chance | Expected damage per attempt | Reduction |
|---|---:|---:|---:|
| 1 | 15% | 7.75 | 7.8% |
| 5 | 25% | 7.31 | 12.9% |
| 9 | 35% | 6.88 | 18.1% |
| 13 | 45% | 6.44 | 23.3% |
| 20 | 65% | 5.57 | 33.7% |

I actually like this progression. Powerful monsters become increasingly resistant to magic without becoming immune.

## 6. My favorite addition — Critical spellcasting

I'd add one new rule to compensate spellcasters.

> **Overwhelming Magic.** When you roll a natural 20 on a spellcasting check, you may forgo doubling a numerical effect to deny all targets a saving throw against that spell.

This creates a meaningful decision.

A wizard casting *Fireball* could choose between:

- 8d6 damage with saving throws.
- 4d6 guaranteed damage.

A wizard casting *Hold Person* could guarantee paralysis against an otherwise eligible target.

It would also give critical successes meaningful benefits for spells that have few numerical effects.

## 7. What about Confusion?

I'd replace its existing opposed Wisdom check with the following.

### CONFUSION

*Tier 4, wizard*  
**Duration:** Focus  
**Range:** Near  
**Save:** Spells (partial)

The target becomes disoriented, loses its actions and moves randomly on its turn.

A successful saving throw limits the effect to one round. Otherwise, the effect persists while the caster maintains focus.

Creatures of level 9 or higher may attempt an additional saving throw at the start of each subsequent turn to end the effect.

This removes ability scores from the resistance mechanic entirely.

---

## My recommendation

I would implement this as an optional **Classic Saving Throws** supplement with four governing principles:

1. Preserve Shadowdark's existing spellcasting checks.
2. Use traditional class-based saving throw improvements.
3. Favor half damage and partial effects over outright negation.
4. Replace existing resistance checks where applicable to prevent double jeopardy.

I'd also resist the temptation to add saving throws to every spell. Some magic should simply work when successfully cast.

The result would retain Shadowdark's unpredictable spellcasting while restoring something I particularly appreciate about old-school D&D — **the moment the GM looks across the table and says, “Save versus Death.”**

2026-12-26 11:27:23

---

<a id="message-11"></a>

### 11 · User

How about instead of set numbers, the classic saving throws have +# values and are still checked against the spell DC. So a thief may have +6 against poison saves at 5th level...that's static against things like rattlesnake bites and such, but against an enemy assassin who is adept at coating their blade, it may be higher. Against a wizard casting cloudkill, it would require the DM to make a call on a save vs spells or a save vs poison.

---

<a id="message-12"></a>

### 12 · Assistant · progress note

I’ll check how Shadowdark handles poison and spell DCs, then work through your three examples with the same 5th-level thief.

---

<a id="message-13"></a>

### 13 · Assistant

I like this considerably better than the fixed target numbers I proposed. It preserves the identity of traditional saving throws while using Shadowdark's existing difficulty system.

It also solves one of the limitations of classic saving throws: an experienced adventurer might easily resist ordinary snake venom while still being terrified of an ancient green dragon's poison.

# Classic Saving Throws for Shadowdark

## 1. The core mechanic

> When subjected to an effect that permits a saving throw, roll 1d20 and add your applicable saving throw bonus. If the result equals or exceeds the DC, you succeed.

Saving throw bonuses are determined exclusively by class and level, independent of ability scores.

| Saving Throw | Abbreviation |
|---|---|
| Death or Poison | Death |
| Wands | Wands |
| Paralysis or Petrification | Paralysis |
| Breath Attacks | Breath |
| Spells | Spells |

## 2. Determining the DC

This integrates directly with Shadowdark's existing difficulty classes.

| Difficulty | DC | Example |
|---|---:|---|
| Easy | 9 | Weak or diluted poison |
| Normal | 12 | Rattlesnake venom |
| Hard | 15 | Assassin's prepared poison |
| Extreme | 18 | Exceptionally lethal venom |

For magical effects, use the existing spellcasting DC.

| Spell tier | Saving throw DC |
|---:|---:|
| 1 | 11 |
| 2 | 12 |
| 3 | 13 |
| 4 | 14 |
| 5 | 15 |
| 6 | 16 |
| 7 | 17 |

This means a spell's tier determines both how difficult it is to cast and how difficult it is to resist.

That's a particularly elegant interaction.

## 3. Class saving throw progression

I'd start playtesting with something like the following.

### Fighter

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–2 | +3 | +1 | +2 | +2 | +0 |
| 3–4 | +4 | +2 | +3 | +3 | +1 |
| 5–6 | +5 | +3 | +4 | +4 | +2 |
| 7–8 | +6 | +4 | +5 | +5 | +3 |
| 9–10 | +7 | +5 | +6 | +6 | +4 |
| 11–12 | +8 | +6 | +7 | +7 | +5 |
| 13–14 | +9 | +7 | +8 | +8 | +6 |

### Thief

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–2 | +4 | +2 | +1 | +3 | +0 |
| 3–4 | +5 | +3 | +2 | +4 | +1 |
| 5–6 | +6 | +4 | +3 | +5 | +2 |
| 7–8 | +7 | +5 | +4 | +6 | +3 |
| 9–10 | +8 | +6 | +5 | +7 | +4 |
| 11–12 | +9 | +7 | +6 | +8 | +5 |
| 13–14 | +10 | +8 | +7 | +9 | +6 |

### Priest

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–2 | +4 | +1 | +2 | +0 | +2 |
| 3–4 | +5 | +2 | +3 | +1 | +3 |
| 5–6 | +6 | +3 | +4 | +2 | +4 |
| 7–8 | +7 | +4 | +5 | +3 | +5 |
| 9–10 | +8 | +5 | +6 | +4 | +6 |
| 11–12 | +9 | +6 | +7 | +5 | +7 |
| 13–14 | +10 | +7 | +8 | +6 | +8 |

### Wizard

| Level | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| 1–2 | +1 | +3 | +1 | +0 | +4 |
| 3–4 | +2 | +4 | +2 | +1 | +5 |
| 5–6 | +3 | +5 | +3 | +2 | +6 |
| 7–8 | +4 | +6 | +4 | +3 | +7 |
| 9–10 | +5 | +7 | +5 | +4 | +8 |
| 11–12 | +6 | +8 | +6 | +5 | +9 |
| 13–14 | +7 | +9 | +7 | +6 | +10 |

There's actually a simple formula behind these tables:

**Saving throw bonus = Class base bonus + half of (level − 1), rounded down.**

You could print just the following table in your supplement.

| Class | Death | Wands | Paralysis | Breath | Spells |
|---|---:|---:|---:|---:|---:|
| Fighter | +3 | +1 | +2 | +2 | +0 |
| Thief | +4 | +2 | +1 | +3 | +0 |
| Priest | +4 | +1 | +2 | +0 | +2 |
| Wizard | +1 | +3 | +1 | +0 | +4 |

Every odd level after first, increase all saving throw bonuses by one.

That's very Shadowdark.

## 4. Your 5th-level thief example

Our thief has a +6 Death or Poison saving throw.

| Threat | DC | Required roll | Survival chance |
|---|---:|---:|---:|
| Weak poison | 9 | 3+ | 90% |
| Rattlesnake | 12 | 6+ | 75% |
| Assassin's poison | 15 | 9+ | 60% |
| Cobra venom | 18 | 12+ | 45% |

The cobra is particularly interesting because Shadowdark's existing cobra on p. 252 already requires a DC 18 Constitution check or reduces the victim to 0 HP with a death timer of 1.

You simply replace the Constitution check with a Death or Poison saving throw. Everything else remains intact.

## 5. Resolving ambiguous saving throws

Your *Cloudkill* example raises an important design question.

Should the saving throw be determined by the **source of the danger** or the **nature of the danger**?

I would establish a priority system similar to traditional AD&D.

### Saving throw precedence

When multiple categories apply, use the first applicable category in this order:

1. Death or Poison
2. Wands
3. Paralysis or Petrification
4. Breath Attacks
5. Spells

Spells becomes the general category for magical effects that don't fall under another category.

| Effect | Saving throw | Reason |
|---|---|---|
| Fireball | Spells | Magical damage |
| Cloudkill | Death or Poison | Poisonous gas |
| Hold Person | Paralysis | Magical paralysis |
| Flesh to Stone | Paralysis | Petrification |
| Wand of Fireballs | Wands | Wand-generated effect |
| Wand of Paralysis | Wands | Wands take precedence |
| Wand of Death | Death or Poison | Death takes precedence |
| Red dragon breath | Breath | Breath weapon |
| Green dragon poison breath | Death or Poison | Poison takes precedence |
| Medusa's gaze | Paralysis | Petrification |
| Charm Person | Spells | General magical effect |

The GM retains final authority, but the precedence rules eliminate most of the ambiguity.

### Cloudkill specifically

Shadowdark's existing *Cloudkill* is a tier 4 spell that:

- Blinds creatures inside the cloud.
- Inflicts 2d6 damage at the beginning of their turns.
- Kills creatures of level 9 or lower that end their turn fully inside it.

I'd modify it as follows.

**CLOUDKILL**

*Tier 4, wizard*  
**Duration:** 5 rounds  
**Range:** Far  
**Save:** Death or Poison, DC 14

Creatures inside the cloud are blinded and take 2d6 damage at the beginning of their turns.

A creature of level 9 or lower that ends its turn fully within the cloud must save versus Death or Poison or die.

A successful saving throw prevents death for that turn. A creature remaining within the cloud must save again on subsequent turns.

Your 5th-level thief would have a **65% chance of surviving each death check**.

The spell remains extremely dangerous.

## 6. Monster saving throws

I'd keep this exceptionally simple.

> A monster adds half its level, rounded down, to all saving throws, to a maximum of +10.

| Monster level | Save bonus |
|---:|---:|
| 0–1 | +0 |
| 2–3 | +1 |
| 4–5 | +2 |
| 6–7 | +3 |
| 8–9 | +4 |
| 10–11 | +5 |
| 12–13 | +6 |
| 14–15 | +7 |
| 16–17 | +8 |
| 18–19 | +9 |
| 20+ | +10 |

Individual monsters could have specific advantages, disadvantages or immunities.

No existing monster stat blocks need to be rewritten.

## 7. Protecting spellcaster effectiveness

This is the one area where I'd be cautious.

With this system, a goblin has a 40% chance of saving against a tier 3 *Fireball*. That's considerably higher than my previous proposal.

Here's what that does to a wizard with a +4 casting modifier.

| Mechanic | Expected Fireball damage per target per casting attempt |
|---|---:|
| Original Shadowdark | 8.40 |
| Save for half | 6.66 |
| Save to negate | 5.04 |

That's why I'd retain the following principles:

- Damaging spells generally save for half.
- Debilitating spells generally save for reduced duration.
- Instant death effects generally save to negate death.
- Existing level restrictions may replace saving throws.
- Never require both an ability-based resistance check and a saving throw against the same effect.
- A successful saving throw never causes the caster to lose their spell.

## 8. An unexpected benefit for your seven-tier expansion

Look at how naturally the proposed saving throws scale against spell tiers.

Consider a wizard resisting the highest-tier spell available to another wizard of equal level.

| Level | Highest tier | Spell DC | Wizard save | Success |
|---:|---:|---:|---:|---:|
| 1 | 1 | 11 | +4 | 70% |
| 3 | 2 | 12 | +5 | 70% |
| 5 | 3 | 13 | +6 | 70% |
| 7 | 4 | 14 | +7 | 70% |
| 9 | 5 | 15 | +8 | 70% |
| 11 | 6 | 16 | +9 | 70% |
| 13 | 7 | 17 | +10 | 70% |

The same relationship holds for every class, with different success percentages determined by their starting bonuses.

A fighter maintains a 50% chance against an equivalent-level wizard's highest-tier spell. A priest maintains 60%. A wizard maintains 70%.

Meanwhile, experienced characters become increasingly resistant to lower-tier magic and mundane hazards.

**The progression is mathematically self-balancing across spell tiers.** The actual starting bonuses would still need playtesting, particularly for spells that allow complete negation.

I think you've landed on a very promising design. It preserves traditional class-based saving throws, eliminates ability score dependency, requires very little additional bookkeeping, and fits directly into Shadowdark's existing DC system.

2026-12-26 11:34:23

---

<a id="message-14"></a>

### 14 · User

Not bad. One of the things I dislike most about modern RPGs that follow the D&D design is that they have become SUPER dependent on ability scores. This helps alleviate that a bit.

This is all sidebar conversation, of course. But it's fun. And hopefully you've been using the MCP server for pulling rules. That's why I started the convo.

---

<a id="message-15"></a>

### 15 · Assistant · progress note

I’ll check which lookups went through MCP and which read the local files directly.

---

<a id="message-16"></a>

### 16 · Assistant

Ha! You were testing the retrieval system while we were designing house rules. 😄

**I used the MCP server, but I wasn't consistent enough.**

| Question | Retrieval method |
|---|---|
| Pearl of Power | MCP directly |
| Ring of Spell Storing | MCP + local JSONL |
| Seven spell tiers | Local JSONL |
| Classic saving throws | Local JSONL |
| Cloudkill and poison | Local JSONL |
| Carousing dependencies | LadybugDB + JSONL |

All the published Shadowdark rules came from your local source material. No external websites were used.

However, for the purposes of your experiment, I should have consistently used the MCP server for source retrieval and LadybugDB for mechanical dependencies, reserving direct file access for fallback.

I'll follow that approach going forward in this session.

And I agree about ability scores. One of the appealing things about traditional saving throws is that a fighter can become exceptionally resistant to death through experience alone, even if he started his adventuring career with a Constitution of 8. There's something very satisfying about that.

2026-12-26 11:39:10

---

<a id="message-17"></a>

### 17 · User

You caught me! :). I was secretly testing you. But in regards to ability scores, yes, it's definitely something that bothers me about modern design. The only thing I haven't resolved is the Constitution modifier. It was important, VERY important, in old-school D&D because it gave bonus hit points each level. Super important. But in Shadowdark, it doesn't. So much less critical (except for CON saves). If we eliminate ability score saving throws (they're called checks in SD), then CON becomes the dump stat for most people. So we need CON to mean something for some reason. I wouldn't want bonus hit points either, because that inflates HP too much in Shadowdark. I've been using it in my homebrew SD game and my PCs are all really high HP. REALLY HIGH. So I would not want to implement that. We could look at older mechanics like System Shock. Bonuses to death checks? Extra HP from healing spells? Please give me your other thoughts.

---

<a id="message-18"></a>

### 18 · Assistant · progress note

I’ll use the Shadowdark MCP to check where Constitution already matters, especially dying, healing, and recovery. Then I’ll weigh a few house rules against your goal of keeping HP low.

---

<a id="message-19"></a>

### 19 · Assistant

I think you've identified the biggest casualty of introducing traditional saving throws into Shadowdark.

I ran Constitution through the graph and retrieved the relevant rules through the MCP server. Constitution has quite a few dependencies, but a substantial number involve resisting poison, disease, paralysis and other monster abilities. Your proposed saving throw system would absorb many of those.

That leaves Constitution somewhat diminished.

## 1. What Constitution currently does

| Mechanic | Effect | Core page |
|---|---|---:|
| Starting HP | CON modifier added at character creation | 14 |
| Holding breath | CON check each round | 85 |
| Interrupted rest | DC 12 CON check to preserve recovery | 86 |
| Death timer | 1d4 + CON modifier rounds | 89 |
| Forced march | CON check for each additional hex | 90 |
| Monster effects | Numerous resistance checks | Various |

I'd retain all of these except the resistance checks being replaced by your saving throws.

My design philosophy would be that **Constitution represents endurance, recuperation and the body's ability to survive trauma.**

There are several interesting ways to accomplish that.

# 2. System Shock

I would absolutely consider bringing this back.

### SYSTEM SHOCK

When subjected to extreme physical trauma or an unnatural transformation, a character must succeed on a DC 12 Constitution check.

Examples include:

- Returning from the dead.
- Being restored from petrification.
- Being magically transformed into another creature.
- Undergoing magical aging.
- Regenerating a lost limb.
- Being restored after prolonged magical suspension.

Failure could result in temporary Constitution damage, unconsciousness, or another appropriate complication.

I'd avoid automatically killing characters who fail System Shock. Shadowdark is already lethal enough.

| CON modifier | Success chance |
|---:|---:|
| −3 | 30% |
| −2 | 35% |
| −1 | 40% |
| +0 | 45% |
| +1 | 50% |
| +2 | 55% |
| +3 | 60% |
| +4 | 65% |

My concern with System Shock is frequency. Most characters won't encounter these circumstances often enough for Constitution to feel important during ordinary play.

It's flavorful, but insufficient on its own.

# 3. Improve natural recovery

This is one of my favorites.

Currently, a successful rest restores every lost hit point. That leaves very little room for Constitution to influence recuperation.

What if you introduced a shorter recovery mechanic?

### CATCH YOUR BREATH

Once between successful rests, a character may spend 10 uninterrupted minutes resting, drinking water and tending to minor wounds.

The character recovers **1d4 + CON modifier HP**, minimum 1.

Taking damage or engaging in strenuous activity interrupts the recovery.

| CON modifier | Average recovery |
|---:|---:|
| −2 | 1.25 HP |
| −1 | 1.75 HP |
| +0 | 2.5 HP |
| +1 | 3.5 HP |
| +2 | 4.5 HP |
| +3 | 5.5 HP |
| +4 | 6.5 HP |

This has several advantages:

- No permanent HP inflation.
- No additional benefit gained automatically with level.
- Every class benefits.
- Players must expend precious time and light.
- Constitution remains useful throughout the campaign.

It does increase the party's effective daily HP pool, however, so I'd monitor its impact on resource management.

# 4. Constitution and magical healing

I like your suggestion here, especially if we keep it simple.

### VITALITY

Whenever a character receives magical healing, add the recipient's Constitution modifier to the total HP recovered, minimum 1 HP restored.

Apply this modifier once per healing effect, regardless of the number of dice rolled.

Consider *Cure Wounds*, which normally heals 1d6 plus another 1d6 for every two priest levels (Core p. 58).

| Priest level | CON −2 | CON +0 | CON +2 | CON +4 |
|---|---:|---:|---:|---:|
| 1 | 2.0 | 3.5 | 5.5 | 7.5 |
| 3 | 5.03 | 7 | 9 | 11 |
| 5 | 8.5 | 10.5 | 12.5 | 14.5 |
| 7 | 12 | 14 | 16 | 18 |

The relative benefit naturally diminishes as healing magic becomes more powerful.

However, a highly durable fighter receiving repeated healing could become quite difficult to kill. It also punishes low-CON characters twice because they already have a shorter death timer.

I'd consider limiting this benefit to **once per successful rest** if repeated healing becomes problematic.

# 5. Constitution and death

Shadowdark already incorporates Constitution into its death timer. I'd preserve that.

| CON modifier | Average rounds before death |
|---:|---:|
| −2 | 1.25 |
| −1 | 1.75 |
| +0 | 2.5 |
| +1 | 3.5 |
| +2 | 4.5 |
| +3 | 5.5 |
| +4 | 6.5 |

But we could also modify the existing recovery roll.

Currently, a dying character who rolls a natural 20 on their turn returns to 1 HP.

### WILL TO LIVE

On each subsequent turn while dying, roll 1d20 + CON modifier. On a result of 20 or higher, regain 1 HP and consciousness. A natural 20 always succeeds.

| CON modifier | Recovery chance per roll |
|---:|---:|
| −2 | 5% |
| −1 | 5% |
| +0 | 5% |
| +1 | 10% |
| +2 | 15% |
| +3 | 20% |
| +4 | 25% |

**I actually think this might be too powerful.** High-CON characters already have more opportunities to make recovery rolls because they have longer death timers. This compounds both benefits.

I'd probably leave the natural 20 rule alone.

# 6. Constitution and exhaustion

This is where I think Constitution could really shine in Shadowdark.

Shadowdark is fundamentally an exploration and resource-management game. Endurance should matter.

### ENDURANCE

The GM may call for a Constitution check when a character pushes beyond their physical limitations.

| Circumstance | DC |
|---|---:|
| Sleeping in uncomfortable conditions | 9 |
| Traveling an additional hex | 12 |
| Going without adequate food | 12 |
| Remaining awake beyond 24 hours | 12 |
| Traveling through extreme heat or cold | 15 |
| Performing prolonged strenuous labor | 15 |
| Surviving severe dehydration | 18 |

Failure results in fatigue.

### FATIGUE

| Level | Effect |
|---:|---|
| 1 | Disadvantage on physical ability checks |
| 2 | Movement reduced by half |
| 3 | Cannot perform strenuous activity |
| 4 | Collapse from exhaustion |

A successful rest with adequate food and water removes one level of fatigue.

This gives Constitution considerable importance during wilderness expeditions, dungeon delving, forced marches and survival adventures.

My only hesitation is introducing another condition track into an otherwise lightweight game.

# 7. Constitution and permanent injuries

Here's another possibility that I particularly like for an old-school campaign.

### SURVIVING DEATH

Whenever a character recovers from 0 HP during an adventure, make a DC 12 Constitution check.

On a failure, roll on the following injury table.

| d8 | Injury |
|---:|---|
| 1 | Broken ribs. Disadvantage on strenuous physical checks. |
| 2 | Concussion. Disadvantage on Intelligence checks. |
| 3 | Injured leg. Movement reduced by half. |
| 4 | Injured arm. Cannot wield two-handed weapons. |
| 5 | Internal bleeding. Lose 1 HP after each combat. |
| 6 | Damaged eye. Disadvantage on ranged attacks. |
| 7 | Shaken. Disadvantage on morale-related checks. |
| 8 | Impressive scar. No mechanical penalty. |

Most injuries could heal after several days of proper rest.

This introduces consequences for repeatedly dropping to 0 HP, while allowing physically resilient characters to withstand more punishment without accumulating injuries.

It also discourages the familiar cycle of falling unconscious, receiving minimal healing, and immediately returning to combat.

# 8. Constitution and encumbrance

This might be the most overlooked possibility.

Shadowdark currently makes Strength particularly valuable through gear slots. Constitution could influence how long someone can carry an excessive load.

### OVERBURDENED

A character may temporarily carry additional gear slots equal to their positive Constitution modifier.

While carrying this additional weight, the character must succeed on a DC 12 Constitution check after each hour of strenuous travel or become fatigued.

Strength determines how much you can carry comfortably. Constitution determines how long you can endure carrying more.

This gives Constitution a direct relationship with treasure extraction, one of the fundamental activities in Shadowdark.

---

# What I would actually implement

I wouldn't introduce all these mechanics simultaneously. That would risk turning Constitution into the very sort of mandatory ability score you're trying to avoid.

I'd start with this collection:

| Mechanic | Recommendation |
|---|---|
| Starting HP | Retain existing rule |
| HP per level | No CON bonus |
| Death timer | Retain existing rule |
| Death recovery | Retain natural 20 |
| Interrupted rest | Retain existing rule |
| Forced march and endurance | Retain and expand |
| System Shock | Introduce |
| Catch Your Breath | Introduce |
| Magical healing bonus | Defer for playtesting |
| Permanent injuries | Optional campaign rule |
| Fatigue | Optional campaign rule |

## One final thought

There's something philosophically interesting about how the six ability scores could function in your version of Shadowdark.

| Ability | Primary significance |
|---|---|
| Strength | Physical power and carrying capacity |
| Dexterity | Precision, agility and defense |
| Constitution | Endurance, recovery and survival |
| Intelligence | Knowledge and arcane magic |
| Wisdom | Perception and divine magic |
| Charisma | Influence, negotiation and leadership |

I'd want a character with 8 Constitution to be entirely playable. They simply need to be more careful about pushing themselves, recovering from wounds and surviving prolonged expeditions.

A character with 18 Constitution should inspire the party to say, *"How is that bastard still going?"*

That's the fantasy I'd build Constitution around.

2026-12-26 11:44:47

---

<a id="message-20"></a>

### 20 · User

I definitely like the Surviving Death option. That makes getting knocked down dangerous in a way that I love. I think that's amazing. Dislike the encumbrance option. It's just a bit too tedious to keep track of who's overburdened.

Maybe replace extra carrying capacity for a character away from strength and use con. Then add to the Fighter class so they can use either con or str, depending on which is higher. This would allow other classes to carry a bit more if they have a high con, but not penalize them for anything lower than 10.

---

<a id="message-21"></a>

### 21 · Assistant · progress note

I’ll check the gear slot and Fighter rules through MCP, especially how the Fighter’s existing bonus would interact with your change.

---

<a id="message-22"></a>

### 22 · Assistant

I think that's a much cleaner solution. It gives Constitution an everyday purpose without introducing another resource or condition to track.

Interestingly, the existing Fighter class already provides a perfect opportunity to implement this.

I checked the MCP source, and the current rules are:

- **Gear Slots (pp. 34–35):** Strength score or 10, whichever is higher.
- **Fighter — Hauler (p. 18):** Add your Constitution modifier, if positive, to your gear slots.

I'd propose the following replacements.

## Gear Slots

You can carry a number of items equal to your Constitution score or 10, whichever is higher.

Unless otherwise noted, all gear besides typical clothing fills one gear slot. Bulky or unwieldy items may occupy additional slots.

## Fighter

**Hauler.** You may use your Strength or Constitution score, whichever is higher, to determine your available gear slots.

---

### What this looks like in practice

| Character | STR | CON | Current slots | Proposed slots |
|---|---:|---:|---:|---:|
| Fighter | 18 | 14 | 20 | 18 |
| Fighter | 14 | 18 | 18 | 18 |
| Fighter | 16 | 8 | 16 | 16 |
| Priest | 14 | 16 | 14 | 16 |
| Thief | 8 | 14 | 10 | 14 |
| Wizard | 7 | 16 | 10 | 16 |
| Wizard | 8 | 7 | 10 | 10 |
| Thief | 14 | 9 | 14 | 10 |

There is one thing I'd consider, however. This slightly weakens the Fighter's existing Hauler talent, particularly for fighters with high Strength and Constitution.

### Alternative Hauler

**Hauler.** Use your Strength or Constitution score, whichever is higher, to determine your gear slots. Add the modifier of the other stat, if positive.

| STR | CON | Current | Proposed | Alternative |
|---:|---:|---:|---:|---:|
| 18 | 14 | 20 | 18 | 20 |
| 14 | 18 | 18 | 18 | 20 |
| 16 | 16 | 19 | 16 | 19 |
| 18 | 18 | 22 | 18 | 22 |
| 16 | 8 | 16 | 16 | 16 |

I'd lean toward the alternative because it preserves the Fighter's exceptional carrying capacity while accommodating different physical builds.

## Constitution's new identity

Combined with your other changes, Constitution now governs:

| Mechanic | Frequency |
|---|---|
| Starting HP | Character creation |
| Gear capacity | Constant |
| Holding breath | Situational |
| Forced marches | Exploration |
| Interrupted rest | Resting |
| Death timer | Upon reaching 0 HP |
| Surviving Death | Upon recovering from 0 HP |
| System Shock | Exceptional circumstances |

No additional HP per level. No Constitution-based saving throws. No encumbrance tracking beyond the existing gear slots.

And there's a particularly nice consequence for Shadowdark's gameplay loop.

**Constitution now directly influences advancement potential.** Characters with greater endurance can carry more treasure out of the dungeon, which can translate into more XP for the entire party.

Meanwhile, Strength remains important for melee attacks, damage, forcing doors, lifting obstacles and other feats of physical power.

A powerful character can lift the treasure chest. A hardy character can carry its contents through six miles of underground passages.

That distinction feels right to me.

2026-12-26 11:52:19

---

<a id="message-23"></a>

### 23 · User

In your table with a priest, how does it get 14 slots? Priests only get 10. They don't use strength. I wouldn't give extra slots to anyone based on CON bonus. Just based on CON score.

---

<a id="message-24"></a>

### 24 · Assistant · progress note

I’ll check the priest entry for a class-specific gear limit.

---

<a id="message-25"></a>

### 25 · Assistant

Actually, the published Shadowdark rules apply Strength-based gear slots to **all classes**, including priests.

I verified both passages through the MCP server.

**Core, pp. 34–35, Gear Slots:**
> You can carry a number of items equal to your Strength stat or 10, whichever is higher.

The Priest class (pp. 20–21) provides an exemption for the holy symbol but doesn't override the general carrying capacity rule.

That's where the 14 slots came from.

However, for your proposed house rule, I'd simplify it exactly as you've described.

### Gear Slots
You can carry a number of items equal to your Constitution score or 10, whichever is higher.

### Fighter — Hauler
You may use your Strength score instead of your Constitution score when determining gear slots.

| Character | STR | CON | Gear slots |
|---|---:|---:|---:|
| Fighter | 18 | 14 | 18 |
| Fighter | 14 | 18 | 18 |
| Priest | 14 | 16 | 16 |
| Thief | 16 | 8 | 10 |
| Wizard | 7 | 14 | 14 |

No modifiers. No stacking. Minimum 10 slots for everyone.

2026-12-26 11:54:47

---

<a id="message-26"></a>

### 26 · User

I see, I think we've been playing wrong. LOL.

Then I'd adjust it as follows.

You can carry as many items equal to your CON stat or 10, whichever is higher.

Then adjust "Hauler" to say "You can carry as many items equal to your CON stat or STR stat or 10, whichever is higher. Use the non-used stat bonus as extra slots (if it's positive).

---

<a id="message-27"></a>

### 27 · Assistant · progress note

I’ll check the stat modifier table so the examples match Shadowdark’s numbers.

---

<a id="message-28"></a>

### 28 · Assistant

LOL. And now we've come full circle. I think this is the version I'd settle on.

## Gear Slots

You can carry a number of items equal to your Constitution stat or 10, whichever is higher.

## Fighter — Hauler

You can carry a number of items equal to your Strength stat, Constitution stat, or 10, whichever is highest. Add the lower stat's modifier, if positive, to your gear slots.

### Examples

| Class | STR | CON | Base slots | Hauler bonus | Total |
|---|---:|---:|---:|---:|---:|
| Fighter | 18 | 16 | 18 | +3 | **21** |
| Fighter | 16 | 18 | 18 | +3 | **21** |
| Fighter | 14 | 14 | 14 | +2 | **16** |
| Fighter | 16 | 8 | 16 | — | **16** |
| Fighter | 9 | 9 | 10 | — | **10** |
| Priest | 14 | 16 | 16 | — | **16** |
| Thief | 16 | 12 | 12 | — | **12** |
| Wizard | 8 | 14 | 14 | — | **14** |

This accomplishes several things:

- Makes Constitution valuable to every class.
- Preserves the Fighter's existing maximum carrying capacity.
- Rewards Fighters who invest in both physical stats.
- Maintains a minimum of 10 slots.
- Introduces zero additional bookkeeping.

Combine this with **Surviving Death**, traditional saving throws and the existing death timer, and I think you've solved your Constitution problem without inflating HP.

2026-12-26 12:00:48

---

<a id="message-29"></a>

### 29 · User

Noice!

---

<a id="message-30"></a>

### 30 · Assistant · progress note

That’s a house rule I’d put straight on the character sheet.

---

<a id="message-31"></a>

### 31 · Assistant

And the best part is that it still feels like Shadowdark. 😄

2026-12-26 12:01:33

---

<a id="message-32"></a>

### 32 · User

Well, when I eventually create my Shadowdark/Basic D&D hybrid, this will all go towards it. It will go from 1-25 levels. 1-15 is pretty much how we have outlined Shadowdark's 1-14. 7 spell tiers. Roll to cast. After level 15, no more HP gain (maybe then CON will give you extra HP). Levels 16-25 are for really high level play. Tier 7 spells don't show up for MUs until around 18th level or so...so they're even MORE out of reach. Levels 1-5 are low level adventures. 6-10 = local heroes and well known. 11-15 = regional powers (your actions affect kingdoms). 16-20 = contintental powers. 20-24 = planar powers and such. A level 11 player in this system would be akin to a "name" level PC in Basic D&D.

---

<a id="message-33"></a>

### 33 · Assistant · progress note

I’ll sketch how the spell tiers could line up with those five stages of play, especially the jump at name level.

---

<a id="message-34"></a>

### 34 · Assistant

Now **this** is a game I'd be interested in playing.

What you're describing captures something I particularly like about BECMI: the fundamental nature of the campaign changes as characters advance. Eventually, the characters outgrow the traditional dungeon-crawling campaign.

I'd build the entire system around that progression.

# Campaign progression

| Levels | Standing | Sphere of influence | Typical adventures |
|---|---|---|---|
| 1–5 | Adventurers | Personal | Dungeons, ruins, wilderness survival |
| 6–10 | Local heroes | Local | Regional threats, guilds, settlements |
| 11–15 | Lords and champions | Regional | Strongholds, armies, kingdoms |
| 16–20 | Legendary heroes | Continental | Empires, ancient powers, world-threatening events |
| 21–24 | Mythic heroes | Planar | Other planes, archdemons, divine politics |
| 25 | Immortal candidates | Cosmic | Apotheosis, reshaping reality, ultimate destiny |

I'd reserve level 25 for something truly special. That's where I'd start borrowing inspiration from Basic D&D's Immortals rules.

## Magic-user spell progression

I'd deliberately slow spell acquisition as characters become more powerful.

| Character level | New spell tier | Casting DC |
|---:|---:|---:|
| 1 | 1 | 11 |
| 3 | 2 | 12 |
| 5 | 3 | 13 |
| 7 | 4 | 14 |
| 10 | 5 | 15 |
| 14 | 6 | 16 |
| 18 | 7 | 17 |

This creates a very interesting progression.

- **Level 5:** Fireball changes battlefield combat.
- **Level 7:** Powerful battlefield control becomes available.
- **Level 10:** The magic-user approaches name level with extraordinary magical capabilities.
- **Level 14:** Magic begins influencing entire kingdoms.
- **Level 18:** Reality-altering magic becomes accessible.
- **Levels 19–25:** Characters pursue magical mastery, research, artifacts and unique spells.

There is something particularly appealing about a magic-user spending **17 levels chasing the knowledge of Wish**.

## Hit point progression

I'd seriously consider your idea of stopping normal HP progression at level 15.

| Levels | HP advancement |
|---|---|
| 1 | Class hit die + CON modifier |
| 2–15 | Class hit die |
| 16–25 | Positive CON modifier only |

Assuming Shadowdark-style hit dice, a Fighter with 16 Constitution would look approximately like this:

| Level | Average HP |
|---:|---:|
| 1 | 7.5 |
| 5 | 25.5 |
| 10 | 48 |
| 15 | 70.5 |
| 20 | 85.5 |
| 25 | 100.5 |

However, I'd consider capping post-15th-level HP gains at +2 per level. Otherwise, Constitution could once again become disproportionately important.

Another possibility that I particularly like is awarding HP only at odd levels after 15th, equal to the positive Constitution modifier.

That would give our Fighter approximately 85.5 HP at level 25.

Even the most powerful mortal heroes would remain mortal.

## Level 11 — Name level

I'd make this a significant mechanical milestone for every class.

| Class | Name-level opportunity |
|---|---|
| Fighter | Establish a stronghold and attract soldiers |
| Magic-user | Establish a tower, attract apprentices and conduct magical research |
| Cleric | Establish a temple or religious order |
| Thief | Establish a guild and intelligence network |
| Ranger | Establish a frontier domain and attract wardens |
| Druid | Establish a sacred grove and influence a natural territory |
| Paladin | Establish a knightly order |

Characters could decline these opportunities, of course.

I'd also want domain management to operate at a relatively abstract level. Maintaining Shadowdark's simplicity would be important even when managing a kingdom.

## Level 16 — A fundamental change in advancement

This is where I'd consider changing **how characters earn XP**.

Treasure is an excellent motivation for low-level adventurers. It's considerably less compelling for someone who owns three castles, commands an army and controls a prosperous duchy.

| Levels | Primary sources of XP |
|---|---|
| 1–5 | Treasure, exploration, survival |
| 6–10 | Treasure, discoveries, significant accomplishments |
| 11–15 | Domain development, legendary treasure, political achievements |
| 16–20 | Continental threats, great works, historical accomplishments |
| 21–25 | Planar discoveries, divine challenges, cosmic achievements |

Imagine a level 19 magic-user earning XP for discovering a lost school of magic, or a level 17 Fighter earning XP for uniting seven warring kingdoms.

Those accomplishments should matter mechanically.

## One potential problem with roll-to-cast

This is something I'd address early in the design.

Shadowdark's random talent progression can produce substantial spellcasting bonuses. Extending that progression over 25 levels could eventually trivialize casting checks.

A magic-user with a +12 spellcasting bonus would have an 80% chance of successfully casting *Wish* at DC 17, before accounting for advantage.

I'd consider:

- Capping numerical spellcasting bonuses.
- Introducing separate high-level talent tables.
- Requiring rare components for certain extraordinary spells.
- Making tier 7 spells discoverable exclusively through adventuring and research.
- Retaining increasingly dangerous magical mishaps.

I'd particularly favor that fourth option.

**Reaching level 18 grants the capacity to comprehend tier 7 magic. It doesn't automatically grant knowledge of a tier 7 spell.**

Finding *Wish* might be the objective of an entire campaign arc.

## The identity of the game

What I think you're arriving at is a combination of several excellent design traditions.

| Inspiration | Contribution |
|---|---|
| Shadowdark | Speed, simplicity, resource management, roll-to-cast |
| Basic D&D | Class identity, exploration, treasure-driven advancement |
| Expert D&D | Wilderness exploration and name-level play |
| Companion D&D | Domains, warfare and political influence |
| Master D&D | Legendary adventures and extraordinary magic |
| AD&D | Traditional saving throws, class differentiation and dangerous magic |
| Immortals | Aspirational endgame |

The design principle I'd protect above everything else is that **power should expand the scope of play faster than it inflates character statistics.**

A 25th-level Fighter should be terrifying because of their legendary abilities, experience, equipment, reputation and the armies that answer their call. A sufficiently dangerous dragon should still give them reason to draw their sword carefully.

2026-12-26 12:05:55

---

<a id="message-35"></a>

### 35 · User

I would either move talents to a 3d6 based system and limit talent acquisition post 15th level...OR...keep 2d6 and have different tables for different tiers of play. So levels 6-10 would get different talent tables than levels 1-5.

---

<a id="message-36"></a>

### 36 · Assistant · progress note

I’ll check the Fighter and Wizard tables through MCP and compare how often each dice system would award their strongest talents.

---

<a id="message-37"></a>

### 37 · Assistant

I'd lean heavily toward **keeping 2d6 and introducing different talent tables for each tier of play**.

It solves the numerical inflation problem while giving you an opportunity to fundamentally change how each class develops throughout its career.

There's also something exciting about reaching a level that unlocks an entirely new talent table. Players will look forward to that.

## 1. Talent progression

| Levels | Talent table | Talent rolls |
|---|---|---|
| 1–5 | Adventurer | 1, 3, 5 |
| 6–10 | Heroic | 7, 9 |
| 11–15 | Name | 11, 13, 15 |
| 16–20 | Legendary | 17, 19 |
| 21–25 | Mythic | 21, 23, 25 |

That's 13 talent rolls across a character's entire career.

Alternatively, I'd consider reducing acquisition after level 15 even with separate tables.

| Levels | Talent rolls |
|---|---|
| 1–5 | 1, 3, 5 |
| 6–10 | 7, 9 |
| 11–15 | 11, 13, 15 |
| 16–20 | 18 |
| 21–25 | 21, 24 |

Level 25 would grant a unique class capstone.

## 2. Why I'd retain 2d6

The existing Shadowdark probability distribution is already quite useful.

| Roll | 2d6 probability | Design purpose |
|---|---:|---|
| 2 | 2.78% | Exceptional talent |
| 3–6 | 38.89% | Common improvement |
| 7–9 | 41.67% | Common improvement |
| 10–11 | 13.89% | Uncommon talent |
| 12 | 2.78% | Exceptional choice |

With 3d6, the extremes become considerably rarer.

| Outcome | 2d6 | 3d6 |
|---|---:|---:|
| Minimum result | 2.78% | 0.46% |
| Maximum result | 2.78% | 0.46% |
| Either extreme | 5.56% | 0.93% |

Across 13 talent rolls, a character has approximately a 52% chance of rolling at least one extreme result using 2d6, compared with approximately 11% using 3d6.

I like the excitement of rolling snake eyes or boxcars.

## 3. The real problem with extending the existing tables

I retrieved the current Fighter and Wizard talent tables through MCP.

The Fighter currently has a 38.89% chance of gaining +1 to melee and ranged attacks on each talent roll.

The Wizard has a 55.56% chance of gaining either +2 Intelligence or +1 to spellcasting checks.

Extrapolate that across 13 talent rolls and you can see where the trouble begins.

Different tables let us deliberately control **when numerical improvements stop and extraordinary abilities begin.**

# Example: Magic-User Talent Progression

These are illustrative homebrew tables rather than finalized mechanics.

## Adventurer Talents (Levels 1–5)

| 2d6 | Talent |
|---|---|
| 2 | Create a random magic item of a chosen type. |
| 3–7 | +2 Intelligence or +1 to spellcasting checks. |
| 8–9 | Gain advantage on casting one known spell. |
| 10–11 | Learn one additional spell of an available tier. |
| 12 | Choose a talent or distribute two stat points. |

Essentially the existing Shadowdark Wizard.

## Heroic Talents (Levels 6–10)

| 2d6 | Talent |
|---|---|
| 2 | Acquire a magical familiar. |
| 3–5 | +1 to spellcasting checks. |
| 6–8 | Learn an additional spell of an available tier. |
| 9–10 | Gain advantage on casting one known spell. |
| 11 | Once per rest, reroll a failed noncritical spellcasting check. |
| 12 | Choose any Adventurer or Heroic talent. |

We've already reduced the frequency of numerical improvements.

## Name Talents (Levels 11–15)

| 2d6 | Talent |
|---|---|
| 2 | Discover the formula for creating a magical staff. |
| 3–5 | Gain advantage on magical research and item creation checks. |
| 6–8 | Learn an additional spell of an available tier. |
| 9–10 | Designate one tier 1 spell that you cannot lose through ordinary casting failure. |
| 11 | Once per rest, roll twice on a magical mishap table and choose the result. |
| 12 | Choose a talent from this or an earlier table. |

Notice that direct spellcasting bonuses have disappeared.

This is also the point where magical research, apprentices, laboratories and towers become important.

## Legendary Talents (Levels 16–20)

| 2d6 | Talent |
|---|---|
| 2 | Bind a magical guardian to your tower or sanctum. |
| 3–5 | Once per rest, reduce the casting DC of one spell by 3. |
| 6–8 | Master one known spell of tier 5 or lower, gaining advantage on its casting checks. |
| 9–10 | Once per rest, maintain focus on two spells simultaneously for up to three rounds. Check each separately. |
| 11 | Once per rest, cast a tier 3 or lower spell without making a spellcasting check. |
| 12 | Choose a Legendary talent. |

## Mythic Talents (Levels 21–25)

| 2d6 | Talent |
|---|---|
| 2 | Discover the secret of creating a permanent extradimensional sanctum. |
| 3–5 | Designate a tier 3 or lower spell that you can cast without speaking or gesturing. |
| 6–8 | Once per rest, maximize a variable numerical effect of a successfully cast spell. |
| 9–10 | Once per rest, attempt to counter a spell as it is being cast. |
| 11 | Once per rest, treat a critical spellcasting failure as an ordinary failure. |
| 12 | Choose a Mythic talent. |

These abilities would require careful playtesting, but you can see how the character develops without continuously accumulating numerical bonuses.

# 4. What about the Fighter?

This is where separate talent tables get particularly interesting.

| Tier | Potential Fighter talents |
|---|---|
| Adventurer | Weapon mastery, attack bonuses, armor improvements |
| Heroic | Cleave, disarm, shield bash, defensive stance |
| Name | Battlefield command, weapon specialization, multiple attacks |
| Legendary | Slay giants, withstand dragon breath, rally broken armies |
| Mythic | Defy death, challenge supernatural beings, shatter enchantments with a weapon |

Imagine a 21st-level Fighter rolling the following talent.

### Against All Odds

Once per successful rest, when an attack would reduce you to 0 HP, remain standing at 1 HP instead. Immediately make a free attack against the creature responsible, if within reach.

Or:

### Slayer of Legends

When fighting a creature at least four levels higher than you, gain advantage on melee attacks against it.

Or:

### My Sword Is My Answer

Once per successful rest, when targeted by a hostile spell, you may attempt a melee attack roll against the spell's casting DC. On a success, you sever the enchantment and negate its effects against yourself.

That's the kind of Fighter I want standing alongside a Magic-User who can cast *Wish*.

# 5. One additional design decision

I'd establish three universal talent rules.

**Duplicate talents.** Unless a talent explicitly states that it can be acquired multiple times, reroll duplicate results.

**Previous talent tables.** A character may elect to roll on an earlier talent table before rolling the dice.

**Numerical advancement limits.** Permanent numerical bonuses from talents have defined maximums across all tables, preventing players from repeatedly selecting earlier tiers to circumvent progression limits.

That second rule is particularly important to me. A 13th-level Fighter who still wants to improve their fundamental swordsmanship should have that opportunity.

---

## Something else worth considering

Your five tiers of play could become the organizing principle for the entire game.

| System | Adventurer | Heroic | Name | Legendary | Mythic |
|---|---|---|---|---|---|
| Levels | 1–5 | 6–10 | 11–15 | 16–20 | 21–25 |
| Talent tables | I | II | III | IV | V |
| Treasure tables | I | II | III | IV | V |
| Encounter tables | I | II | III | IV | V |
| Magic items | Minor | Greater | Major | Legendary | Artifacts |
| Influence | Personal | Local | Regional | Continental | Planar |
| Holdings | Camp | Residence | Stronghold | Kingdom | Realm |

You could even publish the game in five successive volumes, much like BECMI, with each volume expanding the rules appropriate to that stage of play.

**A group could play an entire campaign using only the first volume.** They wouldn't need to learn anything about domain management, planar travel, magical research or mass combat until those things became relevant.

I think that's a particularly attractive way to preserve Shadowdark's accessibility while supporting the campaign depth of old-school D&D.

2026-12-26 12:10:09

---

<a id="message-38"></a>

### 38 · User

Yeah, that could be neat, really give it the whole BECMI style release of 4 books or boxed sets.

---

<a id="message-39"></a>

### 39 · Assistant · progress note

I’d give the fourth box both high-level stages, with a separate planar booklet the GM can open when the campaign gets there.

---

<a id="message-40"></a>

### 40 · Assistant

I'd actually love to see this as four boxed sets, each with its own identity, artwork, color scheme and introductory adventure.

# The Four Boxed Sets

## 🟥 Set I — Adventurers
**Levels 1–5**

*The dungeon awaits.*

The complete introductory game, capable of supporting an entire low-level campaign.

- Character creation
- Core classes and ancestries
- Adventurer talents
- Spell tiers 1–3
- Classic saving throws
- Dungeon exploration
- Light and resource management
- Basic wilderness travel
- Monsters and treasure
- Introductory dungeon adventure

**Contents:** Player's Handbook, Game Master's Handbook, introductory adventure, dice and character sheets.

## 🟦 Set II — Heroes
**Levels 6–10**

*The world awaits.*

The campaign expands beyond the dungeon into the wilderness and surrounding civilization.

- Heroic talents
- Spell tiers 4–5
- Advanced wilderness exploration
- Hexcrawl procedures
- Naval adventures
- Stronghold acquisition
- Factions and reputation
- Expanded downtime activities
- Magical research
- Regional sandbox adventure

**Contents:** Heroes Handbook, Wilderness Guide, expanded bestiary, regional adventure and hex map.

## 🟩 Set III — Lords
**Levels 11–15**

*The kingdom awaits.*

Characters attain name level and begin shaping the political landscape.

- Name-level talents
- Spell tier 6
- Domain management
- Stronghold construction
- Guilds, temples and magical academies
- Armies and mass combat
- Diplomacy and political intrigue
- Magical item creation
- Advanced monsters and treasure
- Kingdom-threatening campaign

**Contents:** Lords Handbook, Dominion Rules, Warfare and Siegecraft, campaign adventure and kingdom map.

## ⬛ Set IV — Legends
**Levels 16–25**

*Beyond the mortal world.*

The final boxed set encompasses both legendary and mythic play.

- Legendary and Mythic talents
- Spell tier 7
- High-level advancement rules
- Artifacts and relics
- Continental warfare
- Planar travel
- Otherworldly civilizations
- Divine intervention
- Demigods and immortal beings
- Unique magical research
- Apotheosis and campaign conclusions

**Contents:** Legends Handbook, Planar Codex, Artifacts and Immortals, epic campaign adventure and cosmological map.

---

## The progression at a glance

| | Adventurers | Heroes | Lords | Legends |
|---|---|---|---|---|
| **Levels** | 1–5 | 6–10 | 11–15 | 16–25 |
| **Highest spell tier** | 3 | 5 | 6 | 7 |
| **HP progression** | Normal | Normal | Normal | Limited |
| **Primary environment** | Dungeon | Wilderness | Kingdom | World and planes |
| **Primary motivation** | Survival | Renown | Influence | Legacy |
| **Typical antagonist** | Goblin king | Dragon | Lich | Demon prince |
| **Scale of failure** | Party dies | Town falls | Kingdom collapses | World changes |

## Something I'd absolutely do

Have all four boxed sets share a single campaign setting, with progressively larger maps.

- **Set I:** A village and its surrounding six miles.
- **Set II:** The barony containing that village.
- **Set III:** The kingdom containing that barony.
- **Set IV:** The entire world and its surrounding planes.

The introductory adventure in the first box could even contain clues to the ultimate antagonist in the fourth box.

Imagine finding a strange, apparently worthless black coin in a goblin's treasure chest at first level, only to discover at 22nd level that it bears the personal seal of an imprisoned god.

That kind of continuity would be wonderful.

And from a publishing perspective, every boxed set would be a complete expansion of the preceding one. You could release the first set, establish a player base, publish adventures, gather actual playtesting feedback and develop the subsequent sets over time.

There's a real opportunity here to capture the experience of **growing up with a roleplaying game** that the original Basic D&D boxed sets provided.

2026-12-26 12:27:05
