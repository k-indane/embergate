"""Typed event seam (Embergate "Ember & Flame" addendum).

One small dispatcher on Game: the hook points that already exist in
the codebase fire named events, and systems subscribe with small
handler functions. Crafted flames subscribe through the catalog in
systems/flames.py — flame behavior is data plus handlers, never an
if-chain scattered across modules.

The bus is deliberately dumb: subscribe with an owner tag, fire with
payload kwargs, detach a whole owner group at once (a run reset
unsubscribes every crafted flame in one pass). Firing an event with
no subscribers is a cheap no-op; presentation-only listeners must
never touch game.rng.
"""

# --- the seam's named events ---------------------------------------------
DASH_START = "dash_start"        # Player.try_dodge succeeded
DODGE_END = "dodge_end"          # dodge finished (natural end or cancel)
HIT_LANDED = "hit_landed"        # combat.hit_enemy applied a hit
PERFECT_DODGE = "perfect_dodge"  # combat.damage_player dodge-i-frame eat
ROOM_START = "room_start"        # Game._load_room finished building a room
FLAME_CRAFTED = "flame_crafted"  # a flame was forged at a supply post

EVENT_NAMES = (DASH_START, DODGE_END, HIT_LANDED, PERFECT_DODGE,
               ROOM_START, FLAME_CRAFTED)


class EventBus:
    """Owner-tagged pub/sub. Handlers are called as handler(**payload)."""

    def __init__(self):
        self._subs = {}  # event name -> list of (owner, handler)

    def subscribe(self, event, owner, handler):
        """Register handler for event; owner tags the subscription so a
        whole group can be detached later. Unknown event names raise —
        the seam is typed on purpose."""
        if event not in EVENT_NAMES:
            raise ValueError(f"unknown event: {event!r}")
        self._subs.setdefault(event, []).append((owner, handler))

    def unsubscribe_owner(self, owner):
        """Drop every subscription registered under `owner`."""
        for subs in self._subs.values():
            subs[:] = [s for s in subs if s[0] != owner]

    def fire(self, event, **payload):
        """Call every subscriber of `event`. Unknown events are no-ops."""
        if event not in EVENT_NAMES:
            return
        for _, handler in list(self._subs.get(event, ())):
            handler(**payload)