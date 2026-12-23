"""Damage funnel, statuses, zones, feedback hooks.

GAME_DESIGN.md §4 (global combat rules), §5 (statuses), §8 (feel hooks).

Target protocol (duck-typed; tests/helpers.DummyTarget and the enemies
unit's Enemy base both satisfy it):
    pos: Vec2, radius: float, hp: float, alive: bool, eid: int,
    kb: Vec2 (impulse residual, decayed by the owner's update),
    statuses: dict, stagger_t: float.

Damage pipeline (§4, synthesized): final = base × rune_mult × riposte_mult
× sunder_mult. Burn and zone ticks apply sunder but never riposte.
"""

from .. import audio, config
from ..mathx import (circles_overlap, vadd, vdot, vlength, vsub, vscale,
                     vunit)
from .events import HIT_LANDED, PERFECT_DODGE


def _player_damage_mult(game) -> float:
    """Settings weapon-damage multiplier × run-long shop bonuses
    (FORGE WHETSTONE); 1.0 when no snapshot is attached."""
    bonus = float(getattr(game, "bonus_dmg_mult", 1.0) or 1.0)
    s = getattr(game, "settings", None)
    if s is None:
        return bonus
    return float(getattr(s, "weapon_dmg_mult", 1.0)) * bonus


def _enemy_damage_mult(game) -> float:
    """Settings enemy-damage multiplier; 1.0 when no snapshot is attached."""
    s = getattr(game, "settings", None)
    if s is None:
        return 1.0
    return float(getattr(s, "enemy_dmg_mult", 1.0))


def apply_effects(target, effects) -> None:
    for tag in effects:
        if tag == "burn":
            target.statuses["burn"] = {
                "time": config.BURN_DURATION,
                "next": config.BURN_TICK,
            }
        elif tag == "sunder":
            target.statuses["sunder"] = config.SUNDER_DURATION
        elif tag.startswith("stagger:"):
            target.stagger_t = max(target.stagger_t, float(tag.split(":", 1)[1]))


def hit_enemy(game, target, damage, kb_dir, knockback=0.0, effects=(),
              heavy=False, weapon=None) -> float:
    """Apply one player damage event through the §4 pipeline."""
    if not target.alive:
        return 0.0
    p = game.player
    mult = 1.0
    riposted = False
    if p.riposte_t > 0.0:
        mult *= config.RIPOSTE_BONUS
        p.riposte_t = 0.0
        riposted = True
    if target.statuses.get("sunder", 0.0) > 0.0:
        mult *= config.SUNDER_MULT
    # Edge rune stacks (plan §1): each level adds its share of the bonus.
    edge_lvl = min(config.RUNE_STACK_CAP,
                   int(game.runes.get("edge", 0) or 0))
    if edge_lvl > 0:
        mult *= 1.0 + (config.RUNE_EDGE_MULT - 1.0) * edge_lvl
    dmg = damage * mult * _player_damage_mult(game)
    # Directional shield (Bulwark): hits arriving from the side the plate
    # faces are blunted while it holds. kb_dir points from the attacker
    # toward the target, shield_dir points from the target toward the
    # player, so a frontal hit lands at dot <= BULWARK_SHIELD_FRONT_DOT.
    red = getattr(target, "shield_reduction", 0.0)
    if red > 0.0 and getattr(target, "shielded", False):
        sd = getattr(target, "shield_dir", None)
        if (sd is not None and vlength(kb_dir) > 0.0
                and vlength(sd) > 0.0
                and vdot(vunit(kb_dir), vunit(sd))
                <= config.BULWARK_SHIELD_FRONT_DOT):
            dmg *= 1.0 - red
    target.hp -= dmg
    if knockback > 0.0 and vlength(kb_dir) > 0.0:
        target.kb = vadd(target.kb, vscale(vunit(kb_dir), knockback))
    apply_effects(target, effects)
    game.fx.float_text(
        target.pos, str(int(round(dmg))),
        config.NUM_GOLD if riposted else config.NUM_WHITE,
    )
    game.fx.burst(target.pos, (255, 233, 176), 8, life=0.25)
    game.add_hitstop(config.HITSTOP_HEAVY if heavy else config.HITSTOP_LIGHT)
    if heavy:
        game.add_shake(5.0, 0.14)
    else:
        game.add_shake(2.5, 0.08)
    audio.play("heavy_land" if heavy else "hit")
    killed = False
    if target.hp <= 0.0:
        target.hp = 0.0
        target.alive = False
        killed = True
        game.add_hitstop(config.HITSTOP_KILL)
        game.stats["kills"] += 1
        if weapon is not None:
            game.stats["kills_by_weapon"][weapon] = \
                game.stats["kills_by_weapon"].get(weapon, 0) + 1
        game.on_enemy_killed(target)
    # The seam fires once per landed direct hit (tick_damage/DoT ticks
    # deliberately do NOT fire it — crafted flames subscribe here, and
    # burning re-triggering their own burn would be a feedback loop).
    game.events.fire(HIT_LANDED, target=target, damage=dmg, heavy=heavy,
                     weapon=weapon, killed=killed)
    return dmg


def tick_damage(game, target, amount) -> float:
    """Damage-over-time tick (burn, zone): sunder applies, riposte does not."""
    if not target.alive:
        return 0.0
    mult = config.SUNDER_MULT if target.statuses.get("sunder", 0.0) > 0.0 else 1.0
    dmg = amount * mult * _player_damage_mult(game)
    target.hp -= dmg
    game.fx.float_text(target.pos, str(int(round(dmg))), config.NUM_ORANGE)
    if target.hp <= 0.0:
        target.hp = 0.0
        target.alive = False
        game.stats["kills"] += 1
        game.on_enemy_killed(target)
    return dmg


def circle_damage(game, center, radius, damage, knockback=0.0, effects=(),
                  heavy=False) -> int:
    """Damage every alive enemy overlapping a circle. Returns hit count."""
    hits = 0
    for e in list(game.enemies):
        if not e.alive:
            continue
        if circles_overlap(center, radius, e.pos, e.radius):
            hit_enemy(game, e, damage, vsub(e.pos, center), knockback, effects,
                      heavy=heavy)
            hits += 1
    return hits


def damage_player(game, amount, kb_dir=None, owner=None, knockback=None) -> float:
    """Enemy damage event against the player (§3.1 mercy, §3.3 perfect dodge).

    Returns damage dealt. When dodge i-frames eat the event, the perfect
    dodge rewards fire: slow-mo, cooldown refund, riposte buff, counter,
    and whiff-punish on the event owner. The owner's `dmg_mult` (elite /
    Warden scaling, plan §3) applies here — the single enemy-damage
    funnel alongside the settings multiplier.
    """
    p = game.player
    dealt = p.hurt(amount * _enemy_damage_mult(game)
                   * getattr(owner, "dmg_mult", 1.0), kb_dir,
                   kb_impulse=knockback)
    if dealt > 0.0:
        game.stats["hits_taken"] += 1
        game.add_hitstop(config.HITSTOP_PLAYER_HURT)
        game.add_shake(8.0, 0.25)
        game.fx.float_text(p.pos, str(int(round(dealt))), config.NUM_RED)
        audio.play("hurt")
        return dealt
    if p.dodging and owner is not None:
        game.start_slowmo()
        p.dodge_cd = max(0.0, p.dodge_cd - config.RIPOSTE_CD_REFUND)
        p.riposte_t = config.RIPOSTE_DURATION
        game.stats["perfect_dodges"] += 1
        game.fx.float_text(p.pos, "MISS", config.NUM_GOLD)
        game.fx.burst(p.pos, config.DODGE_COLOR, 8, life=0.25)
        audio.play("perfect_dodge")
        extend = getattr(owner, "extend_recovery", None)
        if callable(extend):
            extend(config.WHIFF_PUNISH_RECOVER)
        # The seam fires after the existing rewards (crafted flames
        # like clockwork heart extend the riposte window they see).
        game.events.fire(PERFECT_DODGE, player=p, owner=owner)
    return 0.0


def update_status_timers(game, target, dt) -> None:
    """Burn ticks plus sunder and stagger decay, once per enemy per tick."""
    st = target.statuses
    if st.get("sunder", 0.0) > 0.0:
        st["sunder"] = max(0.0, st["sunder"] - dt)
    if target.stagger_t > 0.0:
        target.stagger_t = max(0.0, target.stagger_t - dt)
    burn = st.get("burn")
    if burn is not None:
        burn["next"] -= dt
        if burn["next"] <= 0.0 and burn["time"] > 0.0:
            tick_damage(game, target, config.BURN_TICK_DAMAGE)
            audio.play("burn_tick")
            burn["next"] += config.BURN_TICK
        burn["time"] -= dt
        if burn["time"] <= 0.0:
            del st["burn"]


def update_zones(game, dt) -> None:
    """Flame-burst telegraphs, the Emberwright's meteor impacts,
    lingering comet zones, and scorch pools (Cinder, temper trail,
    meteor aftermath)."""
    for z in list(game.zones):
        if z["kind"] == "flame":
            z["delay"] -= dt
            if z["delay"] <= 0.0:
                circle_damage(game, z["pos"], z["radius"], z["damage"],
                              z["knockback"], z["effects"])
                game.fx.burst(z["pos"], (255, 122, 42), 14, life=0.4)
                game.zones.remove(z)
        elif z["kind"] == "meteor":
            # The Emberwright's Meteor Forge: a telegraphed impact —
            # one burst at the runner through the full damage funnel
            # (dodge i-frames eat it; a perfect dodge earns the
            # whiff-punish), then an ember pool is left behind.
            z["delay"] -= dt
            if z["delay"] <= 0.0:
                p = game.player
                if p.alive and circles_overlap(z["pos"], z["radius"],
                                               p.pos, p.radius):
                    away = vsub(p.pos, z["pos"])
                    if vlength(away) < 0.001:
                        away = (1.0, 0.0)
                    damage_player(game, z["damage"], kb_dir=away,
                                  owner=z.get("owner"),
                                  knockback=z["knockback"])
                game.fx.burst(z["pos"], (255, 150, 60), 12, life=0.35)
                game.fx.ring(z["pos"], z["radius"],
                             config.EMBERWRIGHT_COLOR, life=0.25)
                game.add_shake(4.0, 0.15)
                audio.play("comet_impact")
                game.zones.append({
                    "kind": "scorch",
                    "pos": z["pos"],
                    "radius": config.EMBERWRIGHT_METEOR_SCORCH_RADIUS,
                    "life": config.EMBERWRIGHT_METEOR_SCORCH_LIFE,
                    "total_life": config.EMBERWRIGHT_METEOR_SCORCH_LIFE,
                    "tick_every": config.EMBERWRIGHT_METEOR_SCORCH_TICK,
                    "tick_dmg": config.EMBERWRIGHT_METEOR_SCORCH_DAMAGE,
                    "next": config.EMBERWRIGHT_METEOR_SCORCH_TICK,
                    "owner": z.get("owner"),
                })
                game.zones.remove(z)
        elif z["kind"] == "zone":
            z["life"] -= dt
            z["next"] -= dt
            expired = z["life"] <= 0.0
            if not expired and z["next"] <= 0.0:
                for e in game.enemies:
                    if e.alive and circles_overlap(z["pos"], z["radius"],
                                                   e.pos, e.radius):
                        tick_damage(game, e, z["tick_dmg"])
                z["next"] += z["tick_every"]
            if expired:
                game.zones.remove(z)
        elif z["kind"] == "scorch":
            # Cinder's aftermath: quiet ember ticks, DoT-style like
            # tick_damage — no hitstop/shake per tick, and standing
            # in fire does not stack hits_taken (grading fairness).
            z["life"] -= dt
            z["next"] -= dt
            expired = z["life"] <= 0.0
            if not expired and z["next"] <= 0.0:
                p = game.player
                if p.alive and circles_overlap(z["pos"], z["radius"],
                                               p.pos, p.radius):
                    owner = z.get("owner")
                    dealt = p.hurt(z["tick_dmg"]
                                   * _enemy_damage_mult(game)
                                   * getattr(owner, "dmg_mult", 1.0))
                    if dealt > 0.0:
                        game.fx.float_text(
                            p.pos, str(int(round(dealt))), config.NUM_RED)
                z["next"] += z["tick_every"]
            if expired:
                game.zones.remove(z)