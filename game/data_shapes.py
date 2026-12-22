"""Shared data shapes for weapon definitions.

GAME_DESIGN.md §10.5. config.py builds the actual tables from these;
entity code reads them and never hardcodes numbers.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class HitDef:
    """One attack hit: phase timing, damage, hit shape, effect tags.

    shape: 'projectile', 'beam', 'sector', 'rect', 'chain', 'ground',
    'spin', 'dash', 'comet', 'blink'.

    effect tags, ';'-separated: 'pierce:1', 'pierce:all', 'stagger:X',
    'burn', 'sunder', 'recoil:N'.

    Field meanings vary by shape; the meanings used by each weapon are
    documented in game/entities/weapons.py and docs/arena/SYNTHESIS.md.
    """

    windup: float
    active: float
    recover: float
    damage: float
    knockback: float
    shape: str
    radius: float = 0.0
    arc_deg: float = 0.0
    inner: float = 0.0
    length: float = 0.0
    half_width: float = 0.0
    lunge: float = 0.0
    effect: str = ""
    speed: float = 0.0
    lifetime: float = 0.0
    delay: float = 0.0
    spread_deg: float = 0.0
    count: int = 1
    clamp_range: float = 0.0
    zone_radius: float = 0.0
    zone_life: float = 0.0
    zone_tick: float = 0.0
    zone_tick_every: float = 0.0


@dataclass(frozen=True)
class WeaponDef:
    name: str
    hits: tuple  # exactly 3 HitDefs
    heavy: HitDef
    heavy_cooldown: float
    ability: HitDef
    ability_cooldown: float
    light_move_mult: float = 1.0  # mage moves x0.85 while casting (§4.3)
    heavy_windup_move_mult: float = 1.0


@dataclass(frozen=True)
class SpawnOrder:
    """One wave spawn order (§7.2): enemy kind, portal point, and the
    stagger delay in seconds from the wave's start. Generated rooms add
    an `elite` flag (plan §3) rolled per enemy from room 2 on."""

    kind: str
    point: tuple
    delay: float = 0.0
    elite: bool = False