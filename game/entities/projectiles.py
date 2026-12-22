"""Projectiles: bullets, beams, enemy orbs.

GAME_DESIGN.md §4 (weapon tables), §10.4 (collision). Movement is swept
(segment vs circle) so fast projectiles never tunnel.

Pierce semantics (synthesis interpretation, documented in weapons.py):
0 = dies on its first hit; k ≥ 1 = damages exactly k enemies and passes
through their bodies until wall or lifetime; -1 ('pierce:all') damages
every enemy in the line.

Ricochet semantics (§3.3 dash parry): a projectile flagged `ricochet`
(ranged enemies opt in per kind via Enemy.RICOCHET_PROJECTILES) is not
consumed when it hits a dodging player — it reflects back at the enemies
instead. See ricochet_direction / ricochet_projectile.
"""

from .. import config
from ..mathx import (Vec2, point_seg_dist, vadd, vlength, vsub, vscale,
                     vunit)
from ..systems import combat

# Night City tracers (constructor defaults): cyan-white player bolts,
# hot red-magenta enemy orbs. A parried orb flips to the player tracer.
PLAYER_TRACER = (140, 235, 255)
ENEMY_ORB = (255, 70, 90)


def parse_pierce(effect: str) -> int:
    """'pierce:1' → 1, 'pierce:all' → -1, absent → 0."""
    for tag in effect.split(";"):
        if tag.startswith("pierce:"):
            value = tag.split(":", 1)[1]
            return -1 if value == "all" else int(value)
    return 0


class Projectile:
    __slots__ = ("pos", "prev", "vel", "radius", "damage", "knockback", "owner",
                 "owner_ref", "lifetime", "age", "pierce", "hits_dealt",
                 "hit_ids", "effects", "hit_id", "weapon", "alive", "color",
                 "ricochet", "pull")

    def __init__(self, pos, vel, radius, damage, knockback, owner, lifetime,
                 pierce=0, effects=(), hit_id=-1, owner_ref=None, weapon=None,
                 color=None, ricochet=False, pull=False):
        self.pos = (float(pos[0]), float(pos[1]))
        self.prev = self.pos
        self.vel = (float(vel[0]), float(vel[1]))
        self.radius = radius
        self.damage = damage
        self.knockback = knockback
        self.owner = owner  # 'player' | 'enemy'
        self.owner_ref = owner_ref  # enemy reference for enemy projectiles
        self.lifetime = lifetime
        self.age = 0.0
        self.pierce = pierce
        self.hits_dealt = 0
        self.hit_ids = set()
        self.effects = effects
        self.hit_id = hit_id
        self.weapon = weapon
        self.alive = True
        if color is None:
            color = PLAYER_TRACER if owner == "player" else ENEMY_ORB
        self.color = color
        self.ricochet = bool(ricochet)  # parryable off a dodge (§3.3)
        # pull: a Hookline weight — on a landed hit the knockback points
        # at the owner instead of along the travel, reeling the player in.
        self.pull = bool(pull)


def ricochet_direction(vel: Vec2, dash_dir: Vec2) -> Vec2:
    """Return direction of a §3.3 dash parry.

    Reverse the projectile's travel, then blend in the dodge direction:
    a dash along the travel axis (head-on or chasing) returns the
    projectile a full 180°; a dash across its path tilts the return
    toward the dash direction by atan(RICOCHET_DASH_BLEND) off the
    reversal. Blend < 1 keeps the component along the reversal positive,
    so a parried projectile is never sent onward past the player.
    """
    back = vscale(vunit(vel), -1.0)
    out = vadd(back, vscale(vunit(dash_dir), config.RICOCHET_DASH_BLEND))
    n = vlength(out)
    if n < 1e-9:
        return back
    return (out[0] / n, out[1] / n)


def ricochet_projectile(game, pr) -> None:
    """Parry an enemy projectile (§3.3): flip it to the player side so the
    normal projectile pipeline flies it back at the enemies. Speed and
    damage are kept; pierce 0 ends it on the first enemy hit; the return
    trip gets a fresh lifetime. owner_ref stays as provenance."""
    speed = vlength(pr.vel)
    pr.vel = vscale(ricochet_direction(pr.vel, game.player.dodge_dir), speed)
    pr.owner = "player"
    pr.pierce = 0
    pr.hits_dealt = 0
    pr.hit_ids = set()
    pr.age = 0.0
    pr.color = PLAYER_TRACER
    game.stats["ricochets"] += 1
    game.fx.burst(pr.pos, config.DODGE_COLOR, 6, life=0.2)


def update_projectiles(game, dt) -> None:
    arena = game.arena
    pl, pt, pr_, pb = arena.play
    for pr in game.projectiles:
        if not pr.alive:
            continue
        pr.prev = pr.pos
        pr.pos = vadd(pr.pos, vscale(pr.vel, dt))
        pr.age += dt
        x, y = pr.pos
        if (x < pl or x > pr_ or y < pt or y > pb
                or arena.circle_blocked(pr.pos, pr.radius)):
            pr.alive = False
            game.fx.burst(pr.pos, (255, 200, 120), 4, life=0.15)
            continue
        if pr.age >= pr.lifetime:
            pr.alive = False
            continue
        if pr.owner == "player":
            for e in game.enemies:
                if not e.alive or e.eid in pr.hit_ids:
                    continue
                if point_seg_dist(e.pos, pr.prev, pr.pos) <= e.radius + pr.radius:
                    pr.hit_ids.add(e.eid)
                    if pr.pierce == -1 or pr.hits_dealt < max(1, pr.pierce):
                        combat.hit_enemy(game, e, pr.damage,
                                         vsub(e.pos, pr.prev), pr.knockback,
                                         pr.effects, weapon=pr.weapon)
                        pr.hits_dealt += 1
                    if pr.pierce == 0:
                        pr.alive = False
                        break
        else:
            p = game.player
            if (p.alive
                    and point_seg_dist(p.pos, pr.prev, pr.pos)
                    <= p.radius + pr.radius):
                kb_dir = pr.vel
                if pr.pull and pr.owner_ref is not None:
                    # The reel-in: the push points at the hook's owner.
                    toward = vunit(vsub(pr.owner_ref.pos, p.pos))
                    if vlength(toward) > 0.001:
                        kb_dir = toward
                if p.dodging and pr.ricochet:
                    # §3.3 dash parry: the orb reflects back at the enemies
                    # instead of being consumed; the perfect-dodge rewards
                    # in damage_player still fire.
                    ricochet_projectile(game, pr)
                else:
                    pr.alive = False
                combat.damage_player(game, pr.damage, kb_dir=kb_dir,
                                     owner=pr.owner_ref,
                                     knockback=pr.knockback)
    game.projectiles = [pr for pr in game.projectiles if pr.alive]