"""Run settings: the tunable contract edited on the weapon-select screen.

RunSettings is a plain dataclass of every gameplay tunable the operator
asked to keep flexible (room generation, enemy counts, difficulty
progression, weapon/enemy damage, player stats). Two instances matter:

- ``CURRENT`` — the session-global instance the menu edits. It survives
  restarts within a session, so slider tweaks persist between runs.
- the run snapshot — ``Game`` copies CURRENT (or an injected settings
  object) at run start into ``game.settings``; all gameplay code reads
  the snapshot, never CURRENT, so a mid-run menu edit can never leak
  into a live simulation.

Slider specs (``SLIDERS``) are the single source of truth for the menu:
label, range, step, default, group, and display format. The menu draws
and hit-tests from these; ``clamp_all`` keeps any injected settings
inside the legal ranges.

Application points (one funnel each — see the plan, docs/PLAN_FULL_GAME.md §4):
- weapon_dmg_mult  -> systems.combat.hit_enemy / tick_damage
- enemy_dmg_mult   -> systems.combat.damage_player
- enemy_hp_mult + difficulty_ramp -> entity enemy constructors (via game)
- player stats     -> entities.player.Player
- everything else  -> dungeon/encounter generators read settings directly
"""

from dataclasses import dataclass, fields, replace

# --- slider display formats ------------------------------------------------

FMT_INT = "int"     # "6"
FMT_PCT = "pct"     # "55%"   (value * 100)
FMT_X = "x"         # "1.2x"
FMT_1D = "1d"       # "0.8"


@dataclass(frozen=True)
class SliderSpec:
    key: str
    label: str
    lo: float
    hi: float
    step: float
    default: float
    group: str
    fmt: str = FMT_1D
    blurb: str = ""


# Order = menu row order. Groups render as sections; the first slider of
# each group carries the section header.
SLIDERS: tuple[SliderSpec, ...] = (
    # RUN
    SliderSpec("rooms", "Rooms in run", 4, 24, 1, 20, "RUN", FMT_INT,
               "Procedural rooms per run, start to boss"),
    # GENERATION
    SliderSpec("obstacle_density", "Obstacle density", 0.0, 1.0, 0.05, 0.55,
               "GENERATION", FMT_PCT, "Pillars and cover blocks per room"),
    SliderSpec("deco_density", "Decoration density", 0.0, 1.0, 0.05, 0.60,
               "GENERATION", FMT_PCT, "Floor dressing and props per room"),
    SliderSpec("room_size_variance", "Room size variance", 0.0, 1.0, 0.05,
               0.50, "GENERATION", FMT_PCT, "How much room sizes differ"),
    # ENCOUNTERS
    SliderSpec("enemies_room1", "Enemies (room 1)", 2, 10, 1, 4,
               "ENCOUNTERS", FMT_INT, "Enemy count in the first room"),
    SliderSpec("enemies_per_room", "Enemies / room", 0.0, 3.0, 0.5, 0.35,
               "ENCOUNTERS", FMT_1D, "Extra enemies added per room"),
    SliderSpec("waves_per_room", "Waves per room", 1, 3, 1, 2, "ENCOUNTERS",
               FMT_INT, "Spawn waves inside each room"),
    SliderSpec("elite_chance", "Elite chance", 0.0, 1.0, 0.05, 0.20,
               "ENCOUNTERS", FMT_PCT, "Per-enemy elite roll (room 2+)"),
    SliderSpec("boss_power", "Boss power", 0.5, 3.0, 0.1, 1.2, "ENCOUNTERS",
               FMT_X, "Warden HP and damage scale"),
    # DIFFICULTY
    SliderSpec("difficulty_ramp", "Difficulty ramp", 0.0, 1.0, 0.05, 0.30,
               "DIFFICULTY", FMT_PCT, "Enemy HP growth per room depth"),
    SliderSpec("enemy_hp_mult", "Enemy HP", 0.5, 2.0, 0.05, 1.0,
               "DIFFICULTY", FMT_PCT, "Global enemy health multiplier"),
    SliderSpec("enemy_dmg_mult", "Enemy damage", 0.5, 2.0, 0.05, 1.0,
               "DIFFICULTY", FMT_PCT, "Global enemy damage to you"),
    # COMBAT
    SliderSpec("weapon_dmg_mult", "Weapon damage", 0.5, 2.0, 0.05, 1.0,
               "COMBAT", FMT_PCT, "All damage you deal"),
    SliderSpec("player_hp", "Player HP", 25, 150, 5, 50, "COMBAT", FMT_INT,
               "Your maximum health"),
    SliderSpec("player_speed_mult", "Move speed", 0.7, 1.4, 0.05, 1.0,
               "COMBAT", FMT_PCT, "Your movement speed"),
    SliderSpec("dodge_cd_mult", "Dodge cooldown", 0.6, 1.5, 0.05, 1.0,
               "COMBAT", FMT_PCT, "Dodge recovery length"),
)

SPEC_BY_KEY = {s.key: s for s in SLIDERS}
GROUPS: tuple[str, ...] = tuple(
    dict.fromkeys(s.group for s in SLIDERS))  # order-preserving unique


@dataclass
class RunSettings:
    """One run's tunables. Defaults mirror config.py demo values."""

    rooms: int = 20
    obstacle_density: float = 0.55
    deco_density: float = 0.60
    room_size_variance: float = 0.50
    enemies_room1: int = 4
    enemies_per_room: float = 0.35
    waves_per_room: int = 2
    elite_chance: float = 0.20
    boss_power: float = 1.20
    difficulty_ramp: float = 0.30
    enemy_hp_mult: float = 1.0
    enemy_dmg_mult: float = 1.0
    weapon_dmg_mult: float = 1.0
    player_hp: float = 50.0
    player_speed_mult: float = 1.0
    dodge_cd_mult: float = 1.0

    def snapshot(self) -> "RunSettings":
        """An independent copy (menu edits must not mutate a live run)."""
        return replace(self)

    def set(self, key: str, value: float) -> None:
        """Set one field through its slider spec (clamped + step-snapped)."""
        spec = SPEC_BY_KEY[key]
        value = snap_value(spec, value)
        setattr(self, key, int(value) if spec.fmt == FMT_INT else value)

    def reset(self) -> None:
        for spec in SLIDERS:
            setattr(self, spec.key, spec.default)


# --- session instance (menu edits this; it survives restarts) ---------------

CURRENT = RunSettings()


def snap_value(spec: SliderSpec, value: float) -> float:
    """Clamp `value` into the spec range and snap it onto the step grid."""
    value = max(spec.lo, min(spec.hi, float(value)))
    steps = round((value - spec.lo) / spec.step)
    value = spec.lo + steps * spec.step
    return round(value, 4)


def clamp_all(settings: RunSettings) -> RunSettings:
    """Force every field inside its slider range (injected-settings safety)."""
    for spec in SLIDERS:
        value = snap_value(spec, getattr(settings, spec.key))
        if spec.fmt == FMT_INT:
            value = int(round(value))
        setattr(settings, spec.key, value)
    return settings


def format_value(spec: SliderSpec, value: float) -> str:
    """Display string for a slider value, per its format."""
    if spec.fmt == FMT_INT:
        return str(int(round(value)))
    if spec.fmt == FMT_PCT:
        return f"{int(round(value * 100))}%"
    if spec.fmt == FMT_X:
        return f"{value:.1f}x"
    return f"{value:.1f}"


def defaults() -> RunSettings:
    s = RunSettings()
    s.reset()
    return s


def field_names() -> tuple[str, ...]:
    return tuple(f.name for f in fields(RunSettings))