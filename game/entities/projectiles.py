"""Projectiles: bullets, beams, enemy orbs.

GAME_DESIGN.md §4 (weapon tables), §10.4 (collision). Movement is swept
(segment vs circle) so fast projectiles never tunnel.

Pierce semantics (synthesis interpretation, documented in weapons.py):
0 = dies on its first hit; k ≥ 1 = damages exactly k enemies and passes
through their bodies until wall or lifetime; -1 ('pierce:all') damages
every enemy in the line.
"""

from .. import config
from ..mathx import point_seg_dist, vadd, vsub, vscale
from ..systems import combat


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
                 "hit_ids", "effects", "hit_id", "weapon", "alive", "color")

    def __init__(self, pos, vel, radius, damage, knockback, owner, lifetime,
                 pierce=0, effects=(), hit_id=-1, owner_ref=None, weapon=None,
                 color=None):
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
            # Night City tracers: cyan-white player bolts, hot red-magenta
            # enemy orbs (collision radius and behavior unchanged)
            color = (140, 235, 255) if owner == "player" else (255, 70, 90)
        self.color = color


def update_projectiles(game, dt) -> None:
    arena = game.arena
    for pr in game.projectiles:
        if not pr.alive:
            continue
        pr.prev = pr.pos
        pr.pos = vadd(pr.pos, vscale(pr.vel, dt))
        pr.age += dt
        x, y = pr.pos
        if (x < config.PLAY_LEFT or x > config.PLAY_RIGHT
                or y < config.PLAY_TOP or y > config.PLAY_BOTTOM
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
                pr.alive = False
                combat.damage_player(game, pr.damage, kb_dir=pr.vel,
                                     owner=pr.owner_ref,
                                     knockback=pr.knockback)
    game.projectiles = [pr for pr in game.projectiles if pr.alive]