# DMForge.ai — Product vision and playtesting conversation

26 December 2026 · Codex · 33 messages  
Follows the [Shadowdark and Basic D&D hybrid design discussion](Shadowdark-Basic-DD-Hybrid-Design-Conversation.md).

## Guide for synthesis with the ChatGPT export

This is a primary-source transcript for future product and architecture work. The guide and speaker labels are editorial. The conversation below preserves the original wording, progress notes, examples, and timestamps. It covers two stretches of the conversation on the same day, from the Rules Cyclopedia discussion through the closing reflection on participation. The export exchange between messages 12 and 13 is omitted.

Use the **User** messages to identify the founder’s intent. **Assistant** messages explore possible designs. The example metrics, prices, product tiers, graph divisions, and roadmap are proposals or illustrations. No customer commitments, measured playtest results, or final architecture decisions are established here.

| Messages | Topic | Founder’s contribution |
|---|---|---|
| [01–03](#message-01) | Rules research | Use the Rules Cyclopedia and Shadowdark graphs through MCP when designing a game. |
| [04–06](#message-04) | Automated playtesting | Run repeated adventures with independent AI player characters, reset their memories between runs, vary party composition, and let the DM improve. |
| [07–09](#message-07) | Publishing and subscriptions | Test adventures before release and explore paid help adapting adventures to a DM’s actual party. |
| [10–12](#message-10) | DMForge.ai at the table and between sessions | Assist the human DM during play, maintain continuity, simulate the world between sessions, and let the DM accept or reject proposed changes. |
| [13–15](#message-13) | Hosting and APIs | Discuss GCP and .NET as possible choices. |
| [16–21](#message-16) | Player companion | Keep Python tooling, explore gRPC, and build a Rust tablet app with a grid inventory, spellbook, maps, and notes. |
| [22–24](#message-22) | Private communication and maps | Let players exchange private messages with the DM and explore maps through what their characters know. |
| [25–27](#message-25) | Between-session messages | Connect weather, trade, and conflict to the world and deliver rumors to individual players. |
| [28–30](#message-28) | Living worlds | Give players discoveries they look forward to sharing with friends. |
| [31–33](#message-31) | Participation and technology | Support role-playing without requiring theatrical performance. Use technology to strengthen interaction at the table. |

Two distinctions matter when combining sources. The enterprise simulation has an AI DM, while the live assistant supports a human DM. The founder wants the simulation DM to learn over time. Freezing its behavior during comparison batches is an assistant suggestion for experimental control.

## Transcript

<a id="message-01"></a>

### 01 · User

makes me want to get the RC.xml completed faster so we can ingest it into JSONL and create a rules graph for the MCP server so we can use it when building out the game.

---

<a id="message-02"></a>

### 02 · Assistant · progress note

The gear-slot discussion is a good example of where having both rulesets available would pay off.

---

<a id="message-03"></a>

### 03 · Assistant

Exactly! And this conversation is a perfect demonstration of why we're building the rules graphs in the first place.

Imagine having both rulesets available through MCP and asking:

> I'm replacing Shadowdark's saving throw system with the Rules Cyclopedia's categorical saving throws. Identify every affected mechanic in both systems, compare their mathematical progression, and recommend a compatible implementation.

We could systematically explore:

- **Saving throws** — Class progression, monster resistance and spell interactions.
- **Constitution** — HP progression, survival and endurance.
- **Spellcasting** — Seven spell tiers with roll-to-cast mechanics.
- **Name-level advancement** — Strongholds, followers and domain management.
- **High-level play** — Mass combat, planar adventures and immortality.
- **Treasure and advancement** — Reconciling two different XP economies.

And eventually, we'd have three independent graphs:

```text
Shadowdark              Rules Cyclopedia
     │                         │
     └────────────┬────────────┘
                  │
          Comparative Analysis
                  │
           Your Hybrid RPG
                  │
        Independent Rules Graph
```

The third graph is what really excites me. As you develop your own ruleset, we could use the same mechanical dependency analysis to identify inconsistencies, unintended consequences and overlooked interactions **before publishing the game**.

You'd effectively have a rules development environment capable of performing regression testing on a tabletop RPG.

That's a considerably more interesting application than simply looking up rules.

2026-12-26 12:33:59

---

<a id="message-04"></a>

### 04 · User

Oh, definitely. Long term goals around he SaaS are huge. I eventually want an AI that can build characters, run as DM, and run different parties through pre-made adventures using AI. Each PC is an independent AI that runs a character while 1 acts as DM. It runs through an adventure 100 times with the party and determines if it's balanced or needs adjustment. Then it adjusts the party and does it again. All behind the scenes. Same DM each time so it always improves itself. Each AI PC is unique and has no memory of previous runs. That way you could design an entire adventure and have it playtested by hundreds of individual agents to determine if it's good or trash.

---

<a id="message-05"></a>

### 05 · Assistant · progress note

I’d separate the DM’s learning between batches from the playtests used to judge balance. That lets the DM improve while keeping the comparison fair.

---

<a id="message-06"></a>

### 06 · Assistant

Now **that** is where I think your SaaS could become something genuinely special.

You're describing an **automated tabletop RPG playtesting laboratory**.

Imagine an adventure publisher uploading an adventure, selecting a ruleset, configuring the intended difficulty and coming back the following morning to a comprehensive playtesting report.

## 1. The simulation architecture

```text
                Adventure
                    │
              AI Dungeon Master
                    │
        ┌──────┬────┴────┬──────┐
        │      │         │      │
     Fighter  Thief   Cleric  Wizard
        │      │         │      │
        └──────┴────┬────┴──────┘
                    │
             Rules Engine
                    │
             Session Record
                    │
              AI Evaluator
                    │
           Playtesting Report
```

Each player agent would have:

- An independent character sheet.
- A personality and motivations.
- A preferred play style.
- A level of tactical competence.
- Knowledge limited to what the character has experienced.
- No memory of previous simulations.
- No access to the adventure's hidden information.

The DM would have access to the adventure, rules, maps, monsters and relevant campaign state.

## 2. Different player archetypes

I wouldn't limit the variation to character classes. Human players approach adventures very differently.

| Archetype | Behavior |
|---|---|
| Optimizer | Maximizes mechanical effectiveness |
| Explorer | Investigates every possible location |
| Cautious | Avoids unnecessary risks |
| Aggressive | Prefers combat solutions |
| Roleplayer | Makes decisions consistent with character motivations |
| Completionist | Attempts every objective |
| Opportunist | Prioritizes treasure and personal gain |
| Novice | Makes plausible tactical mistakes |
| Problem Solver | Seeks unconventional solutions |
| Chaos Agent | Tests unusual interactions and assumptions |

An adventure might be perfectly balanced for four experienced optimizers and absolutely brutal for ordinary players.

That's information a designer would want.

## 3. The playtesting campaign

For example, suppose someone creates a Shadowdark adventure intended for four 3rd-level characters.

| Simulation batch | Party configuration | Runs |
|---|---|---:|
| A | Standard balanced party | 100 |
| B | No healer | 100 |
| C | No spellcasters | 100 |
| D | Three characters | 100 |
| E | Six characters | 100 |
| F | Four 2nd-level characters | 100 |
| G | Four 4th-level characters | 100 |
| H | Inexperienced players | 100 |
| I | Highly optimized players | 100 |
| J | Randomized parties | 100 |
| | **Total** | **1,000** |

## 4. The resulting report

An illustrative report might look something like this.

### The Crypt of the Forgotten King

**Intended level:** 3  
**Recommended party size:** 4  
**Simulations:** 1,000

| Metric | Result |
|---|---:|
| Adventure completion | 68.4% |
| Total party kills | 14.2% |
| At least one character death | 47.6% |
| Voluntary retreat | 17.4% |
| Primary objective discovered | 91.3% |
| Secret treasure discovered | 23.7% |
| Average torches consumed | 7.3 |
| Average rests required | 1.8 |

### Critical findings

| Location | Finding | Severity |
|---|---|---|
| Room 7 | Poison trap accounts for 31% of all character deaths | High |
| Room 12 | Required clue missed by 42% of parties | Critical |
| Room 16 | Encounter routinely bypassed through unintended route | Moderate |
| Room 19 | Treasure insufficient to justify encounter risk | Low |
| Room 23 | Final encounter disproportionately lethal without a priest | High |

### Recommended adjustments

- Reduce the poison trap DC from 18 to 15.
- Introduce a second route to discovering the essential clue.
- Reduce the final encounter from six skeletons to four.
- Increase the treasure available before the final encounter.

Then the system could apply proposed changes to an isolated adventure revision and rerun the same simulations.

## 5. Regression testing adventures

This is the part I'd find particularly compelling as a designer.

| Metric | Original | Revised |
|---|---:|---:|
| Completion rate | 68.4% | 84.1% |
| Total party kills | 14.2% | 5.8% |
| Essential clue discovered | 58% | 94% |
| Average deaths per party | 1.2 | 0.6 |

*All figures above are hypothetical.*

The publisher could decide whether those changes align with the intended experience. A tournament death dungeon and an introductory adventure would have very different success criteria.

## 6. The importance of the DM's memory

I'd retain your idea of a persistent DM, with one important distinction.

The DM should accumulate expertise between testing campaigns, while its behavior remains fixed during controlled comparison batches.

Otherwise, by simulation 100, the DM might have unconsciously learned to compensate for poorly designed encounters, provide better hints or steer characters away from dangerous locations.

I'd maintain separate components:

- **DM:** Runs the adventure impartially.
- **Evaluator:** Identifies problems across simulations.
- **Designer:** Recommends adventure modifications.
- **Trainer:** Improves the DM between versioned testing campaigns.

That separation would also let you rerun historical tests against newer DM versions.

## 7. Where the rules graph becomes critical

This is exactly why the work we're doing now matters.

The LLM shouldn't be responsible for remembering every rule, calculating every modifier or determining whether an action is mechanically legal.

I'd eventually separate the responsibilities like this:

| Component | Responsibility |
|---|---|
| Rules graph | Mechanical relationships and dependencies |
| JSONL corpus | Authoritative rules text |
| Deterministic rules engine | Dice, combat, spell resolution and resource accounting |
| AI player | Decisions, tactics and roleplaying |
| AI DM | Narration, adjudication and world interaction |
| Adventure graph | Locations, encounters, clues and objectives |
| Simulation engine | Execution, reproducibility and state management |
| Analytics engine | Statistical analysis and recommendations |

The deterministic rules engine would be especially important for controlling token consumption across thousands of simulations.

## 8. And then there's your own RPG

Imagine testing the saving throw system we just designed.

Run the same adventure with identical starting conditions against:

- Standard Shadowdark.
- Shadowdark with traditional saving throws.
- Shadowdark with your modified Constitution mechanics.
- Your complete hybrid ruleset.

You could measure whether saving throws actually weaken spellcasters too much, whether Constitution becomes sufficiently valuable, whether Fighters dominate high-level combat, and whether your alternative talent tables introduce unforeseen balance problems.

You could even simulate a campaign from levels 1–25 and identify where the mathematical progression begins breaking down.

AI playtesting would still need human playtesting to establish whether something is genuinely *fun*. But it could expose mechanical problems, resource imbalances, inaccessible content and unintended interactions long before a human group sits down at the table.

**You could playtest the adventure, the characters, the ruleset and the interactions between all three.**

That's a remarkably powerful long-term vision.

2026-12-26 12:37:05

---

<a id="message-07"></a>

### 07 · User

Imagine if Wizards of the Coast had a tool like this...they could test their work prior to releasing it, reduce risk that gamers would love or hate their adventure, maybe even offer a side subscription to allow an AI to help a DM adjust an adventure for their given party...this could be a very financially viable tool.

---

<a id="message-08"></a>

### 08 · Assistant · progress note

The DM subscription has a clear use case even before a publisher adopts the playtesting system.

---

<a id="message-09"></a>

### 09 · Assistant

Absolutely. And I think you're actually describing **three distinct commercial products built on the same underlying technology.**

## 1. Publisher Edition — Adventure validation

**Customers:** Wizards of the Coast, Paizo, The Arcane Library, independent publishers and adventure designers.

A publisher could submit an adventure before publication and receive:

- Encounter difficulty analysis.
- Simulated playtesting across party compositions.
- Mechanical rules consistency checks.
- Treasure and advancement analysis.
- Identification of narrative bottlenecks.
- Detection of unintended shortcuts and exploits.
- Estimated adventure duration.
- Regression testing between revisions.
- Compatibility testing against supplemental rules.

Imagine being able to establish publishing quality standards that an adventure must satisfy before entering final production.

This could also become an enterprise product licensed directly to major publishers.

## 2. DM Edition — Personalized adventure preparation

This is where I think the recurring subscription opportunity becomes particularly interesting.

Imagine a DM purchasing a published adventure, importing their players' character sheets and asking:

> I'm running this adventure Saturday. I have three players instead of five. They're one level below the recommended level, nobody is playing a healer, and my players prefer exploration over combat. What should I change?

The system could simulate the adventure using those specific characters and produce:

- Adjusted encounter recommendations.
- Alternative monster compositions.
- Treasure adjustments.
- Additional opportunities for healing.
- Encounters likely to overwhelm the party.
- Suggested changes to accommodate house rules.
- Alternative solutions to problems requiring absent character abilities.

And because the system understands the actual mechanics, it could explain **why** each adjustment is recommended.

## 3. Game Designer Edition — Ruleset engineering

This might be the most technically distinctive offering.

A game designer could ask:

> What happens if I eliminate Constitution bonuses to hit points and replace them with Constitution-based gear capacity and injury resistance?

The platform could:

1. Identify affected mechanical dependencies.
2. Generate a proposed ruleset revision.
3. Create representative characters.
4. Simulate encounters and adventures.
5. Compare outcomes against the original ruleset.
6. Identify unintended consequences.
7. Produce a balance and compatibility report.

You'd essentially be providing automated regression testing for tabletop game design.

## 4. Potential commercial model

Purely illustrative pricing hypotheses to validate through customer research:

| Product | Potential pricing |
|---|---:|
| DM Assistant | $10–15/month |
| DM Advanced Simulation | $20–30/month |
| Independent Adventure Designer | $40–75/month |
| Professional Publisher | $200–500/month |
| Enterprise Publisher | Negotiated annual licensing |
| Additional simulation capacity | Usage-based |

The biggest economic question would be simulation costs. Running thousands of adventures through independent AI agents could consume enormous amounts of inference.

That's another reason the rules graph, deterministic mechanics and reduced context requirements are so important.

## 5. The long-term competitive advantage

The strongest asset could eventually be the accumulated, appropriately licensed simulation data.

Imagine having millions of recorded encounters across hundreds of adventures and thousands of party configurations.

You could begin answering questions empirically:

- Which monsters consistently outperform their assigned difficulty?
- Which character abilities disproportionately affect adventure completion?
- How much treasure produces a desired advancement curve?
- Which encounter designs disproportionately punish inexperienced players?
- Which house rules introduce the greatest balance changes?

With human playtest data to calibrate those simulations, the recommendations could become increasingly reliable.

There would still be an important distinction between predicting mechanical outcomes and predicting whether human beings enjoy an adventure. Both would need validation.

## 6. What I'd build first

If this were the product roadmap, I'd start here.

| Phase | Deliverable |
|---|---|
| 1 | Rules graph generation and validation |
| 2 | Deterministic character generation |
| 3 | Deterministic combat resolution |
| 4 | Automated encounter simulations |
| 5 | Adventure ingestion and representation |
| 6 | Independent AI player agents |
| 7 | AI DM and complete adventure simulations |
| 8 | Publisher analytics and DM subscriptions |

Phase 4 alone could produce a commercially testable product. You wouldn't need to solve autonomous dungeon mastering before demonstrating value.

And Shadowdark is an excellent initial environment for developing the technology because of its relatively compact mechanical system.

---

The interesting thing is that we started this project with a relatively straightforward objective: **reduce the amount of context an LLM needs to accurately answer questions about tabletop RPG rules.**

That same infrastructure could eventually underpin a platform for designing, testing, publishing and running tabletop RPGs.

I would definitely preserve this discussion in your future architecture knowledge base.

2026-12-26 12:39:31

---

<a id="message-10"></a>

### 10 · User

It's all part of my DMForge.ai Saas vision. This is more the enterprise side. The client facing side is a real-time DM assistant tool to be used in at-table-play. Not an AI DM, but an AI that is listening constantly, helping the DM play a session, record notes, keep track of what happened, player decisions, etc. It also has a planning mode where the client (a regular everyday DM) can plan his upcoming session, ensure that his PCs are challenged, create recaps for players, track what's going on in the world, simulate dungeon denizens actions while players are at home carousing, etc. This is where I think there are clear deficencies in the DM tool arena. Imagine your players explore a dungeon and clear out 10 rooms, then go back to town to rest. What happens in the 2 days they're gone? Instead of the DM thinking through it and putting it together, the AI does it, produces a suggestion for the DM, and the DM either accepts or rejects the suggested alterations. It becomes a proposal/acceptance system.

---

<a id="message-11"></a>

### 11 · Assistant · progress note

The two-day dungeon example makes the key design question concrete. What can the assistant record as fact, and what needs the DM’s approval?

---

<a id="message-12"></a>

### 12 · Assistant

**DMForge.ai** makes considerably more sense to me now that I understand the complete vision.

You're building an assistant that gives the DM the ability to maintain a living, persistent world without requiring them to personally manage every moving part.

And I think your **proposal/acceptance system** could become the defining design principle of the entire product.

# DMForge.ai

## 1. The two primary modes

| Session Mode | Planning Mode |
|---|---|
| Real-time assistance | Between-session preparation |
| Passive listening | Adventure development |
| Automatic session notes | World simulation |
| Rules clarification | Encounter balancing |
| NPC tracking | NPC decision-making |
| Player decision tracking | Consequence analysis |
| Initiative and combat tracking | Adventure preparation |
| Timeline management | Campaign management |
| Automatic bookmarking | Player-facing recaps |

Both modes operate against the same persistent campaign state.

## 2. The living dungeon

Your dungeon example is exactly the kind of functionality I'd want as a DM.

Imagine the party spends two days in town after exploring an abandoned dwarven fortress.

During the session, DMForge recorded that:

- The party killed six goblins in the guardroom.
- One goblin escaped.
- The party destroyed the bridge connecting two sections.
- The players left several corpses behind.
- They released a prisoner.
- They discovered a secret entrance.
- They returned to town for two days.

When the DM opens Planning Mode, they receive something like this.

---

### World Simulation — The Fallen Halls

**Elapsed time:** 48 hours  
**Proposed changes:** 7  
**Pending approval:** 7

#### Proposal 01 — Reinforced defenses

The escaped goblin reaches the chieftain and reports the invasion. The remaining goblins establish a barricade outside Room 12 and relocate four guards from Room 19.

**Consequences**
- Room 12 becomes more dangerous.
- Room 19 becomes less defended.
- Goblins are prepared for intruders.

`Accept` · `Modify` · `Reject` · `Regenerate`

#### Proposal 02 — Scavengers arrive

The abandoned corpses attract a pack of giant rats through the drainage tunnels beneath Room 4.

**Consequences**
- A previously cleared room becomes occupied.
- The corpses are partially consumed.
- Evidence of the original battle remains.

`Accept` · `Modify` · `Reject` · `Regenerate`

#### Proposal 03 — The prisoner returns home

The rescued prisoner reaches the nearby village and informs his family of the adventurers' actions. Word spreads to the local magistrate.

**Consequences**
- The party's local reputation improves.
- The magistrate becomes aware of the fortress.
- A potential new adventure opportunity becomes available.

`Accept` · `Modify` · `Reject` · `Regenerate`

#### Proposal 04 — The bridge remains destroyed

The goblins lack sufficient materials to repair the bridge. They establish a temporary rope crossing instead.

`Accept` · `Modify` · `Reject` · `Regenerate`

---

The DM could review all seven proposals in a few minutes. Preparing those consequences manually might otherwise consume a significant portion of their preparation time.

## 3. The most important architectural principle

I'd maintain four distinct types of campaign knowledge.

| State | Meaning |
|---|---|
| **Published** | The original adventure and rules as written |
| **Established** | Events and decisions that have become campaign canon |
| **Proposed** | AI-generated changes awaiting DM approval |
| **Hypothetical** | Simulations and alternative outcomes under consideration |

Only established events and accepted proposals should alter the persistent campaign world. Uncertain observations from session recordings should also be reviewable.

This allows a DM to ask:

> What would happen if the players ignored the goblin fortress for another six months?

They could explore the consequences without committing any of them.

## 4. NPCs with independent motivations

This becomes particularly interesting when you give important NPCs persistent goals, resources, knowledge and relationships.

For example:

### Grishnak, Goblin Chieftain

| Attribute | Current state |
|---|---|
| Objective | Maintain control of the fortress |
| Secondary objective | Recover the dwarven treasury |
| Available warriors | 17 |
| Food supplies | 11 days |
| Known threats | Adventuring party, rival hobgoblins |
| Personality | Paranoid, opportunistic |
| Knowledge | Knows the main entrance was breached |
| Unknown | Party discovered the secret entrance |

The distinction between what the DM knows and what Grishnak knows is critical.

Grishnak shouldn't reinforce a secret entrance he doesn't know the players discovered simply because the AI has access to the session transcript.

That would make the simulation feel artificial and unfair.

## 5. Real-time Session Mode

During actual play, I'd envision a relatively unobtrusive interface.

### Session timeline

| Time | Event |
|---|---|
| 7:04 PM | Party enters the fortress |
| 7:18 PM | Thief discovers concealed passage |
| 7:31 PM | Combat begins in guardroom |
| 7:39 PM | Goblin escapes |
| 8:02 PM | Prisoner rescued |
| 8:24 PM | Bridge destroyed |
| 9:15 PM | Party returns to town |

### DM reminders

- The escaped goblin has been unaccounted for for 46 minutes of game time.
- The party's current torch expires in approximately eight minutes of game time.
- The rescued prisoner previously promised information about the treasury.
- The party has already encountered this merchant under a different name.

### Quick queries

The DM could quietly ask:

- "What was the name of that blacksmith three sessions ago?"
- "Did the players ever return the stolen amulet?"
- "What does the goblin chieftain actually know?"
- "How many days until the eclipse?"
- "What did I establish about resurrection in this campaign?"

That last category alone would be tremendously useful for long-running campaigns.

Session listening would also need explicit participant consent, clear recording controls and configurable retention.

## 6. Planning Mode

I'd organize preparation around the things a DM actually needs to accomplish before a session.

### Suggested preparation dashboard

- **Review last session**
- **Resolve outstanding consequences**
- **Advance the world calendar**
- **Simulate faction activity**
- **Review NPC objectives**
- **Prepare likely encounters**
- **Evaluate party readiness**
- **Generate player recap**
- **Review unresolved plot threads**

Imagine opening DMForge on Thursday evening before Saturday's game and seeing:

> Your players have indicated they intend to return to the fortress. There are 7 pending world changes, 3 unresolved NPC commitments, 2 encounters that may be excessively difficult for the current party, and one campaign event scheduled to occur during their journey.

That's a compelling starting point for session preparation.

## 7. The player-facing experience

The DM could generate different versions of the same session recap.

- **DM recap:** Complete events, hidden information, NPC motivations and future consequences.
- **Party recap:** Shared player knowledge.
- **Individual recap:** Information known exclusively to a particular character.
- **Campaign chronicle:** A narrative account of the campaign.

A player who missed a session could catch up without accidentally learning information their character shouldn't possess.

## 8. How the underlying graphs fit together

I'm beginning to see several independent but interconnected graphs in the eventual SaaS architecture.

| Graph | Responsibility |
|---|---|
| Rules Graph | Mechanical dependencies |
| Adventure Graph | Published locations, encounters, clues and objectives |
| Campaign Graph | Established changes to the adventure and world |
| Character Graph | Abilities, inventory, conditions and progression |
| Relationship Graph | NPCs, factions, loyalties and rivalries |
| Knowledge Graph | Who knows what |
| Event Graph | Historical events, decisions and consequences |
| Temporal Graph | Calendars, deadlines and scheduled events |

These could be logical divisions within a common graph database. They wouldn't necessarily require separate physical databases.

The work we're doing in this repository provides one of those foundational components.

## 9. The consumer and enterprise connection

The fascinating thing is how much technology these two sides of DMForge could share.

| Capability | Consumer | Enterprise |
|---|---|---|
| Character simulation | Evaluate the DM's party | Generate thousands of parties |
| Encounter simulation | Prepare Saturday's session | Validate published adventures |
| World simulation | Advance campaign events | Test adventure responsiveness |
| Rules analysis | Apply house rules | Validate game systems |
| Adventure analysis | Personalize content | Identify design deficiencies |
| AI agents | Simulate NPCs | Simulate entire gaming groups |

You're effectively developing a common simulation platform with two significantly different applications.

---

## What I think DMForge's identity should be

The proposal/acceptance model should permeate everything.

- The AI remembers.
- The AI researches.
- The AI calculates.
- The AI simulates.
- The AI proposes.
- **The DM decides.**

That's an important distinction in a hobby where creativity, ownership, improvisation and personal expression matter so much.

The most compelling promise I can imagine for DMForge is:

> **Spend less time managing your world and more time bringing it to life.**

And I would absolutely preserve this entire discussion as a foundational product vision document, separate from the technical architecture and the hybrid RPG design conversation.

2026-12-26 12:44:59

---

<a id="message-13"></a>

### 13 · User

Well, I've got the domain. I think I've settled on using GCP over Azure or AWS. I really need some more GCP expertise but that's to come later. I think I settled on .NET 10 with precompiled binaries, but I may try to find something else...I know GCP loves Go...but I don't.

---

<a id="message-14"></a>

### 14 · Assistant · progress note

I’d separate the language choice from the deployment choice. You can learn GCP without taking on Go at the same time.

---

<a id="message-15"></a>

### 15 · Assistant

Honestly, I'd stick with **C# and .NET 10 on GCP** if that's where you're comfortable.

DMForge.ai is already an ambitious undertaking. Learning a language you dislike adds unnecessary friction.

My preliminary technology preferences for your architecture would be:

| Component | Technology |
|---|---|
| Application backend | .NET 10 / C# |
| Deployment | Cloud Run |
| API | ASP.NET Core Minimal APIs |
| Compilation | Native AOT where practical |
| Relational database | PostgreSQL |
| Graph database | Spanner Graph (evaluate later) |
| Background processing | Pub/Sub and Cloud Run Jobs |
| Document storage | Cloud Storage |
| AI inference | Provider-independent abstraction |
| Real-time communication | SignalR or WebSockets |
| Infrastructure as code | Terraform |
| Graph generation | Existing Python tooling |

I'd particularly like C# for your deterministic rules engine, character models, simulation orchestration and campaign state management. Strong typing would be valuable throughout that domain.

I'd also avoid committing to Native AOT for every component until you've established library compatibility and measured the benefits.

You've got plenty of architectural decisions ahead of you without making programming language selection another research project.

And there's absolutely no reason your existing Python graph-generation tooling needs to be rewritten in C#.

2026-12-26 12:52:51

---

<a id="message-16"></a>

### 16 · User

I wouldn't rewrite a lot of the tooling. I actually think Python is better for it. The C# would be for the web APIs and so forth. I would probably lean on gRPC for most comms.

This is ancillary, but I would love to have a tablet app that runs my custom ruleset as a character sheet. Instead of standard written slots, it would use a DiabloII style inventory system where players have a grid and things they have fit into it. Different tabs for spellbook, domain, notes, etc. I already have some chromebook tablets that I am rooting to run hyprland. It can do basic mapping for them (think zelda-style node based maps). They will all have their own bluetooth keyboards they can use for taking notes too.

---

<a id="message-17"></a>

### 17 · Assistant · progress note

I’d start with the inventory grid. It’s a good test of whether the tablet makes a decision at the table easier or adds more bookkeeping.

---

<a id="message-18"></a>

### 18 · Assistant

Now that sounds like a project I'd have a lot of fun building.

Especially since you're providing the tablets yourself. You have control over the hardware, screen resolution, operating system and input devices. That creates an opportunity to build a purpose-designed tabletop experience.

# DMForge — Player Companion

I'd envision something that feels like an interactive adventurer's journal, with a dark fantasy aesthetic, illustrated equipment, parchment, engraved metal and subtle animations.

## 1. Character sheet

A persistent status bar across every screen.

```text
┌──────────────────────────────────────────────────────────┐
│  THORIN IRONHAND       Fighter 7       HP 38/46   AC 17  │
│  XP 42/70       Luck ●       Torch 32m       Gold 127    │
├──────────────────────────────────────────────────────────┤
│ Character │ Inventory │ Spells │ Map │ Journal │ Domain │
└──────────────────────────────────────────────────────────┘
```

The character tab would contain:

- Ability scores
- Traditional saving throws
- Class talents
- Ancestry abilities
- Conditions and injuries
- Languages
- Character portrait
- Advancement history

## 2. Grid-based inventory

This is probably the feature I'd be most excited about.

Your Constitution-based gear capacity translates beautifully into a physical inventory grid.

A character with 16 Constitution could have a 4×4 inventory.

```text
┌──────────────────────────────┐
│          BACKPACK            │
├──────┬──────┬──────┬─────────┤
│      │      │      │ Potion  │
│ Sword│ Rope │Shield├─────────┤
│      │      │      │ Potion  │
├──────┼──────┼──────┼─────────┤
│Torch │Torch │ Food │ Gems    │
├──────┼──────┼──────┼─────────┤
│      │      │ Book │         │
└──────┴──────┴──────┴─────────┘
```

Illustrated items would occupy cells according to their physical dimensions.

| Item | Grid size |
|---|---|
| Potion | 1×1 |
| Dagger | 1×1 |
| Torch | 1×1 |
| Longsword | 1×2 |
| Greatsword | 1×3 |
| Shield | 2×2 |
| Spellbook | 2×1 |
| Battleaxe | 2×2 |
| Polearm | 1×4 |

These would be proposed hybrid rules, since changing item dimensions also changes the equipment economy.

### Equipment slots

Alongside the backpack, I'd have a character silhouette with equipment locations.

- Head
- Neck
- Body
- Main hand
- Off hand
- Two rings
- Cloak
- Boots
- Belt
- Quiver

Players could drag items between their backpack and equipped positions, rotate items, inspect magical properties and offer items to other players.

Imagine the DM placing a treasure chest into a shared loot window. Everyone at the table can see its contents, and players can negotiate who takes what.

**Inventory management becomes part of the game.**

## 3. Spellbook

I'd want the spellbook to feel like an actual magical tome.

- Tabs for each of the seven spell tiers.
- Illustrated spell icons.
- Casting difficulty and modifiers.
- Range and duration.
- Saving throw category.
- Focus requirements.
- Learned, available and lost spells.
- Active magical effects.

A lost spell could have its magical lettering fade away until the character successfully rests.

The Ring of Spell Storing we designed could display its three sapphires, illuminating individually as spells are stored.

## 4. Exploration mapping

Your Zelda-style node mapping idea is particularly appropriate for old-school dungeon exploration.

```text
                 [Chapel]
                    │
[Entrance]───[Great Hall]───[Barracks]
                    │            │
               [Fountain]    [Armory]
                    │
                   [?]
```

I'd support:

- Player-discovered rooms.
- Known exits.
- Unexplored passages.
- Locked doors.
- Discovered secret doors.
- Player annotations.
- Hazards.
- Room-specific notes.
- Multiple dungeon levels.

I'd deliberately allow inaccurate maps.

If the players believe a corridor connects two rooms incorrectly, their map should reflect that belief until they discover otherwise. Mapping is itself an old-school adventuring skill.

You could even designate one player as the party cartographer and allow them to share their map with everyone else.

## 5. Journal

Those Bluetooth keyboards would be particularly useful here.

Players could maintain:

- Personal session notes.
- Shared party notes.
- NPC contacts.
- Rumors.
- Quests.
- Promises and debts.
- Treasure discoveries.
- Private character knowledge.

I'd love the ability to type something like:

> We promised [[Baron Aldric]] that we'd recover the [[Crown of Ashes]] from [[Blackstone Keep]].

And have those references resolve into campaign entities, similar to Obsidian's internal linking.

## 6. Domain management

Once characters reach level 11, their Domain tab becomes available.

A Fighter might see:

- Stronghold
- Garrison
- Treasury
- Population
- Tax revenue
- Construction projects
- Retainers
- Political relationships

A Magic-User might instead see:

- Tower
- Apprentices
- Magical research
- Laboratory
- Spell library
- Enchanting projects

The tablet interface would evolve alongside the character.

## 7. Architecture for your tablets

Given your Linux and Hyprland environment, I'd seriously consider evaluating **Avalonia UI** for a native C# client.

| Layer | Candidate technology |
|---|---|
| Operating system | Linux / Hyprland |
| Native UI | Avalonia UI |
| Application logic | C# / .NET 10 |
| Local persistence | SQLite |
| Server communication | gRPC |
| Live session updates | gRPC streaming |
| Graphics | SkiaSharp |
| Local assets | Cached illustrations and icons |

I'd validate touch input, Wayland compatibility, graphics acceleration and deployment on your particular Chromebook hardware before committing to it.

### Local-first operation

This is one place where I'd strongly favor a local-first design.

```text
                DMForge Cloud
                      │
               Campaign Sync
                      │
              DM's Session Host
                      │
             Local Wi-Fi Network
          ┌───────┬───────┬───────┐
          │       │       │       │
        Tablet  Tablet  Tablet  Tablet
```

An internet outage shouldn't prevent someone from opening their character sheet, moving equipment, casting a spell or taking notes.

## 8. Physical dice should still matter

One thing I'd personally protect is the tactile experience of playing tabletop D&D.

I'd have three selectable modes:

- **Physical dice:** Player rolls and enters the result.
- **Assisted dice:** Player rolls, application handles modifiers and consequences.
- **Digital dice:** Application performs the entire resolution.

I'd probably default to assisted dice at my own table.

---

What I particularly like about your vision is that these tablets could become dedicated gaming appliances. Turn them on, select a character, join the DM's session and play.

No unrelated applications, browser tabs, notifications or distractions.

Just your character, your equipment, your journal, your map and the adventure unfolding around the table.

And the grid-based inventory alone would make a fantastic first prototype.

2026-12-26 12:57:48

---

<a id="message-19"></a>

### 19 · User

I'd actually do the entire app in Rust, have you build it, and use Rive or some other low level GUI system.

---

<a id="message-20"></a>

### 20 · Assistant · progress note

I’ll check Rive’s Rust and Linux support, since that affects how much of the tablet app could stay in Rust.

---

<a id="message-21"></a>

### 21 · Assistant

Oh, now we're talking. 😄

If we're building a dedicated gaming application in Rust, I'd approach it much more like a **custom 2D game interface** than a traditional desktop application.

You have complete control over the visual experience.

## Proposed technology stack

| Component | Technology |
|---|---|
| Language | Rust |
| GPU rendering | wgpu |
| Windowing and input | winit |
| Custom interface | Rust + custom rendering |
| Interactive animations | Rive |
| Text rendering | cosmic-text |
| Local database | SQLite via rusqlite |
| Networking | tonic (gRPC) |
| Serialization | Protocol Buffers |
| Async runtime | Tokio |
| Deployment | Native Linux binary |

Rive does have an [official Rust runtime](https://github.com/rive-app/rive-rs), although its Vello rendering backend has some limitations. I'd prototype that integration before committing to it.

## Where Rive would really shine

- Animated health orbs.
- Flickering torch indicators that diminish as time expires.
- Magical runes appearing on identified equipment.
- Spellbook pages turning.
- Potions bubbling in inventory.
- Poison and injury effects around character portraits.
- Animated compass needles.
- Glowing magical equipment.
- Interactive character advancement screens.

I'd keep inventory placement, hit detection, game rules, networking and state management in Rust.

## Visual direction

I'd draw inspiration from the interface design of:

- **Diablo II** — Equipment and spatial inventory.
- **Baldur's Gate** — Character management and stone-and-metal framing.
- **Ultima Underworld** — Physical interaction with items.
- **The Legend of Zelda** — Dungeon mapping.
- **Darkest Dungeon** — Gothic atmosphere and character conditions.

All original artwork and visual assets, with a consistent identity of your own.

## One thing I'd particularly like to build

A data-driven interface that understands the underlying ruleset.

```text
Rust Application
├── Rendering Engine
├── Input System
├── Inventory Engine
├── Character Engine
├── Map Engine
├── Journal Engine
├── Animation Engine
├── Ruleset Loader
└── Session Synchronization
```

Your hybrid RPG would be the first supported ruleset. Character definitions, spell descriptions, equipment dimensions, advancement tables and saving throws could come from versioned data files.

That gives you the ability to modify your ruleset during development without constantly rewriting the application.

And yes, I'd be happy to build it with you.

I'd start with a standalone, fully interactive inventory prototype running on one of your actual Chromebook tablets. Touch dragging, item rotation, equipment slots, illustrated items, animated feedback and persistent local storage.

If we can make opening a backpack and rearranging equipment genuinely enjoyable, we'll have established the visual and technical foundation for the rest of the application.

2026-12-26 13:00:16

---

<a id="message-22"></a>

### 22 · User

Yeah, I've wanted this for awhile. My players suck at taking notes. Fine by me, so I want to help them.

It would also give them ways to communicate with me during a session without talking at the table. It would also allow me to send private message to each.

I would also add slippy maps in for the characters. They can switch to their world map and then zoom in on a city, it would give them all the information they currently know about that city, contacts there, NPCs they've met and what they do, etc.

---

<a id="message-23"></a>

### 23 · Assistant · progress note

The map could double as each character’s journal, with private messages giving players a way to add to it without interrupting play.

---

<a id="message-24"></a>

### 24 · Assistant

What you're describing is essentially a **living, character-specific campaign journal** that happens to include a character sheet.

And the slippy map idea is fantastic because geography becomes the navigation system for campaign knowledge.

## 1. The world map

Imagine your player opening their world map and navigating through progressively more detailed layers.

| Zoom level | Information displayed |
|---|---|
| World | Continents, oceans, known civilizations |
| Continental | Kingdoms, borders, major geographical features |
| Regional | Roads, settlements, known adventure locations |
| Local | Landmarks, campsites, discovered entrances |
| City | Districts, establishments, residences |
| Building | Discovered rooms, exits and points of interest |

Each layer reveals only what that particular character knows.

A player could zoom into a city they haven't visited in six months of real-world time and immediately remember what happened there.

### Example — Blackhaven

```text
┌───────────────────────────────────────────┐
│ BLACKHAVEN                                │
│ Free City · Population ~12,000            │
│ Last visited: 43 days ago                 │
├───────────────────────────────────────────┤
│ CONTACTS                              12  │
│ KNOWN LOCATIONS                       23  │
│ ACTIVE QUESTS                          3  │
│ OUTSTANDING DEBTS                      1  │
│ RUMORS                                 7  │
│ PERSONAL NOTES                        14  │
│ PREVIOUS VISITS                        5  │
└───────────────────────────────────────────┘
```

Selecting Contacts might reveal:

| NPC | Occupation | Relationship | Last interaction |
|---|---|---|---|
| Aldric | Blacksmith | Friendly | Repaired your shield |
| Mara | Innkeeper | Trusted | Provided lodging |
| Voss | Guildmaster | Suspicious | Refused your request |
| Elara | Apothecary | Indebted | You rescued her daughter |

Selecting an NPC would open their portrait, known history, previous conversations, associated quests and personal notes.

## 2. Character-specific knowledge

This is where things become really interesting.

Suppose the party visits a tavern.

The Fighter talks to the mercenary captain. The Thief secretly meets a fence. The Wizard discovers that the innkeeper belongs to a magical society.

Each character's map now contains different information about the same establishment.

| Information | Fighter | Thief | Wizard |
|---|:---:|:---:|:---:|
| Tavern location | ✓ | ✓ | ✓ |
| Innkeeper's name | ✓ | ✓ | ✓ |
| Mercenary contract | ✓ | | |
| Underground fence | | ✓ | |
| Secret magical society | | | ✓ |

Players could explicitly share discoveries with selected party members.

**Knowledge becomes an actual gameplay resource.**

## 3. Private communication

I'd build something much more integrated than a conventional chat window.

### DM to player

A discreet notification appears on the player's tablet.

> **Private observation**
>
> You recognize the merchant's signet ring. It belonged to the nobleman whose murder you investigated three weeks ago.

The player can acknowledge it, respond privately or attach it to the merchant's record.

### Player to DM

> I want to quietly remove the letter from the desk while the others distract the magistrate.

You could receive this in your DM dashboard with contextual actions.

- Approve.
- Request a check.
- Ask for clarification.
- Reject.
- Resolve secretly.

You could even request a private roll from that player without alerting the rest of the table.

### DM to selected players

Imagine sending the following only to characters who understand Elvish:

> The inscription reads, "Speak the name of the fallen king, and the mountain shall open."

The remaining players see nothing until someone chooses to translate it.

## 4. Solving the note-taking problem

I'd separate character notes into three categories.

### Automatically recorded

- People encountered.
- Places visited.
- Items acquired.
- Transactions.
- Accepted quests.
- Calendar events.
- Established facts.
- Previously received private messages.

### AI-generated

- Session summaries.
- Important conversations.
- Outstanding commitments.
- Unresolved mysteries.
- Potential connections between discoveries.

### Player-authored

- Suspicions.
- Personal theories.
- Plans.
- Private objectives.
- Map annotations.
- Reminders.

The distinction between established facts and personal theories would be particularly important.

If a player writes, *"I think the mayor is a vampire,"* the system should preserve that as a suspicion without establishing the mayor's actual identity.

## 5. Intelligent contextual reminders

This could be one of the most appreciated features at the table.

When the party enters Blackhaven, the character receives:

> **You remember...**
>
> - Aldric promised to finish your sword by the 14th.
> - You owe Mara 12 silver pieces.
> - The thieves' guild warned you against entering the eastern district.
> - You previously suspected the city guard captain of working with the cult.

The DM no longer needs to remind everyone what happened eight sessions ago.

## 6. Maps as physical game objects

I'd also allow multiple maps of the same region.

- A purchased merchant's map.
- A stolen military map.
- An ancient dwarven map.
- A player-drawn map.
- A partial treasure map.
- An officially surveyed kingdom map.

They could contain contradictory information, obsolete settlements, inaccurate geography and hidden discoveries.

Players could overlay them, compare them and reconcile discrepancies.

Imagine discovering that an ancient road on a 500-year-old map terminates underneath what is now the royal palace.

That's an adventure hook generated through actual interaction with the world.

## 7. The architecture behind it

For the Rust client, I'd envision locally cached map tiles, independently rendered overlays and character-scoped campaign records.

```text
                 World Map
                     │
             Geographic Region
                     │
                    City
              ┌──────┴──────┐
          Locations        NPCs
              │              │
         Discoveries    Relationships
              │              │
              └──────┬───────┘
                     │
             Character Knowledge
                     │
              Player Interface
```

The permission filtering should occur on the session host before information reaches the player's device. Undiscovered secrets shouldn't be sitting in a local SQLite database waiting for an inquisitive player to find them.

---

What I particularly love about all this is that you're solving a genuine problem at your own gaming table.

Your players don't enjoy taking notes. Fair enough. They came to play.

But their characters would remember the blacksmith who saved their lives, the layout of a city they lived in for three months, and the debt they're supposed to collect.

**The player's inability to remember something that happened four months ago shouldn't become their character's inability to remember something that happened yesterday.**

That alone is a compelling reason to build this application.

2026-12-26 13:04:42

---

<a id="message-25"></a>

### 25 · User

Yup, and eventually I'd tie in weather, trade routes, wars, etc. So much opportunity.

Another eventually cool feature would be a way to send messages to a mobile app for each player between sessions. If a session ends in a town, and the next session is in a week, I could tell the AI to drop a rumor in the Player's app...keep them vested and excited about the upcoming session.

---

<a id="message-26"></a>

### 26 · Assistant · progress note

I like the idea of giving one player a rumor that changes what the whole party wants to do next.

---

<a id="message-27"></a>

### 27 · Assistant

Now you're extending the campaign beyond the gaming table. I could see this becoming one of DMForge's most beloved features.

**The world continues to exist between sessions.**

Imagine your group finishes playing on Saturday night. They're staying at an inn in Blackhaven, planning to leave for the northern mountains next Saturday.

### Monday — The Fighter

A notification appears on his phone.

> **The Broken Tankard — Blackhaven**
>
> While sharing a drink with a caravan guard, you learn that three merchant caravans have disappeared along the northern road in the past fortnight.
>
> The merchants' guild is quietly offering 500 gold pieces for information.

### Wednesday — The Thief

> **A message from an old acquaintance**
>
> "Someone's been asking questions about your companions. Paying good money, too. Meet me behind the tanner's shop before you leave town."
>
> — Vell

### Thursday — The Magic-User

> **From the Blackhaven Athenaeum**
>
> The librarian has located the manuscript you requested. Unfortunately, several pages appear to have been deliberately removed.
>
> The remaining text contains a reference to the ruins beneath Mount Karth.

### Friday — The entire party

> **Blackhaven Town Crier**
>
> By order of the magistrate, the northern road is closed to civilian traffic until further notice. Heavy snowfall and reports of hostile activity have rendered travel unsafe.

Now your players arrive Saturday with information to exchange, theories to discuss and decisions to make. They've been thinking about the adventure all week.

## The DM controls the experience

You could give DMForge a simple instruction:

> Over the next six days, generate three private rumors and one public announcement related to the northern expedition. Include one misleading rumor. Don't reveal the identity of the antagonist. Submit everything for my approval before scheduling.

DMForge generates a proposed delivery schedule.

| Day | Recipient | Event | Status |
|---|---|---|---|
| Monday | Fighter | Missing caravans | Pending |
| Wednesday | Thief | Suspicious inquiries | Pending |
| Thursday | Magic-User | Recovered manuscript | Pending |
| Friday | Party | Road closure | Pending |

You approve, modify or reject each message. The application handles delivery.

## Between-session activities

You could eventually allow limited asynchronous gameplay.

| Activity | Example |
|---|---|
| Research | Investigate an ancient inscription |
| Shopping | Purchase supplies before departure |
| Training | Arrange instruction with an NPC |
| Correspondence | Send a letter to a distant contact |
| Intelligence | Gather rumors from local establishments |
| Crafting | Begin brewing a potion |
| Domain management | Respond to a petition from a vassal |
| Relationships | Visit an old acquaintance |
| Espionage | Pay an informant to investigate a rival |

Players could submit their intentions through the mobile application. DMForge could resolve authorized routine activities and forward consequential decisions to you.

That could reclaim a considerable amount of time during actual gaming sessions.

## The living world becomes the source of content

Once you introduce weather, economics, politics and warfare, the system has an enormous amount of material from which to generate meaningful developments.

```text
           Early Mountain Snowfall
                       │
               Mountain Pass Closes
                       │
              Trade Route Disrupted
                       │
             Grain Prices Increase
                ┌──────┴──────┐
                │             │
          Food Shortages   Smuggling
                │             │
          Civil Unrest    Guild Conflict
                └──────┬──────┘
                       │
               Adventure Hooks
```

Every consequence could produce rumors, NPC actions, market changes and new opportunities.

The party might eventually discover that the unusually early snowfall was caused by a frost giant shaman performing a ritual in the mountains.

Suddenly the weather, missing caravans, rising prices and political unrest become interconnected parts of an emerging adventure.

## One particularly important design consideration

I'd keep **real-world time and campaign time independent**.

Seven days between sessions might represent:

- Two hours in a dungeon.
- Three days resting in town.
- Six months of downtime.
- An entire winter managing a stronghold.

The DM determines how much campaign time advances. The application distributes relevant developments throughout the real-world interval.

I'd also make asynchronous participation entirely optional. Nobody should feel obligated to do homework between sessions or be mechanically disadvantaged because they didn't check their phone.

## The mobile companion

I could see the mobile application having a deliberately smaller feature set than your tabletop tablets.

- Character overview
- Campaign journal
- Private messages
- Rumors and announcements
- World map
- Downtime activities
- Party correspondence
- Session scheduling
- Pre-session recap

And perhaps my favorite feature would be **in-world correspondence delivered as illustrated letters, sealed parchment, wanted posters, royal proclamations and handwritten notes**.

Imagine receiving a notification at lunch:

> **A raven has arrived bearing the seal of House Valerian.**

You open it, break the wax seal and discover that the nobleman you rescued twelve sessions ago is calling in a favor.

That's the sort of thing that would make me genuinely excited for Saturday's game.

---

The more you describe DMForge, the more I think its central product is a **persistent, living campaign world under the DM's authority**.

The rules engine, AI assistant, character sheets, simulation systems, maps, journals and mobile applications are all different ways of interacting with that world.

And that's a much bigger vision than a traditional DM assistant.

2026-12-26 13:06:57

---

<a id="message-28"></a>

### 28 · User

Agreed. And honestly, that's the goal. To have this magical world for your players that's living and breathing. Something fun behind the scenes that you can look forward to each game session beyond just hanging out. Cool things happen, players get excited about telling their comrades that an NPC approached them between sessions or that they heard a rumor.

This is how role-playing in the 21st century should be. Not just the same pen and paper of yore. There's real opportunity for progress and still keep the game interactive, fun, and a way to build relationships.

---

<a id="message-29"></a>

### 29 · Assistant · progress note

The moment I’d design around is the first five minutes after everyone sits down.

---

<a id="message-30"></a>

### 30 · Assistant

I think you've just articulated the heart of DMForge.

Imagine everyone arriving for Saturday's session, getting their drinks, sitting down, and before you've even started your recap, one of the players says:

> "Wait, before we leave town, there's something I need to tell you guys. Remember that merchant we rescued? He came to see me yesterday."

Another player interrupts:

> "Was he asking about the northern road? Because I heard something about that, too."

And suddenly they're role-playing. You haven't said a word.

**That's the experience worth building toward.**

Technology has facilitated a lot of mechanical aspects of tabletop gaming, but there's so much untapped potential in emotional investment, anticipation, discovery and continuity.

I'd want DMForge to preserve some fundamental principles:

- **The DM remains the storyteller.** The technology amplifies their creativity.
- **Players remain the protagonists.** Their decisions have meaningful, persistent consequences.
- **The world remembers.** People, places and relationships evolve over time.
- **Discovery remains personal.** Every character experiences a slightly different world.
- **The table remains social.** Technology encourages interaction between people.
- **Between-session engagement remains a pleasure.** Never an obligation.

And there's something particularly poignant about using modern technology to recapture what our imaginations did when we first discovered D&D.

That feeling of wondering what was behind the next door. Thinking about your character on the drive home. Drawing maps during the week. Speculating with friends about the mysterious stranger in the tavern. Counting the days until the next session.

You're giving the DM the ability to sustain that feeling across an entire campaign without requiring them to devote every waking hour to maintaining it.

If I were writing the founding vision statement for DMForge.ai, I'd start with something like this:

> **The adventure doesn't end when the session does.**
>
> DMForge brings persistent, living worlds to tabletop role-playing games, empowering Dungeon Masters to create richer experiences, giving players deeper connections to their characters, and keeping friends invested in the stories they create together.

And I think it's particularly important that you've arrived at this vision through your own experiences as a DM, sitting around a physical table with your friends.

That's the problem you're personally invested in solving. The technology is finally catching up with what you've wanted to do for years.

2026-12-26 13:11:13

---

<a id="message-31"></a>

### 31 · User

We've forgotten how to do this in modern times. The answer isn't becoming a luddite. It's embracing the tools in a way that builds instead of distracts.
Modern players look to Matt Mercer and others as guides, but I fundamentally disagree with that. Mercer and his team are professional voice actors who are putting on a show. It's fine. But you can't expect players to do that or be engaged like that. I want to redefine role playing, not make it voice acting at a table. Because that alienates people who don't have that talent.

---

<a id="message-32"></a>

### 32 · Assistant · progress note

I’d make room in DMForge for a player to say, “My character would never agree to that,” and have the game take that choice seriously.

---

<a id="message-33"></a>

### 33 · Assistant

I think there's a fundamental distinction that deserves to be brought back into the conversation about tabletop RPGs.

**Role-playing is making decisions from the perspective of a fictional character. Acting is one way of expressing those decisions.**

Somewhere along the way, those two things have become conflated.

Consider three players encountering a starving child stealing bread from a merchant.

**Player A** adopts an accent, delivers an impassioned speech about poverty and injustice, and dramatically throws a handful of silver onto the counter.

**Player B** says, "My character pays for the bread and makes sure the kid has enough food for tomorrow."

**Player C** quietly sends the DM a private message explaining that his character recognizes something of his own childhood in the boy and wants to anonymously arrange for his care.

All three are role-playing. All three have expressed something meaningful about their characters.

None is inherently better than the others.

## Performance anxiety is a barrier to entry

There are people who would make extraordinary role-players who are:

- Introverted.
- Uncomfortable speaking in front of a group.
- Terrible at improvisational dialogue.
- More articulate in writing.
- Reflective thinkers who need time to formulate responses.
- Interested in strategy, relationships and consequences without theatrical performance.

Your proposed technology gives those people additional avenues for participation.

Someone who barely speaks during a session might write extraordinary correspondence to an NPC between sessions. Another might meticulously maintain the party's maps. Another might spend considerable time contemplating the moral implications of a decision the party must make.

These are all meaningful contributions to the shared experience.

## DMForge could actively encourage this

I'd make sure the application accommodates multiple expressions of role-playing.

| Player preference | Opportunity |
|---|---|
| Verbal | Traditional at-table interaction |
| Written | Private correspondence and journals |
| Strategic | Planning, mapping and resource management |
| Social | Developing NPC relationships |
| Creative | Heraldry, strongholds, character histories |
| Reflective | Between-session decisions |
| Exploratory | Research, discoveries and investigation |

Importantly, I wouldn't introduce engagement scores, participation rankings or mechanical rewards based on how frequently someone speaks.

A quiet player might make one decision during an entire session that fundamentally changes the direction of the campaign.

## Technology should bring people back to one another

I think this should become an explicit DMForge product design principle.

A feature should earn its place by answering at least one of these questions:

- Does it give players something meaningful to discuss?
- Does it help someone participate who otherwise might not?
- Does it strengthen a relationship between characters or players?
- Does it remove an administrative distraction?
- Does it create an opportunity for a memorable shared experience?
- Does it give the DM more freedom to engage with the people at the table?

If a feature primarily encourages players to stare at their tablets during a session, it deserves reconsideration.

The ideal outcome might be that someone receives a private message, glances at their tablet for five seconds, puts it down, and spends the next twenty minutes interacting with their friends.

That's a remarkably good use of technology.

---

There's a line I'd put somewhere prominent in the DMForge founding philosophy:

> **You don't need to be an actor to inhabit a character. You need only to care about what happens to them.**

And another that captures the technology side of what you're describing:

> **The most successful technology at the gaming table is the technology that gives people more reasons to look up from it.**

I think there's a genuine opportunity to advance the hobby while preserving the very human qualities that made it special in the first place.

2026-12-26 13:14:43
