"""The final-room cutscene: the Emberwright's intro (room 20).

Walking into the last hall, the doors seal, the lights go out, and the
smith who forged every gate in the run speaks — and for the first time
in the run, the runner answers. The script is fixed (no RNG): six
beats of dialogue over a darkened hall with the anvil's glow rising,
then the hammer strike, then the name card, then the fight. The wave
plan carries no orders — the Emberwright himself is spawned by the
Game the moment the cutscene ends (core._spawn_final_boss).

Timing contract (config): dark -> beats -> strike -> reveal -> done.
Skippable with E / Space / Enter / Esc (documented on-screen). The
simulation is frozen while the cutscene runs (core.step ticks only
the cutscene, fx, and camera), so beat timing is exact and frames are
reproducible.

The runner's lines are a designed beat: a protagonist who never
speaks gives the final boss his answer once — terse, matching the
game's register. Everything else is presentation: letterbox bars,
caption plates, the anvil glow, the strike flash.
"""

import pygame

from .. import audio, config, theme

# (speaker, line, seconds). Fixed script — the cutscene is dialogue,
# not decoration: every beat is an acceptance criterion.
BEATS = (
    ("EMBERWRIGHT", "So. The little hand that unmade my gates.", 3.2),
    ("RUNNER", "You built these halls.", 2.4),
    ("EMBERWRIGHT",
     "I forged every door you walked through. Twenty rooms of fire "
     "and stubbornness — and you unwrote them with a repeater and nerve.",
     4.6),
    ("RUNNER", "Doors are meant to open.", 2.4),
    ("EMBERWRIGHT",
     "Yes. That is what I love about them. And you, runner — you are "
     "my last gate. Walk through me, if you can.", 4.6),
    ("EMBERWRIGHT", "The anvil does not ask the metal. STAND.", 2.4),
)

SPEAKER_COLORS = {
    "EMBERWRIGHT": config.EMBERWRIGHT_CORE_COLOR,
    "RUNNER": theme.ICE_WHITE,
}

_PHASE_DARK = "dark"
_PHASE_BEATS = "beats"
_PHASE_STRIKE = "strike"
_PHASE_REVEAL = "reveal"

_LETTERBOX = 54          # bar height, px
_WRAP = 62               # caption wrap width, chars


def _wrap(text, width=_WRAP):
    """Greedy word wrap for the caption plate."""
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = w if not cur else cur + " " + w
        if len(cand) <= width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class Cutscene:
    """One final-room intro. `done` flips when the reveal ends (or on
    skip); the Game then spawns the Emberwright and resumes the sim."""

    def __init__(self, game):
        self.game = game
        self.done = False
        self.phase = _PHASE_DARK
        self.t = 0.0            # seconds within the current phase
        self.total = 0.0        # seconds across the whole cutscene
        self.beat_i = -1        # index into BEATS (-1 during dark)
        self.beat_line = ""
        self.beat_speaker = ""
        self.phase_len_beat = 3.0
        self._veil = 0.0        # 0..1 darkness ramp
        audio.play("door")      # the hall seals

    # --- timing ----------------------------------------------------------------

    def update(self, game, dt):
        if self.done:
            return
        self.t += dt
        self.total += dt
        if self.phase == _PHASE_DARK:
            self._veil = min(1.0, self._veil + dt / 0.8)
            if self.t >= self._phase_len():
                self._enter_beats()
        elif self.phase == _PHASE_BEATS:
            if self.t >= self._phase_len():
                self._advance_beat()
        elif self.phase == _PHASE_STRIKE:
            if self.t >= self._phase_len():
                self._enter_reveal()
        elif self.phase == _PHASE_REVEAL:
            if self.t >= self._phase_len():
                self.done = True

    def _enter_beats(self):
        self.phase = _PHASE_BEATS
        self.t = 0.0
        self._advance_beat()

    def _advance_beat(self):
        self.beat_i += 1
        if self.beat_i >= len(BEATS):
            self._enter_strike()
            return
        speaker, line, secs = BEATS[self.beat_i]
        self.beat_speaker = speaker
        self.beat_line = line
        self.phase_len_beat = secs
        self.t = 0.0
        # the forge answers his voice: the anvil glow rises with the
        # later beats (something is coming)
        if self.beat_i >= 3:
            self.game.fx.burst(self.game.arena.center,
                               config.EMBERWRIGHT_CORE_COLOR, 6,
                               life=0.5)

    def _enter_strike(self):
        self.phase = _PHASE_STRIKE
        self.t = 0.0
        self.beat_line = ""
        c = self.game.arena.center
        self.game.add_shake(9.0, 0.45)
        self.game.fx.burst(c, config.EMBERWRIGHT_CORE_COLOR, 22,
                           life=0.5)
        self.game.fx.ring(c, 90.0, config.EMBERWRIGHT_COLOR, life=0.4)
        audio.play("charge_thud")
        audio.play("phase_break")

    def _enter_reveal(self):
        self.phase = _PHASE_REVEAL
        self.t = 0.0

    def _phase_len(self):
        if self.phase == _PHASE_BEATS:
            return getattr(self, "phase_len_beat", 3.0)
        return {
            _PHASE_DARK: config.CUTSCENE_DARK_TIME,
            _PHASE_STRIKE: config.CUTSCENE_STRIKE_TIME,
            _PHASE_REVEAL: config.CUTSCENE_REVEAL_TIME,
        }[self.phase]

    def skip(self):
        """E / Space / Enter / Esc: jump straight to the fight."""
        self.done = True

    # --- presentation ----------------------------------------------------------

    def render(self, game, screen):
        """Letterbox + veil + anvil glow + caption plate + name card.
        Drawn over the live room (the sim is frozen underneath)."""
        w, h = config.WINDOW_WIDTH, config.WINDOW_HEIGHT
        cx, cy = int(game.arena.center[0]), int(game.arena.center[1])
        t = self.total

        # the hall darkens; the anvil's glow rises in the centre
        if self._veil > 0.0:
            veil = pygame.Surface((w, h), pygame.SRCALPHA)
            veil.fill((2, 3, 6, int(150 * self._veil)))
            screen.blit(veil, (0, 0))
        if self.phase in (_PHASE_DARK, _PHASE_BEATS, _PHASE_STRIKE):
            k = 0.6 + 0.4 * ((t * 2.2) % 1.0)
            beat_glow = 1.0 + (0.6 if self.beat_i >= 3 else 0.0)
            theme.glow(screen, (cx, cy), int(26 * beat_glow),
                       config.EMBERWRIGHT_CORE_COLOR, rings=3,
                       step=int(9 * k))
            pygame.draw.circle(screen,
                               theme.dim(config.EMBERWRIGHT_COLOR, 0.5),
                               (cx, cy), int(14 * beat_glow), 2)
        # the strike: a white-gold flash over the hall
        if self.phase == _PHASE_STRIKE:
            prog = self.t / max(1e-6, config.CUTSCENE_STRIKE_TIME)
            alpha = int(200 * max(0.0, 1.0 - prog * 1.6))
            if alpha > 0:
                flash = pygame.Surface((w, h), pygame.SRCALPHA)
                flash.fill((255, 236, 200, alpha))
                screen.blit(flash, (0, 0))

        # letterbox bars with a thin forge-gold trim
        for by in (0, h - _LETTERBOX):
            pygame.draw.rect(screen, (2, 3, 5), (0, by, w, _LETTERBOX))
        trim_y = _LETTERBOX - 1
        pygame.draw.line(screen, theme.dim(config.EMBERWRIGHT_COLOR, 0.6),
                         (0, trim_y), (w, trim_y), 1)
        pygame.draw.line(screen, theme.dim(config.EMBERWRIGHT_COLOR, 0.6),
                         (0, h - _LETTERBOX), (w, h - _LETTERBOX), 1)

        # caption plate (speaker tag + wrapped line)
        if self.phase == _PHASE_BEATS and self.beat_line:
            self._draw_caption(screen, w, h)

        # the name card
        if self.phase == _PHASE_REVEAL:
            self._draw_name_card(screen, w, h)

        # skip hint
        hint = theme.font("digital", 13).render(
            "E / SPACE — skip", True, (150, 158, 170))
        screen.blit(hint, (w - hint.get_width() - 14,
                           h - _LETTERBOX - hint.get_height() - 8))

    def _draw_caption(self, screen, w, h):
        col = SPEAKER_COLORS.get(self.beat_speaker, theme.ICE_WHITE)
        tag = theme.font("industrial", 15).render(self.beat_speaker,
                                                  True, col)
        body = theme.font("digital", 15)
        lines = _wrap(self.beat_line)
        surfs = [body.render(ln, True, theme.ICE_WHITE) for ln in lines]
        bw = max(tag.get_width(),
                 max(s.get_width() for s in surfs)) + 28
        bh = tag.get_height() + sum(s.get_height() for s in surfs) + 18
        x = w // 2 - bw // 2
        y = h - _LETTERBOX - bh - 26
        plate = pygame.Surface((bw, bh), pygame.SRCALPHA)
        pygame.draw.rect(plate, (6, 8, 12, 215), (0, 0, bw, bh),
                         border_radius=5)
        pygame.draw.rect(plate, col + (200,), (0, 0, bw, bh), 1,
                         border_radius=5)
        plate.blit(tag, (14, 8))
        yy = 8 + tag.get_height() + 4
        for s in surfs:
            plate.blit(s, (14, yy))
            yy += s.get_height() + 2
        screen.blit(plate, (x, y))

    def _draw_name_card(self, screen, w, h):
        prog = self.t / max(1e-6, config.CUTSCENE_REVEAL_TIME)
        alpha = min(1.0, prog * 3.0)
        title = theme.neon_text("industrial", 40, "THE EMBERWRIGHT",
                                theme.ICE_WHITE,
                                glow=config.EMBERWRIGHT_COLOR)
        sub = theme.font("digital", 16).render(
            "Smith of the Last Gate — keeper of every door you broke",
            True, (214, 222, 232))
        y = h // 2 - title.get_height()
        if alpha < 1.0:
            tmp = title.copy()
            tmp.set_alpha(int(255 * alpha))
            screen.blit(tmp, (w // 2 - title.get_width() // 2, y))
            tmp2 = sub.copy()
            tmp2.set_alpha(int(255 * alpha))
            screen.blit(tmp2, (w // 2 - sub.get_width() // 2,
                               y + title.get_height() + 10))
        else:
            screen.blit(title, (w // 2 - title.get_width() // 2, y))
            screen.blit(sub, (w // 2 - sub.get_width() // 2,
                              y + title.get_height() + 10))