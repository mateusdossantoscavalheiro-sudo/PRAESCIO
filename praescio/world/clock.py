import pygame
from config import (
    NIGHT_DURATION_SECONDS, SECONDS_PER_HOUR,
    START_HOUR, END_HOUR,
)


class ShiftClock:
    def __init__(self):
        self.total_duration = NIGHT_DURATION_SECONDS
        self.elapsed_time = 0.0
        self.current_hour = START_HOUR
        self.victory = False
        self._text_cache_key = None
        self._text_cache_surf = None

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

    def draw(self, surface, font):
        """Draw the styled clock box (e.g. 01:00 AM) and shift progress bar."""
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
