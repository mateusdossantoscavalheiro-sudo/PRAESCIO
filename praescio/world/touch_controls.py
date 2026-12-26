import math
import pygame
from config import IS_WEB


class TouchControls:
    """Isolated virtual touch controller for mobile / pygbag web builds.
    Remains completely hidden on desktop until a touch event is detected.
    """

    def __init__(self, enabled=None):
        self.enabled = bool(IS_WEB) if enabled is None else bool(enabled)
        self._joy_finger = None
        self._joy_origin = (110, 480)
        self._joy_pos = (110, 480)
        self.joy_radius = 56
        self.move_x = 0.0
        self.move_y = 0.0
        self.sprinting = False
        self._sprint_finger = None
        self._font = None

    def _get_font(self):
        if self._font is None:
            self._font = pygame.font.SysFont("Arial", 16, bold=True)
        return self._font

    def _button_rects(self, sw, sh):
        btn_sz = 54
        gap = 12
        rx = sw - btn_sz - 20
        by = sh - btn_sz - 28
        return {
            "E": pygame.Rect(rx, by - btn_sz - gap, btn_sz, btn_sz),
            "F": pygame.Rect(rx - btn_sz - gap, by, btn_sz, btn_sz),
            "M": pygame.Rect(rx - (btn_sz + gap) * 2, by, btn_sz, btn_sz),
            "SHIFT": pygame.Rect(rx, by, btn_sz, btn_sz),
        }

    def handle_event(self, event, screen_size):
        """Process touch events and return a list of synthetic action keys triggered."""
        triggered = []
        sw, sh = screen_size
        btns = self._button_rects(sw, sh)

        if event.type == pygame.FINGERDOWN:
            self.enabled = True
            fx = int(event.x * sw)
            fy = int(event.y * sh)
            for name, rect in btns.items():
                if rect.collidepoint(fx, fy):
                    if name == "SHIFT":
                        self.sprinting = True
                        self._sprint_finger = event.finger_id
                    else:
                        triggered.append(name)
                    return triggered
            if fx < sw * 0.45 and self._joy_finger is None:
                self._joy_finger = event.finger_id
                self._joy_origin = (fx, fy)
                self._joy_pos = (fx, fy)
                self.move_x = 0.0
                self.move_y = 0.0

        elif event.type == pygame.FINGERMOTION:
            fx = int(event.x * sw)
            fy = int(event.y * sh)
            if event.finger_id == self._joy_finger:
                dx = fx - self._joy_origin[0]
                dy = fy - self._joy_origin[1]
                dist = math.hypot(dx, dy)
                if dist > self.joy_radius:
                    dx = dx / dist * self.joy_radius
                    dy = dy / dist * self.joy_radius
                self._joy_pos = (int(self._joy_origin[0] + dx), int(self._joy_origin[1] + dy))
                if dist > 8:
                    self.move_x = dx / self.joy_radius
                    self.move_y = dy / self.joy_radius
                else:
                    self.move_x = 0.0
                    self.move_y = 0.0

        elif event.type == pygame.FINGERUP:
            if event.finger_id == self._joy_finger:
                self._joy_finger = None
                self.move_x = 0.0
                self.move_y = 0.0
            if event.finger_id == self._sprint_finger:
                self._sprint_finger = None
                self.sprinting = False

        return triggered

    def draw(self, surface):
        if not self.enabled:
            return
        sw, sh = surface.get_size()
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)

        # Left movement joystick
        ox, oy = self._joy_origin if self._joy_finger is not None else (96, sh - 108)
        px, py = self._joy_pos if self._joy_finger is not None else (ox, oy)
        pygame.draw.circle(overlay, (25, 32, 42, 110), (ox, oy), self.joy_radius)
        pygame.draw.circle(overlay, (170, 195, 220, 140), (ox, oy), self.joy_radius, width=2)
        pygame.draw.circle(overlay, (215, 230, 245, 160), (px, py), 22)

        # Right action buttons
        font = self._get_font()
        for name, rect in self._button_rects(sw, sh).items():
            active = (name == "SHIFT" and self.sprinting)
            fill = (90, 175, 235, 155) if active else (25, 32, 42, 120)
            pygame.draw.rect(overlay, fill, rect, border_radius=12)
            pygame.draw.rect(overlay, (180, 200, 220, 155), rect, width=2, border_radius=12)
            lbl = font.render("RUN" if name == "SHIFT" else name, True, (240, 245, 250))
            overlay.blit(lbl, lbl.get_rect(center=rect.center))

        surface.blit(overlay, (0, 0))
