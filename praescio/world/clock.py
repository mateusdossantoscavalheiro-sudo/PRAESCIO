import os
import pygame
from config import (
    NIGHT_DURATION_SECONDS, SECONDS_PER_HOUR,
    START_HOUR, END_HOUR,
)

_HUD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "hud")
# Normalized inner areas relative to trimmed relogio_moldura.png (1890x568)
CLOCK_VISOR_NORM = (0.0593, 0.1813, 0.8815, 0.5352)
CLOCK_BAR_NORM = (0.0593, 0.8046, 0.8815, 0.0599)
CLOCK_BASE_W = 228
CLOCK_BASE_H = 68


class ShiftClock:
    def __init__(self):
        self.total_duration = NIGHT_DURATION_SECONDS
        self.elapsed_time = 0.0
        self.current_hour = START_HOUR
        self.victory = False
        self._text_cache_key = None
        self._text_cache_surf = None

        # Layered pixel-art HUD sprites (loaded once on init)
        self._sprites_loaded = False
        self._frame_surf = None
        self._visor_surf = None
        self._bar_fill_surf = None
        self._visor_rect = (0, 0, 1, 1)
        self._bar_rect = (0, 0, 1, 1)
        self._clock_size = (CLOCK_BASE_W, CLOCK_BASE_H)
        self._digital_font = None
        self._init_sprites()

    def _init_sprites(self):
        """Load and resize the 3 clock sprites once using convert_alpha()."""
        try:
            moldura_path = os.path.join(_HUD_DIR, "relogio_moldura.png")
            visor_path = os.path.join(_HUD_DIR, "relogio_visor.png")
            fill_path = os.path.join(_HUD_DIR, "relogio_barra_fill.png")
            if not (os.path.exists(moldura_path) and os.path.exists(visor_path) and os.path.exists(fill_path)):
                return

            has_display = pygame.display.get_surface() is not None
            raw_m = pygame.image.load(moldura_path)
            raw_v = pygame.image.load(visor_path)
            raw_f = pygame.image.load(fill_path)
            if has_display:
                raw_m = raw_m.convert_alpha()
                raw_v = raw_v.convert_alpha()
                raw_f = raw_f.convert_alpha()

            cw, ch = self._clock_size
            vx = int(cw * CLOCK_VISOR_NORM[0]) - 1
            vy = int(ch * CLOCK_VISOR_NORM[1]) - 1
            vw = int(cw * CLOCK_VISOR_NORM[2]) + 2
            vh = int(ch * CLOCK_VISOR_NORM[3]) + 2
            bx = int(cw * CLOCK_BAR_NORM[0]) - 1
            by = int(ch * CLOCK_BAR_NORM[1]) - 1
            bw = int(cw * CLOCK_BAR_NORM[2]) + 2
            bh = max(3, int(ch * CLOCK_BAR_NORM[3]) + 2)

            self._frame_surf = pygame.transform.smoothscale(raw_m, (cw, ch))
            self._visor_surf = pygame.transform.smoothscale(raw_v, (vw, vh))
            self._bar_fill_surf = pygame.transform.smoothscale(raw_f, (bw, bh))
            self._frame_surf.set_alpha(195)
            self._visor_surf.set_alpha(180)
            self._bar_fill_surf.set_alpha(205)
            self._visor_rect = (vx, vy, vw, vh)
            self._bar_rect = (bx, by, bw, bh)
            self._digital_font = pygame.font.SysFont("Consolas", 22, bold=True)
            self._sprites_loaded = True
        except Exception:
            self._sprites_loaded = False

    def update(self, dt):
        """Advance the shift clock. Returns the new hour when it ticks (1, 2, 3...),
        or 'VICTORY' when reaching 06:00 AM.
        """
        if self.victory:
            return None

        self.elapsed_time += dt
        new_hour = min(END_HOUR, int(self.elapsed_time / SECONDS_PER_HOUR))

        if new_hour > self.current_hour:
            self.current_hour = new_hour
            if self.current_hour >= END_HOUR:
                self.victory = True
                return "VICTORY"
            return self.current_hour

        return None

    def draw(self, surface, font, chasing=False):
        """Draw the 3-layer industrial CRT digital clock (falls back to rect box if missing)."""
        if not self._sprites_loaded:
            self._init_sprites()

        if self._sprites_loaded:
            cw, ch = self._clock_size
            x = surface.get_width() - cw - 18
            y = 14
            vx, vy, vw, vh = self._visor_rect
            bx, by, bw, bh = self._bar_rect

            # Layer 1: CRT/LED visor background
            surface.blit(self._visor_surf, (x + vx, y + vy))

            # Layer 2: Clipped progress bar fill (progress within current hour)
            hour_progress = (self.elapsed_time % SECONDS_PER_HOUR) / max(1.0, SECONDS_PER_HOUR)
            if self.victory:
                hour_progress = 1.0
            pct = max(0.0, min(1.0, hour_progress))
            visible_w = int(bw * pct)
            if visible_w > 0:
                surface.blit(self._bar_fill_surf, (x + bx, y + by), area=pygame.Rect(0, 0, visible_w, bh))

            # Layer 3: Dynamic phosphor green time text (colon blinks every 500 ms)
            ticks = pygame.time.get_ticks()
            colon = ":" if (ticks // 500) % 2 == 0 else " "
            hh = f"0{self.current_hour}" if self.current_hour < 10 else f"{self.current_hour}"
            hour_str = f"{hh}{colon}00 AM"

            if self.victory:
                text_color = (120, 255, 140)
            elif chasing:
                text_color = (255, 85, 75) if (ticks // 180) % 2 == 0 else (210, 55, 50)
            elif self.current_hour >= 5:
                text_color = (255, 195, 80) if (ticks // 350) % 2 == 0 else (235, 145, 55)
            else:
                text_color = (120, 255, 140)

            d_font = self._digital_font or font
            txt_surf = d_font.render(hour_str, True, text_color)
            tx = x + vx + (vw - txt_surf.get_width()) // 2
            ty = y + vy + (vh - txt_surf.get_height()) // 2
            surface.blit(txt_surf, (tx, ty))

            # Layer 4: Industrial metal frame on top
            surface.blit(self._frame_surf, (x, y))
            return

        # Fallback simple box
        box_w = 130
        box_h = 38
        x = surface.get_width() - box_w - 20
        y = 15

        panel_rect = pygame.Rect(x, y, box_w, box_h)
        pygame.draw.rect(surface, (20, 22, 28), panel_rect, border_radius=6)
        pygame.draw.rect(surface, (50, 55, 68), panel_rect, width=2, border_radius=6)

        cache_key = (self.current_hour, self.victory)
        if cache_key != self._text_cache_key:
            hour_str = f"0{self.current_hour}:00 AM" if self.current_hour < 10 else f"{self.current_hour}:00 AM"
            text_color = (80, 220, 120) if self.victory else (240, 240, 245)
            self._text_cache_surf = font.render(hour_str, True, text_color)
            self._text_cache_key = cache_key

        rendered_txt = self._text_cache_surf
        surface.blit(rendered_txt, (x + (box_w - rendered_txt.get_width()) // 2, y + 6))

        progress = min(1.0, self.elapsed_time / self.total_duration)
        bar_w = box_w - 20
        bar_color = (80, 220, 120) if self.victory else (60, 170, 100)
        pygame.draw.rect(surface, (40, 45, 55), (x + 10, y + 27, bar_w, 4), border_radius=2)
        pygame.draw.rect(surface, bar_color, (x + 10, y + 27, int(bar_w * progress), 4), border_radius=2)
