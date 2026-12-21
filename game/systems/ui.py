"""HUD, banners, pause overlay, end screen, and the grade table.

GAME_DESIGN.md §9 (HUD), §7.4 (end screen and grades). Fonts and
overlay surfaces are created lazily and cached once (§10.6: no
per-frame surface creation).
"""

import pygame

from .. import config
from ..entities.pickups import Rune

_FONTS: dict = {}
_PAUSE_OVERLAY = None
_FADE_OVERLAY = None

RUNE_LABELS = {
    "edge": "Edge: +20% damage",
    "haste": "Haste: +15% move, +10% dodge speed",
    "timing": "Timing: dodge cooldown 0.55 to 0.42",
}

GRADE_COLORS = {
    "S": (255, 210, 122),
    "A": (120, 220, 255),
    "B": (235, 235, 245),
    "C": (160, 160, 175),
}


def _font(size):
    f = _FONTS.get(size)
    if f is None:
        f = pygame.font.SysFont(None, size)
        _FONTS[size] = f
    return f


def reset_cache():
    """Drop cached fonts and overlay surfaces. They go stale across a
    pygame.quit()/init() cycle, so every new Game calls this."""
    global _FONTS, _PAUSE_OVERLAY, _FADE_OVERLAY
    _FONTS = {}
    _PAUSE_OVERLAY = None
    _FADE_OVERLAY = None


def grade(stats):
    """S/A/B/C from run time and hits taken (§7.4)."""
    t = stats["time"]
    hits = stats["hits_taken"]
    if t <= config.GRADE_S_TIME and hits <= config.GRADE_S_HITS:
        return "S"
    if t <= config.GRADE_A_TIME and hits <= config.GRADE_A_HITS:
        return "A"
    if t <= config.GRADE_B_TIME:
        return "B"
    return "C"


def _clock(t):
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def _center_text(s, text, size, color, y):
    surf = _font(size).render(text, True, color)
    s.blit(surf, (config.WINDOW_WIDTH // 2 - surf.get_width() // 2, y))


def draw_hud(game, s):
    w = config.WINDOW_WIDTH
    p = game.player
    waves = game.waves

    # HP bar (§9): bottom-left, mercy flash white.
    bx, by = config.HP_BAR_POS
    bw, bh = config.HP_BAR_SIZE
    frac = max(0.0, p.hp / config.PLAYER_HP)
    pygame.draw.rect(s, (40, 40, 52), (bx, by, bw, bh))
    if frac > 0.0:
        fill = (255, 255, 255) if p.mercy_t > 0.0 else config.HP_BAR_COLOR
        pygame.draw.rect(s, fill, (bx, by, int(bw * frac), bh))
    pygame.draw.rect(s, (90, 90, 110), (bx, by, bw, bh), 2)

    # Dodge pip: cyan ready, grey cooling.
    ready = p.dodge_cd <= 0.0
    pygame.draw.circle(s, config.DODGE_COLOR if ready else (110, 110, 125),
                       (int(bx + bw + 18), int(by + bh // 2)), 8)

    # Ability icon + radial cooldown, bottom-center (§9).
    wi = p.weapon_index
    ab = config.WEAPONS[wi]
    ax, ay = w // 2, int(by + bh // 2)
    pygame.draw.rect(s, (40, 40, 52), (ax - 14, ay - 14, 28, 28))
    pygame.draw.polygon(s, (255, 210, 122),
                        [(ax, ay - 7), (ax + 7, ay), (ax, ay + 7),
                         (ax - 7, ay)])
    if ab.ability_cooldown > 0.0 and p.atk.ability_cd[wi] > 0.0:
        frac_cd = p.atk.ability_cd[wi] / ab.ability_cooldown
        pygame.draw.arc(s, (150, 150, 170),
                        pygame.Rect(ax - 14, ay - 14, 28, 28),
                        1.5708, 1.5708 + 6.2832 * (1.0 - frac_cd), 3)
    pygame.draw.rect(s, (90, 90, 110), (ax - 14, ay - 14, 28, 28), 2)

    # Weapon slots 1/2/3, bottom-right; active highlighted, heavy cd arc.
    slot = 34
    sx = w - 24 - 3 * slot
    for i, weapon in enumerate(config.WEAPONS):
        x0 = sx + i * slot
        active = i == wi
        pygame.draw.rect(s, (60, 56, 80) if active else (40, 40, 52),
                         (x0, by, slot - 4, bh))
        pygame.draw.rect(s, config.NUM_GOLD if active else (90, 90, 110),
                         (x0, by, slot - 4, bh), 2)
        s.blit(_font(14).render(str(i + 1), True, (230, 230, 240)),
               (x0 + 4, by + 1))
        hcd = p.atk.heavy_cd[i]
        if weapon.heavy_cooldown > 0.0 and hcd > 0.0:
            pygame.draw.arc(s, (150, 150, 170),
                            pygame.Rect(x0, by, slot - 4, bh),
                            1.5708,
                            1.5708 + 6.2832 * (1.0 - hcd / weapon.heavy_cooldown),
                            2)

    # Coin counter, top-left; timer, top-right.
    pygame.draw.circle(s, (255, 215, 0), (32, 32), 8)
    s.blit(_font(22).render(str(game.stats["coins"]), True, (235, 235, 245)),
           (46, 20))
    t = _clock(game.stats["time"])
    tw = _font(22).size(t)[0]
    s.blit(_font(22).render(t, True, (235, 235, 245)), (w - 24 - tw, 20))

    # Wave banner + tranche sub-banner, top-center (§7.2).
    if waves.banner_t > 0.0 and waves.banner_text:
        _center_text(s, waves.banner_text, 44, config.NUM_GOLD, 90)
    if waves.sub_banner_t > 0.0 and waves.sub_banner_text:
        _center_text(s, waves.sub_banner_text, 30, config.NUM_RED, 140)

    # Rune prompt while the cache is out (§9): labels on hover.
    if waves.cache_active and not waves.door_opened:
        prompt = _font(30).render("Choose your ember", True, (58, 44, 18))
        s.blit(prompt, (config.WINDOW_WIDTH // 2 - prompt.get_width() // 2 + 2,
                        202))
        _center_text(s, "Choose your ember", 30, config.NUM_GOLD, 200)
        mx, my = game.input.mouse
        for pk in game.pickups:
            if isinstance(pk, Rune) and not pk.picked and not pk.fading:
                dx, dy = mx - pk.pos[0], my - pk.pos[1]
                if dx * dx + dy * dy <= 40.0 * 40.0:
                    label = RUNE_LABELS[pk.key]
                    surf = _font(16).render(label, True, (235, 235, 245))
                    s.blit(surf, (int(pk.pos[0]) - surf.get_width() // 2,
                                  int(pk.pos[1]) - 34))


def draw_pause(game, s):
    global _PAUSE_OVERLAY
    if _PAUSE_OVERLAY is None:
        _PAUSE_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
        _PAUSE_OVERLAY.fill((0, 0, 0, 150))
    s.blit(_PAUSE_OVERLAY, (0, 0))
    _center_text(s, "PAUSED", 52, (235, 235, 245), 300)
    _center_text(s, "Esc resume · R restart · Q quit", 24,
                 (180, 180, 195), 360)


def draw_end_fade(game, s):
    global _FADE_OVERLAY
    if _FADE_OVERLAY is None:
        _FADE_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
    k = min(1.0, max(0.0,
                     1.0 - game.waves.end_fade_t / config.END_FADE_TIME))
    _FADE_OVERLAY.fill((10, 10, 16, int(255 * k)))
    s.blit(_FADE_OVERLAY, (0, 0))


def _weapons_used(game):
    used = game.stats["weapons_used"]
    names = [w.name for w in config.WEAPONS if w.name in used]
    return ", ".join(names) if names else "none"


def _weapon_breakdown(game):
    parts = [f"{name} {n}" for name, n in game.stats["kills_by_weapon"].items()
             if n]
    return " (" + ", ".join(parts) + ")" if parts else ""


def draw_end_screen(game, s):
    s.fill(config.BG_COLOR)  # opaque: the arena must not bleed through
    st = game.stats
    victory = game.waves.victory
    title = "TRIAL COMPLETE" if victory else "TRIAL FAILED"
    _center_text(s, title, 56,
                 config.NUM_GOLD if victory else config.NUM_RED, 110)
    g = grade(st)
    surf = _font(72).render(f"Grade {g}", True, GRADE_COLORS[g])
    s.blit(surf, (config.WINDOW_WIDTH // 2 - surf.get_width() // 2, 190))
    lines = [
        f"Time  {_clock(st['time'])}",
        f"Kills  {st['kills']}" + _weapon_breakdown(game),
        f"Coins  {st['coins']}",
        f"Perfect dodges  {st['perfect_dodges']}",
        f"Hits taken  {st['hits_taken']}",
        f"Weapons used  {_weapons_used(game)}",
    ]
    y = 310
    for line in lines:
        _center_text(s, line, 26, (225, 225, 235), y)
        y += 38
    _center_text(s, "R restart, Esc quit", 22, (198, 198, 210), y + 24)