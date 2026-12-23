"""Crafted flame abilities (Embergate "Ember & Flame" addendum).

One catalog table entry per flame: id, rune key, display name,
description, the event(s) it listens to, and the small handler
function the table references. Behavior is data plus handlers —
never an if-chain repeated across modules. The shop (systems/shop.py)
derives its FLAMES offers from this catalog plus the run's owned set
plus the post's private RNG; crafting consumes ALL 3 stacks of the
matching rune (decision D1) and subscribes the handlers through the
Game event bus (systems/events.py).

Every flame hooks an existing system (the dodge pipeline, the combat
damage funnel, zones, fx, enemy iteration) and is observable: fx +
audio cue + a numeric effect. FLEETFOOT is the operator's mobility
example — it grants the extra dash charge reflected on the bottom-left
dodge orb.
"""

from dataclasses import dataclass

from .. import audio, config, theme
from . import combat
from .events import (DASH_START, DODGE_END, FLAME_CRAFTED, HIT_LANDED,
                     PERFECT_DODGE, ROOM_START)

RUNE_KEYS = ("edge", "haste", "timing")


@dataclass(frozen=True)
class FlameDef:
    """One registry entry. `listens` names the seam events the flame
    subscribes to; `handler(game, **payload)` is the small function the
    table references (None for pure passives). `charge_bonus` is a
    passive stat read straight off the owned set — no event needed."""
    id: str
    rune_key: str
    name: str
    desc: str
    listens: tuple = ()
    handler: object = None
    charge_bonus: int = 0


# --- handlers (small, one per flame; subscribed only while owned) ---------

def _on_hit_ember_brand(game, target, damage, heavy, killed, **_):
    """EMBER BRAND (edge): landed hits set the target alight — the
    combat pipeline's existing burn status does the ticking."""
    if target.alive:
        combat.apply_effects(target, ("burn",))
        game.fx.burst(target.pos, (255, 140, 50), 6, life=0.3)
        audio.play("flame_proc")


def _on_hit_sunder_forge(game, target, damage, heavy, killed, **_):
    """SUNDER FORGE (edge): heavy hits crack plating — the pipeline's
    existing sunder status (+25% damage taken) does the work."""
    if heavy and target.alive:
        combat.apply_effects(target, ("sunder",))
        game.fx.ring(target.pos, 26.0, theme.VIOLET, life=0.25)
        audio.play("flame_proc")


def _on_hit_pyre_reaper(game, target, damage, heavy, killed, **_):
    """PYRE REAPER (edge): a killing blow detonates a lingering ember
    pool — the zone system's existing tick_damage loop."""
    if killed:
        game.zones.append({
            "kind": "zone",
            "pos": target.pos,
            "radius": config.FLAME_REAPER_RADIUS,
            "life": config.FLAME_REAPER_LIFE,
            "total_life": config.FLAME_REAPER_LIFE,
            "tick_every": config.FLAME_REAPER_TICK,
            "tick_dmg": config.FLAME_REAPER_DAMAGE,
            "next": config.FLAME_REAPER_TICK,
        })
        game.fx.burst(target.pos, (255, 122, 42), 10, life=0.4)
        audio.play("flame_boom")


def _on_dodge_end_slipstream(game, player, **_):
    """SLIPSTREAM (haste): ending a dodge kicks a short move-speed
    burst — the player's timed speed buff."""
    player.apply_move_buff(config.FLAME_SLIPSTREAM_MULT,
                           config.FLAME_SLIPSTREAM_DUR)
    game.fx.ring(player.pos, 24.0, theme.CYAN_ORB, life=0.25)
    audio.play("flame_proc")


def _on_room_start_head_start(game, index, kind, **_):
    """HEAD START (haste): the forge warms your legs on every room
    entry — run start and boss room included."""
    game.player.apply_move_buff(config.FLAME_HEAD_START_MULT,
                                config.FLAME_HEAD_START_DUR)
    audio.play("flame_proc")


def _on_dash_start_velocity(game, player, **_):
    """VELOCITY (haste): a dash starts hot — +30% dodge speed for the
    dash itself. The dodge cue already plays at this exact moment."""
    player.dodge_boost_t = config.DODGE_DURATION
    player.dodge_boost_mult = config.FLAME_VELOCITY_MULT
    game.fx.ring(player.pos, 20.0, theme.CYAN_ORB, life=0.2)


def _on_perfect_clockwork(game, player, owner, **_):
    """CLOCKWORK HEART (timing): a perfect dodge stretches the riposte
    window — the pipeline's existing riposte buff, longer."""
    player.riposte_t += config.FLAME_CLOCKWORK_RIPOSTE
    game.fx.ring(player.pos, 22.0, theme.GOLD_BRIGHT, life=0.3)


def _on_dodge_end_feather(game, player, **_):
    """FEATHER STEP (timing): the dodge cooldown starts 25% shorter."""
    player.dodge_cd *= config.FLAME_FEATHER_STEP_MULT
    audio.play("flame_proc")


def _on_hit_gear_grind(game, target, damage, heavy, killed, **_):
    """GEAR GRIND (timing): landed hits shave 0.08 s off the dodge
    cooldown (offense feeding defense)."""
    player = game.player
    if player.dodge_cd > 0.0:
        player.dodge_cd = max(0.0, player.dodge_cd
                               - config.FLAME_GEAR_GRIND_CD)
        game.fx.ring(player.pos, 14.0, theme.dim(theme.CYAN_ORB, 0.5),
                     life=0.15)
        audio.play("flame_proc")


def _on_crafted_fleetfoot(game, flame_id, rune_key, **_):
    """FLEETFOOT (haste, passive): the extra dash charge lands the
    moment the flame is forged (the subscription IS the ownership
    check — no if-chain needed)."""
    player = game.player
    player.dodge_charges = player.max_dodge_charges
    game.fx.ring(player.pos, 28.0, config.DODGE_COLOR, life=0.3)


# --- the registry: one table entry per flame ------------------------------

FLAMES = (
    FlameDef("ember_brand", "edge", "EMBER BRAND",
             "Landed hits set the target alight: burn 3/s for 3 s.",
             (HIT_LANDED,), _on_hit_ember_brand),
    FlameDef("sunder_forge", "edge", "SUNDER FORGE",
             "Heavy hits crack plating: +25% damage taken for 3 s.",
             (HIT_LANDED,), _on_hit_sunder_forge),
    FlameDef("pyre_reaper", "edge", "PYRE REAPER",
             "Kills detonate a lingering ember pool.",
             (HIT_LANDED,), _on_hit_pyre_reaper),
    FlameDef("fleetfoot", "haste", "FLEETFOOT",
             "One extra dash charge — dash twice. Tracked on the orb.",
             (FLAME_CRAFTED,), _on_crafted_fleetfoot,
             charge_bonus=config.FLAME_FLEETFOOT_CHARGES),
    FlameDef("slipstream", "haste", "SLIPSTREAM",
             "Dodge end: +25% move speed for 1.2 s.",
             (DODGE_END,), _on_dodge_end_slipstream),
    FlameDef("head_start", "haste", "HEAD START",
             "Room entry: +20% move speed for 3 s.",
             (ROOM_START,), _on_room_start_head_start),
    FlameDef("velocity", "haste", "VELOCITY",
             "Dash start: +30% dodge speed for that dash.",
             (DASH_START,), _on_dash_start_velocity),
    FlameDef("clockwork_heart", "timing", "CLOCKWORK HEART",
             "Perfect dodge: riposte window +0.6 s.",
             (PERFECT_DODGE,), _on_perfect_clockwork),
    FlameDef("feather_step", "timing", "FEATHER STEP",
             "Dodge end: cooldown 25% shorter.",
             (DODGE_END,), _on_dodge_end_feather),
    FlameDef("gear_grind", "timing", "GEAR GRIND",
             "Landed hits shave 0.08 s off dodge cooldown.",
             (HIT_LANDED,), _on_hit_gear_grind),
)

_FLAME_BY_ID = {f.id: f for f in FLAMES}


def flame_by_id(flame_id):
    return _FLAME_BY_ID.get(flame_id)


def owns(game, flame_id) -> bool:
    """True when the run's owned-flame set carries `flame_id`."""
    return flame_id in getattr(game, "flames_owned", frozenset())


def dodge_charge_bonus(game) -> int:
    """Extra dash charges from owned passive flames (fleetfoot)."""
    if game is None:
        return 0
    owned = getattr(game, "flames_owned", frozenset())
    return sum(f.charge_bonus for f in FLAMES if f.id in owned)


def attach(game, flame):
    """Subscribe one flame's handlers on the game's event bus."""
    if flame.handler is None:
        return
    for ev in flame.listens:
        game.events.subscribe(ev, flame.id, _bind(game, flame.handler))


def _bind(game, handler):
    """Subscribe adapter: the handler always receives game first; the
    payload carries the event-specific kwargs only (fire() deliberately
    does NOT repeat game in the payload)."""
    return lambda **payload: handler(game, **payload)


def reset(game):
    """Drop every flame subscription and clear the owned set. Called
    from start_run: the owned set is run state (decision D2)."""
    for f in FLAMES:
        game.events.unsubscribe_owner(f.id)
    game.flames_owned = set()


def craft(game, flame_id) -> str:
    """Forge one flame (decision D1): consume ALL 3 stacks of the
    matching rune, own it, subscribe its handlers, fire flame_crafted.

    Returns 'crafted' | 'no_runes' | 'already' | 'bad_id'. Runes only —
    flames cost no coins."""
    flame = flame_by_id(flame_id)
    if flame is None:
        return "bad_id"
    if owns(game, flame_id):
        return "already"
    level = int(game.runes.get(flame.rune_key, 0) or 0)
    if level < config.RUNE_STACK_CAP:
        return "no_runes"
    game.runes[flame.rune_key] = 0  # D1: all three stacks burn
    game.flames_owned.add(flame_id)
    attach(game, flame)
    game.events.fire(FLAME_CRAFTED, flame_id=flame_id,
                     rune_key=flame.rune_key)
    return "crafted"