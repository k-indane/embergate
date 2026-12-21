# Arena synthesis note — Embergate design

Date: 2026-12-21. Artifact: docs/GAME_DESIGN.md (the build contract).

## Outcome

Base: candidate-1. Parent scores and the judge agree on the base.
Judge totals: candidate-1 29/30, candidate-3 27/30, candidate-2 25/30.
The cross-vendor judge check was skipped. pstack-models routes every role to
inherit-parent, so the judge ran on the local model. Raw candidates are kept
in docs/arena/candidate-1.md through candidate-3.md.

## Why candidate-1 is the base

Every mechanic is pinned to a number and a test, so a maintainer makes the
fewest decisions. The boundaries are the cleanest of the three: entities,
systems, and tools are split around a combat funnel, a wave director, and one
HitDef dataclass as the extension point. Its invariants are exactly the ones
the test plan locks down: dodge cancel window, committed windups, per-hit IDs,
hold-fire. Candidate-2 has the smaller API but leaves phase timing unwritten
and carries numeric contradictions. Candidate-3 has three written ambiguities
and extra machinery (spatial hash, 120 Hz logic) for at most 12 entities.

## Grafts folded into the base

1. Attack-token duel rule (candidate-2, section 4.2) became a shared FSM rule
   in section 6.1 and rule 7 in section 6.5. At most 2 enemies in WINDUP at
   once. Stacked waves stay readable as duels.
2. Enemy reactive-dodge rate limit (candidate-2, section 4.1) became a shared
   FSM rule in section 6.1. Each enemy dodges at most twice per 4 s.
3. Universal whiff-punish (candidate-3, section 3.3) replaced the Stalker-only
   +0.20 rule. Any enemy damage event dodged through extends its owner's
   recovery by 0.25 s. Projectile owners past recovery get +0.25 on the next
   cooldown instead. See sections 3.3, 6.4, 6.5.
4. Sunder status (candidate-3, sections 4.1 and 4.4) was added to the Repeater
   heavy and the section 5 status table. Piercing Round applies +25 % damage
   taken for 3 s. Comet then cashes it in. This is the ranged-to-mage
   interlock.

## Base gaps fixed (judge gap list, candidate-1)

| Gap | Fix |
|---|---|
| "Riposte +30 % is the only modifier" contradicted Rune of Edge | Section 4 now defines the damage pipeline: base × rune_mult × riposte_mult × sunder_mult. Section 7.3 clarifies the rune stage. |
| Section 3.1 friction pseudocode garbled | Rewritten as linear decay at 2000 px/s², about 0.17 s to a stop. |
| Dodge cancel cooldown timing unspecified | Section 3.2: the 0.55 cooldown starts at the cancel tick; duration is spent, not refunded. |
| Perfect-dodge scope for projectiles ambiguous | Section 3.3: a damage event is a melee hitbox or an enemy projectile. Projectiles are consumed on i-frame overlap; the owner is credited. |
| Wave-3 tranche banner behavior unspecified | Section 7.2: "FINAL TRANCHE" sub-banner, wave counter stays 3. Added a soft cap of 6 alive enemies. |

## Considered and not adopted

- Candidate-2 Warden frontal brace. Needs a new elite variant beyond the
  base's three-enemy roster. The token rule already covers readability.
  Revisit if the demo plays too easy.
- Candidate-3 120 Hz logic step. 60 Hz fixed step is enough at this scale and
  halves the tick budget every test pays.
- Candidate-3 spatial hash. Pairwise checks are fine at 12 or fewer entities;
  section 10.4 already says so.
- Candidate-3 predictive lead shots on the ranged enemy. The base orb already
  tracks to 70 % of windup and then angle-locks. Adding lead on top makes it
  unfair.
- Candidate-2 "perfect dodge is a reward signal only". The base riposte
  conversion into damage is strictly more interesting.

## Convergence

All three candidates independently chose a dodge-centric design with cooldowns
instead of mana, a single-screen arena, committed telegraphed windups,
reactive enemy dodges, a three-weapon kit with disjoint roles, and a
coins-plus-hearts loot drop feeding a door and a graded end screen. Strong
agreement. The consensus shape shipped. No candidate dropped out.

## Verification

- Requirements mapping: docs/GAME_DESIGN.md section 13 maps hard requirements
  1 through 9 and process requirements 10 through 12 to sections. The grafts
  add no new requirements.
- The section 11 test plan gained 5 rows covering the grafts and the gap
  fixes: attack tokens, dodge rate limit, universal whiff-punish, damage
  pipeline, dodge cancel cooldown.
- Coherence greps: no "only modifier" text remains. Whiff-punish is uniform
  at +0.25. Sunder appears in the weapon table, the status table, and the
  tests.
- Build verification happens per unit: pytest headless per mechanic, a
  scripted bot full run, and a visual pass on captured frames.