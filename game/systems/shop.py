"""Supply posts: the merchant shops of rooms 7 / 14 / 19 (2026-12-21
operator addendum).

A supply post is a safe room: no waves, no cache — the doors open a
moment after entry and FENCE-9, the fence bot, trades run currency
(the coins the roster already drops) for run-scaled upgrades:

- EMBER TONIC      restore 30 HP
- ASH PLATING      +10 max HP (and restore 10)
- FORGE WHETSTONE  +8% weapon damage for the rest of the run
- rune shards      +1 level of Edge / Haste / Timing (cap 3)

Stock is seeded per post from (run seed, room index) — deterministic,
never game.rng. One rune line is always sold out per post (which one
rotates by seed), so the six-row layout stays stable while the
availability varies. Buying is player-driven; the simulation clock
freezes while the trade panel is open (State.SHOP).

The merchant is presentation-only: no collision, no AI. The trade
panel opens with E inside the interaction radius.
"""

import math
import random
from dataclasses import dataclass

import pygame

from .. import audio, config, theme
from ..entities.pickups import RUNE_COLORS
from ..mathx import vdist
from . import flames as flames_mod

MERCHANT_NAME = "FENCE-9"

# Merchant lines (private RNG picks; deterministic per post).
LINES_ENTER = (
    "FENCE-9 online. Stock is stock. Coin is coin.",
    "A live one. Browse fast, the gate waits.",
    "Coin first. Feelings later. Stock is stock.",
)
LINES_BUY = (
    "Good trade, runner.",
    "Pleasure doing business.",
    "The forge thanks you.",
    "Keep it crisp.",
)
LINES_DENY = (
    "Come back rich, or don't come back.",
    "No coin, no wares. Simple arithmetic.",
    "The stock isn't charity, runner.",
)
LINES_MAXED = (
    "That edge is already keen enough.",
    "Maxed. I don't sell miracles.",
)
LINES_EXIT = (
    "The gate remembers.",
    "Walk sharp, runner.",
    "Do come again. Probably not.",
)
LINES_CRAFT = (
    "The forge answers. Once forged, once.",
    "Three stacks, one flame. Fair trade.",
    "Burn it well — it's yours alone.",
)
LINES_CRAFT_DENY = (
    "Three of a kind, runner. You've got fewer.",
    "The forge wants all three. No half-stacks.",
)


@dataclass
class ShopItem:
    """One trade row: static catalog data + this post's stock."""
    key: str
    name: str
    desc: str
    cost: int
    kind: str            # heal | maxhp | dmg | rune
    rune_key: str = ""   # for kind == "rune"
    stock: int = 0


# The fixed six-row catalog (layout stability); stock is assigned per
# post by make_shop(). Rune names/descriptions mirror ui.RUNE_LABELS.
_CATALOG = (
    ("tonic", "EMBER TONIC", "Restore 30 HP.", 15, "heal", ""),
    ("plating", "ASH PLATING", "+10 max HP, restore 10.", 30, "maxhp", ""),
    ("whetstone", "FORGE WHETSTONE",
     "+8% weapon damage, this run.", 35, "dmg", ""),
    ("shard_edge", "EMBER SHARD",
     "+1 Edge rune: +20% damage.", 25, "rune", "edge"),
    ("shard_haste", "HASTE COIL",
     "+1 Haste rune: +15% move, +10% dodge speed.", 25, "rune", "haste"),
    ("shard_timing", "TIMING GEAR",
     "+1 Timing rune: dodge cooldown down.", 25, "rune", "timing"),
)


class ShopState:
    """One supply post's live state (inventory, panel, merchant voice)."""

    def __init__(self, game, room_number: int, room_index: int):
        self.game = game
        self.room_number = room_number
        self.room_index = room_index  # sticky FLAMES offers key on it
        self.opened = False          # trade panel visible
        self.message = ""
        self.message_t = 0.0
        self.items = []
        self.flame_offers = []       # three FLAMES slots (D2), set below
        # Private stream off (run seed, room index): stock + lines never
        # touch game.rng, so baking/trading can't drift the sim.
        self._rng = random.Random(
            (int(getattr(game, "run_seed", 0)) * 1000003
             + (room_index + 1) * 7919) & 0x7FFFFFFF)
        self._build_stock()
        self.say(self._rng.choice(LINES_ENTER))
        # Flame offers draw AFTER the stock/enter-line draws, so the
        # existing economy RNG sequence stays byte-identical.
        self._build_flame_offers()

    def _build_stock(self):
        base = {
            "tonic": 2, "plating": 1, "whetstone": 1,
            "shard_edge": 0, "shard_haste": 0, "shard_timing": 0,
        }
        # One rune line is in stock per post; which one rotates by seed.
        stocked = self._rng.choice(("shard_edge", "shard_haste",
                                    "shard_timing"))
        base[stocked] = 1
        self.items = [
            ShopItem(key=key, name=name, desc=desc, cost=cost,
                     kind=kind, rune_key=rune, stock=base[key])
            for (key, name, desc, cost, kind, rune) in _CATALOG
        ]

    def _build_flame_offers(self):
        """D2: three forge slots — one uncrafted flame per rune type
        when the catalog allows, drawn off the private _rng. Crafted
        flames are never offered again (the owned set is run state);
        an exhausted rune type leaves an empty slot.

        Sticky per post: offers are built ONCE per post per run and
        stored on the run state, so a crafted flame keeps showing
        FORGED at that post on re-visits and every post's list stays
        stable. The first-visit draw order (stock, enter line, offers)
        keeps the economy RNG sequence untouched. Never game.rng."""
        store = getattr(self.game, "flame_offers_by_post", None)
        if store is not None and self.room_index in store:
            by_id = {f.id: f for f in flames_mod.FLAMES}
            self.flame_offers = [by_id.get(fid) for fid in
                                 store[self.room_index]]
            return
        owned = getattr(self.game, "flames_owned", frozenset())
        offers = []
        for key in flames_mod.RUNE_KEYS:
            pool = [f for f in flames_mod.FLAMES
                    if f.rune_key == key and f.id not in owned]
            offers.append(self._rng.choice(pool) if pool else None)
        if store is not None:
            store[self.room_index] = [f.id if f is not None else None
                                      for f in offers]
        self.flame_offers = offers

    def say(self, line: str):
        self.message = line
        self.message_t = 3.2

    @property
    def merchant_pos(self):
        return self._merchant_pos

    def place(self, pos):
        """Set the stall position (room centre, resolved clear)."""
        self._merchant_pos = pos


# --- interaction -------------------------------------------------------------

def make_shop(game, room_number: int, room_index: int) -> ShopState:
    """Build the post for one shop room; the stall sits at the room
    centre (the keep-out guarantees clear ground there)."""
    shop = ShopState(game, room_number, room_index)
    shop.place(game.arena.resolve(game.arena.center, 30.0))
    return shop


def in_range(game) -> bool:
    """True when the player stands close enough to trade."""
    shop = getattr(game, "shop", None)
    if shop is None:
        return False
    return vdist(game.player.pos, shop.merchant_pos) \
        <= config.SHOP_INTERACT_RANGE


def try_interact(game) -> bool:
    """E key inside a supply post: toggle the trade panel."""
    shop = getattr(game, "shop", None)
    if shop is None or not in_range(game):
        return False
    if shop.opened:
        close(game)
    else:
        shop.opened = True
        audio.play("shop_open")
    return True


def open_panel(game):
    shop = getattr(game, "shop", None)
    if shop is not None:
        shop.opened = True
        audio.play("shop_open")


def close(game):
    shop = getattr(game, "shop", None)
    if shop is not None and shop.opened:
        shop.opened = False
        shop.say(shop._rng.choice(LINES_EXIT))
        audio.play("shop_close")


def update(game, dt):
    shop = getattr(game, "shop", None)
    if shop is not None and shop.message_t > 0.0:
        shop.message_t = max(0.0, shop.message_t - dt)


def _applicable(game, item) -> bool:
    """Stock/applicability gate beyond coins (rune cap, etc.)."""
    if item.kind == "rune":
        lvl = int(game.runes.get(item.rune_key, 0) or 0)
        return lvl < config.RUNE_STACK_CAP
    return True


def buy(game, index: int) -> str:
    """Buy row `index`. Returns 'bought' | 'no_stock' | 'no_coins' |
    'maxed' | 'bad_index' — the caller (input layer) only reacts."""
    shop = getattr(game, "shop", None)
    if shop is None:
        return "bad_index"
    if not (0 <= index < len(shop.items)):
        return "bad_index"
    item = shop.items[index]
    if item.stock <= 0:
        shop.say(shop._rng.choice(LINES_DENY))
        audio.play("shop_deny")
        return "no_stock"
    if not _applicable(game, item):
        shop.say(shop._rng.choice(LINES_MAXED))
        audio.play("shop_deny")
        return "maxed"
    if game.stats["coins"] < item.cost:
        shop.say(shop._rng.choice(LINES_DENY))
        audio.play("shop_deny")
        return "no_coins"
    game.stats["coins"] -= item.cost
    item.stock -= 1
    game.stats["purchases"] += 1
    _apply(game, item)
    shop.say(shop._rng.choice(LINES_BUY))
    audio.play("shop_buy")
    game.fx.ring(game.player.pos, 30.0, theme.GOLD_BRIGHT, life=0.3)
    return "bought"


def _apply(game, item):
    p = game.player
    if item.kind == "heal":
        p.hp = min(p.max_hp, p.hp + 30.0)
        game.fx.float_text(p.pos, "+30 HP", (120, 255, 140))
    elif item.kind == "maxhp":
        game.bonus_max_hp += 10.0
        p.hp = min(p.max_hp, p.hp + 10.0)
        game.fx.float_text(p.pos, "+10 MAX HP", (120, 255, 140))
    elif item.kind == "dmg":
        game.bonus_dmg_mult *= 1.08
        game.fx.float_text(p.pos, "+8% DMG", config.NUM_GOLD)
    elif item.kind == "rune":
        game.runes[item.rune_key] = min(
            config.RUNE_STACK_CAP,
            int(game.runes.get(item.rune_key, 0) or 0) + 1)
        game.fx.float_text(p.pos, f"+1 {item.rune_key.upper()}",
                           theme.GOLD_BRIGHT)


def craft(game, index: int) -> str:
    """Forge the flame offered in FLAMES slot `index` (keys 7-9).

    Runes only (decision D1): spending ALL 3 stacks of the matching
    rune, never coins. Returns 'crafted' | 'no_runes' | 'already' |
    'no_offer' | 'bad_index' — the caller (input layer) only reacts."""
    shop = getattr(game, "shop", None)
    if shop is None or not (0 <= index < len(shop.flame_offers)):
        return "bad_index"
    flame = shop.flame_offers[index]
    if flame is None:
        return "no_offer"
    if flame.id in getattr(game, "flames_owned", frozenset()):
        return "already"
    level = int(game.runes.get(flame.rune_key, 0) or 0)
    if level < config.RUNE_STACK_CAP:
        shop.say(shop._rng.choice(LINES_CRAFT_DENY))
        audio.play("shop_deny")
        return "no_runes"
    # The domain call consumes the stacks, owns the flame, subscribes
    # its handlers on the event bus, and fires flame_crafted.
    result = flames_mod.craft(game, flame.id)
    if result != "crafted":
        return result
    game.stats["purchases"] += 1
    shop.say(shop._rng.choice(LINES_CRAFT))
    audio.play("flame_craft")
    p = game.player
    game.fx.ring(p.pos, 34.0, theme.GOLD_BRIGHT, life=0.35)
    game.fx.float_text(p.pos, f"{flame.name} FORGED", theme.GOLD_BRIGHT)
    return "crafted"


# --- presentation -------------------------------------------------------------

def render_merchant(game, screen, offset):
    """FENCE-9's stall at the room centre: counter with goods, striped
    awning on steel poles, rim-lit hooded vendor, backed neon sign, and
    the trade prompt when the player is close. Pure presentation — no
    collision, no RNG (the bob reads off the run clock). The message
    plate is drawn separately (render_merchant_plate) after entities so
    the player never occludes it."""
    shop = getattr(game, "shop", None)
    if shop is None:
        return
    ox, oy = offset
    mx, my = shop.merchant_pos
    x = int(mx) + ox
    y = int(my) + oy
    t = game.stats["time"]
    bob = int(2.0 * math.sin(t * 2.2))

    # floor glow under the stall: pooled rings + a readable outline
    theme.glow(screen, (x, y + 14), 40, theme.NEON_CYAN, rings=3, step=5)
    pygame.draw.circle(screen, theme.dim(theme.NEON_CYAN, 0.45),
                       (x, y + 14), 52, 2)

    # vendor (behind the counter): steel hood + shoulders, rim-lit so
    # the silhouette reads on the dark floor (dark-on-dark rule)
    vy = y - 16 + bob
    pygame.draw.rect(screen, (52, 58, 68), (x - 16, vy + 4, 32, 12))
    pygame.draw.line(screen, (120, 128, 140), (x - 16, vy + 4),
                     (x + 16, vy + 4), 2)
    pygame.draw.circle(screen, (72, 80, 92), (x, vy), 12)
    pygame.draw.circle(screen, (150, 160, 174), (x, vy), 12, 2)
    pygame.draw.arc(screen, (176, 186, 200),
                    pygame.Rect(x - 12, vy - 12, 24, 24), 100, 170, 2)
    pygame.draw.circle(screen, (22, 26, 32), (x, vy + 3), 6)
    for sgn in (1, -1):
        ex = x + sgn * 4
        pygame.draw.circle(screen, theme.NEON_CYAN, (ex, vy + 2), 2)
        theme.glow(screen, (ex, vy + 2), 2, theme.NEON_CYAN, rings=1,
                   step=2)
    # antenna with a pink tip — the fence bot's tell
    pygame.draw.line(screen, (120, 128, 140), (x + 8, vy - 9),
                     (x + 14, vy - 18), 2)
    pygame.draw.circle(screen, theme.NEON_PINK, (x + 14, vy - 19), 3)
    theme.glow(screen, (x + 14, vy - 19), 3, theme.NEON_PINK, rings=1,
               step=3)
    # scanner arm resting on the counter
    pygame.draw.line(screen, (72, 80, 92), (x + 10, vy + 8),
                     (x + 24, y + 2), 3)
    pygame.draw.circle(screen, theme.NEON_PINK, (x + 25, y + 1), 2)

    # counter: steel front panel, light top edge, neon trim, rivets
    counter = pygame.Rect(x - 46, y - 2, 92, 26)
    pygame.draw.rect(screen, (*theme.STEEL, 255), counter)
    pygame.draw.rect(screen, (*theme.lighten(theme.STEEL, 0.45), 255),
                     (counter.x, counter.y, counter.w, 3))
    pygame.draw.rect(screen, (*theme.OUTLINE, 255), counter, 1)
    pygame.draw.line(screen, (*theme.dim(theme.NEON_CYAN, 0.8), 255),
                     (counter.x + 4, counter.bottom - 4),
                     (counter.right - 4, counter.bottom - 4), 2)
    theme.rivets(screen, counter, inset=5, step=20)
    # goods on the counter: tonic vial, plate segment, whetstone bar
    pygame.draw.rect(screen, (210, 76, 76), (x - 36, y - 12, 8, 12))
    pygame.draw.circle(screen, (255, 140, 140), (x - 32, y - 12), 4)
    pygame.draw.rect(screen, (178, 186, 198), (x - 14, y - 9, 16, 9))
    pygame.draw.line(screen, (10, 12, 16), (x - 14, y),
                     (x + 2, y), 1)
    pygame.draw.line(screen, (224, 232, 242), (x - 14, y - 9),
                     (x + 2, y - 9), 2)
    pygame.draw.rect(screen, (230, 178, 88), (x + 16, y - 9, 14, 8))
    pygame.draw.line(screen, (255, 214, 130), (x + 16, y - 9),
                     (x + 30, y - 9), 2)

    # awning: pink/steel stripes on 5 px poles — the dark stripes stay
    # visible against the floor so the canopy reads as one piece
    canopy_y = y - 62
    for sgn in (1, -1):
        px = x + sgn * 50
        pygame.draw.line(screen, (104, 112, 124), (px, canopy_y),
                         (px, y + 10), 5)
        pygame.draw.line(screen, (40, 44, 52), (px + sgn * 3, canopy_y),
                         (px + sgn * 3, y + 10), 1)
    for i in range(6):
        col = theme.NEON_PINK if i % 2 == 0 else (64, 70, 80)
        pygame.draw.rect(screen, col,
                         (x - 54 + i * 18, canopy_y, 18, 12))
    pygame.draw.rect(screen, (*theme.OUTLINE, 255),
                     (x - 54, canopy_y, 108, 12), 1)
    pygame.draw.line(screen, (150, 158, 170),
                     (x - 54, canopy_y + 12), (x + 54, canopy_y + 12), 2)

    # backed neon sign (the plate keeps it from reading as floating UI)
    sign = theme.neon_text("industrial", 15, "SUPPLY", theme.NEON_CYAN,
                           glow=theme.NEON_CYAN)
    sw = sign.get_width() + 18
    plate = pygame.Rect(x - sw // 2, canopy_y - 28, sw, 20)
    pygame.draw.rect(screen, (10, 12, 16), plate)
    pygame.draw.rect(screen, (*theme.dim(theme.NEON_CYAN, 0.5), 255),
                     plate, 1)
    screen.blit(sign, (plate.centerx - sign.get_width() // 2,
                       plate.y + 2))
    tag = theme.font("digital", 11).render(MERCHANT_NAME, True,
                                           (212, 220, 230))
    screen.blit(tag, (x - tag.get_width() // 2, canopy_y - 44))

    # trade prompt when close (and the panel is not already up)
    if in_range(game) and not shop.opened:
        prompt = theme.neon_text("industrial", 16, "E — TRADE",
                                 theme.ICE_WHITE, glow=theme.GOLD_BRIGHT)
        py = canopy_y - 86 + int(3.0 * math.sin(t * 4.0))
        screen.blit(prompt, (x - prompt.get_width() // 2, py))
        # anchor chevron tucked under the visible text, pointing down
        cx0 = x
        cy0 = py + prompt.get_height() - 8
        pygame.draw.line(screen, theme.GOLD_BRIGHT, (cx0 - 7, cy0),
                         (cx0, cy0 + 7), 3)
        pygame.draw.line(screen, theme.GOLD_BRIGHT, (cx0, cy0 + 7),
                         (cx0 + 7, cy0), 3)


def render_merchant_plate(game, screen, offset):
    """The merchant's current line on a plate under the stall — drawn
    after entities so a player standing at the counter never occludes
    it (frame review 2026-12-21: the world-pass plate was covered)."""
    shop = getattr(game, "shop", None)
    if shop is None or shop.message_t <= 0.0 or not shop.message:
        return
    ox, oy = offset
    mx, my = shop.merchant_pos
    x = int(mx) + ox
    y = int(my) + oy
    surf = theme.font("digital", 14).render(shop.message, True,
                                            theme.ICE_WHITE)
    w, h = surf.get_size()
    plate = pygame.Rect(x - w // 2 - 7, y + 32, w + 14, h + 10)
    pygame.draw.rect(screen, (8, 10, 16), plate)
    pygame.draw.rect(screen, (*theme.dim(theme.NEON_CYAN, 0.7), 255),
                     plate, 1)
    screen.blit(surf, (plate.x + 7, plate.y + 5))


def row_rects():
    """Click targets for the trade panel rows (hit-test source of truth,
    same pattern as ui.menu_slider_track_rect)."""
    panel = panel_rect()
    rows = []
    top = panel.y + 96
    for i in range(len(_CATALOG)):
        rows.append(pygame.Rect(panel.x + 18, top + i * 44,
                                panel.w - 36, 40))
    return rows


def flame_row_rects():
    """Click targets for the three FLAMES forge slots (the hit-test
    source of truth for crafting — same pattern as row_rects)."""
    panel = panel_rect()
    rows = []
    top = panel.y + 388
    for i in range(3):
        rows.append(pygame.Rect(panel.x + 18, top + i * 44,
                                panel.w - 36, 40))
    return rows


def panel_rect():
    # 620 x 600: six 44 px coin rows from y+96 (ending y+360), a FLAMES
    # header + owned readout, three 44 px forge slots from y+388
    # (ending y+528), plus the reserved footer strip (merchant line +
    # controls hint) below.
    w, h = 620, 600
    return pygame.Rect(config.WINDOW_WIDTH // 2 - w // 2,
                       config.WINDOW_HEIGHT // 2 - h // 2 - 10, w, h)


def row_hit(pos):
    """Row index under `pos`, or None (headers/empty space never hit)."""
    for i, rect in enumerate(row_rects()):
        if rect.collidepoint(pos):
            return i
    return None


def flame_hit(pos):
    """FLAMES slot index under `pos`, or None."""
    for i, rect in enumerate(flame_row_rects()):
        if rect.collidepoint(pos):
            return i
    return None


def render_overlay(game, screen):
    """The trade panel: steel plate, coin count, six stock rows with
    cost/stock/key badges, the merchant's line, and the controls hint.
    Frozen-sim overlay — drawn on top of the live room in State.SHOP."""
    shop = getattr(game, "shop", None)
    if shop is None:
        return
    panel = panel_rect()
    # dim the room behind the plate
    veil = pygame.Surface((config.WINDOW_WIDTH, config.WINDOW_HEIGHT),
                          pygame.SRCALPHA)
    veil.fill((4, 6, 10, 150))
    screen.blit(veil, (0, 0))
    pygame.draw.rect(screen, (*theme.mix(theme.STEEL, theme.SHADOW, 0.2),
                              255), panel)
    pygame.draw.line(screen, (*theme.lighten(theme.STEEL, 0.3), 255),
                     panel.topleft, panel.topright, 1)
    pygame.draw.rect(screen, (*theme.NEON_CYAN, 255), panel, 2)
    theme.rivets(screen, panel, inset=6, step=44)

    # title + coin count
    title = theme.neon_text("industrial", 26,
                            f"SUPPLY POST — {MERCHANT_NAME}",
                            theme.ICE_WHITE, glow=theme.NEON_CYAN)
    screen.blit(title, (panel.centerx - title.get_width() // 2,
                        panel.y + 14))
    coins = theme.font("digital", 16).render(
        f"COINS  {game.stats['coins']}", True, (255, 215, 0))
    screen.blit(coins, (panel.right - coins.get_width() - 18,
                        panel.y + 52))
    sub = theme.font("digital", 12).render(
        f"POST {shop.room_number} — stock is stock, coin is coin",
        True, (150, 158, 170))
    screen.blit(sub, (panel.x + 18, panel.y + 54))

    # rows
    afford = game.stats["coins"]
    for i, (item, rect) in enumerate(zip(shop.items, row_rects())):
        sold_out = item.stock <= 0
        maxed = item.kind == "rune" and not _applicable(game, item)
        poor = not sold_out and afford < item.cost
        dim = sold_out or maxed
        fill = (24, 28, 34) if not dim else (18, 21, 26)
        pygame.draw.rect(screen, fill, rect)
        edge_col = ((120, 128, 138) if dim
                    else theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.3))
        pygame.draw.rect(screen, edge_col, rect, 1)
        # key badge
        badge = pygame.Rect(rect.x + 6, rect.y + 8, 24, 24)
        pygame.draw.rect(screen, (12, 15, 20), badge)
        pygame.draw.rect(screen, edge_col, badge, 1)
        num = theme.font("digital", 14).render(
            str(i + 1), True,
            (150, 156, 165) if dim else theme.ICE_WHITE)
        screen.blit(num, (badge.centerx - num.get_width() // 2,
                          badge.centery - num.get_height() // 2))
        # name + desc
        name_col = (140, 146, 155) if dim else theme.GOLD_BRIGHT
        name = theme.font("industrial", 16).render(item.name, True,
                                                   name_col)
        screen.blit(name, (rect.x + 38, rect.y + 3))
        desc_col = (120, 126, 135) if dim else (214, 222, 232)
        desc = theme.font("digital", 12).render(item.desc, True, desc_col)
        screen.blit(desc, (rect.x + 38, rect.y + 22))
        # stock pips + cost
        if sold_out:
            stock_s = theme.font("digital", 13).render(
                "SOLD OUT", True, (150, 90, 90))
            screen.blit(stock_s, (rect.right - stock_s.get_width() - 92,
                                  rect.y + 12))
        elif maxed:
            stock_s = theme.font("digital", 13).render(
                "MAXED", True, (150, 140, 90))
            screen.blit(stock_s, (rect.right - stock_s.get_width() - 92,
                                  rect.y + 12))
        else:
            for s in range(item.stock):
                pygame.draw.circle(screen, (255, 215, 0),
                                   (rect.right - 100 + s * 10,
                                    rect.y + 19), 3)
        cost_col = ((150, 90, 90) if poor else
                    (255, 215, 0) if not dim else (140, 146, 155))
        cost = theme.font("digital", 15).render(
            f"{item.cost}c", True, cost_col)
        screen.blit(cost, (rect.right - cost.get_width() - 8,
                           rect.y + 11))

    # FLAMES section (decision D2): three forge slots derived from the
    # catalog + owned set + this post's private rng. Keys 7-9 forge;
    # a flame forged this visit stays visible as CRAFTED (the operator's
    # "show the already-purchased item"), and crafted flames are never
    # offered again at later posts.
    head = theme.font("digital", 14).render(
        "FLAMES — spend 3 matching runes", True, theme.GOLD_BRIGHT)
    screen.blit(head, (panel.x + 18, panel.y + 366))
    forged = theme.font("digital", 12).render(
        f"FORGED {len(game.flames_owned)}/{len(flames_mod.FLAMES)}",
        True, (150, 158, 170))
    screen.blit(forged, (panel.right - forged.get_width() - 18,
                         panel.y + 367))
    for i, (flame, rect) in enumerate(
            zip(shop.flame_offers, flame_row_rects())):
        owned = flame is not None and flame.id in game.flames_owned
        level = (int(game.runes.get(flame.rune_key, 0) or 0)
                 if flame is not None else 0)
        ready = (flame is not None and not owned
                 and level >= config.RUNE_STACK_CAP)
        dim = owned or flame is None
        fill = (24, 28, 34) if not dim else (18, 21, 26)
        pygame.draw.rect(screen, fill, rect)
        edge_col = ((120, 128, 138) if dim
                    else theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.3))
        pygame.draw.rect(screen, edge_col, rect, 1)
        # key badge 7/8/9
        badge = pygame.Rect(rect.x + 6, rect.y + 8, 24, 24)
        pygame.draw.rect(screen, (12, 15, 20), badge)
        pygame.draw.rect(screen, edge_col, badge, 1)
        num = theme.font("digital", 14).render(
            str(i + 7), True,
            (150, 156, 165) if dim else theme.ICE_WHITE)
        screen.blit(num, (badge.centerx - num.get_width() // 2,
                          badge.centery - num.get_height() // 2))
        if flame is None:
            empty = theme.font("industrial", 16).render(
                "— NO BLUEPRINT —", True, (140, 146, 155))
            screen.blit(empty, (rect.x + 38, rect.y + 11))
            continue
        name_col = ((140, 146, 155) if owned
                    else theme.GOLD_BRIGHT if ready
                    else (214, 222, 232))
        name = theme.font("industrial", 16).render(flame.name, True,
                                                   name_col)
        screen.blit(name, (rect.x + 38, rect.y + 3))
        desc_col = (120, 126, 135) if dim else (214, 222, 232)
        desc = theme.font("digital", 12).render(flame.desc, True,
                                                desc_col)
        screen.blit(desc, (rect.x + 38, rect.y + 22))
        if owned:
            stamp = theme.font("digital", 13).render(
                "CRAFTED", True, (150, 130, 90))
            screen.blit(stamp, (rect.right - stamp.get_width() - 12,
                                rect.y + 12))
        else:
            cost_col = RUNE_COLORS[flame.rune_key]
            cost = theme.font("digital", 14).render(
                f"3× {flame.rune_key.upper()}", True, cost_col)
            screen.blit(cost, (rect.right - cost.get_width() - 8,
                               rect.y + 4))
            st_col = (120, 255, 140) if ready else (200, 110, 110)
            st = theme.font("digital", 13).render(
                f"{level}/{config.RUNE_STACK_CAP}", True, st_col)
            screen.blit(st, (rect.right - st.get_width() - 8,
                             rect.y + 21))

    # merchant line + controls (reserved footer strip below the rows)
    if shop.message_t > 0.0 and shop.message:
        line = theme.font("digital", 13).render(
            f"{MERCHANT_NAME}: {shop.message}", True, theme.ICE_WHITE)
        screen.blit(line, (panel.centerx - line.get_width() // 2,
                           panel.bottom - 62))
    hint = theme.font("digital", 13).render(
        "1-6 buy · 7-9 forge · click rows · E / Esc close",
        True, (186, 194, 206))
    screen.blit(hint, (panel.centerx - hint.get_width() // 2,
                       panel.bottom - 34))