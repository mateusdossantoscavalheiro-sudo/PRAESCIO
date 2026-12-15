import os
import secrets
import string
import pygame
from world.i18n import t


_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DEV_MODE_FILE = os.path.join(_PROJECT_ROOT, ".dev_mode")
_DEV_SESSION_FILE = os.path.join(_PROJECT_ROOT, "dev_session.txt")


def _generate_session_password(length: int = 10) -> str:
    """Generate a strong random password containing uppercase, lowercase, digits, and symbols."""
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%&*?-_=+"
    all_chars = upper + lower + digits + symbols

    chars = [
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(symbols),
    ]
    chars.extend(secrets.choice(all_chars) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


class DevAuthManager:
    """Manages session-password authentication and the bottom-left DevOptions overlay."""

    def __init__(self):
        self.active = False
        self.modal_open = False
        self.typed_text = ""
        self.error_msg = ""
        self._session_password = ""
        self._button_rects = []
        self._label_rect = pygame.Rect(0, 0, 0, 0)
        self._active_hover_area = pygame.Rect(0, 0, 0, 0)
        self._hover_open = False
        self._pinned_open = False
        self._font_small = None
        self._font_key = None
        self._font_modal = None
        self.generate_new_password()

    def _ensure_fonts(self):
        if self._font_small is None:
            self._font_small = pygame.font.SysFont("consolas", 13, bold=True)
            self._font_key = pygame.font.SysFont("consolas", 11, bold=True)
            self._font_modal = pygame.font.SysFont("consolas", 16, bold=True)

    def generate_new_password(self):
        self._session_password = _generate_session_password(10)
        if os.path.exists(_DEV_MODE_FILE):
            print(f"[DEV] Session password: {self._session_password}")
            try:
                with open(_DEV_SESSION_FILE, "w", encoding="utf-8") as f:
                    f.write(f"Current session password: {self._session_password}\n")
            except OSError:
                pass

    def disable(self):
        self.active = False
        self._hover_open = False
        self._pinned_open = False
        self.modal_open = False
        self.typed_text = ""
        self.error_msg = ""
        self.generate_new_password()

    def handle_event(self, event, mouse_pos, dev_actions=None) -> bool:
        """Process events for the password modal and DevOptions buttons.
        Returns True if the event was consumed.
        """
        if event.type == pygame.KEYDOWN:
            mods = pygame.key.get_mods()
            ctrl = bool(mods & pygame.KMOD_CTRL)
            shift = bool(mods & pygame.KMOD_SHIFT)
            if ctrl and shift and event.key == pygame.K_d:
                if not self.active:
                    self.modal_open = not self.modal_open
                    self.typed_text = ""
                    self.error_msg = ""
                    return True

            if self.modal_open:
                if event.key == pygame.K_ESCAPE:
                    self.modal_open = False
                    self.typed_text = ""
                    self.error_msg = ""
                    return True
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    if self.typed_text == self._session_password:
                        self.active = True
                        self.modal_open = False
                        self.typed_text = ""
                        self.error_msg = ""
                    else:
                        self.error_msg = t("dev.modal_erro")
                        self.typed_text = ""
                    return True
                if event.key == pygame.K_BACKSPACE:
                    self.typed_text = self.typed_text[:-1]
                    self.error_msg = ""
                    return True
                if event.unicode and len(event.unicode) == 1 and event.unicode.isprintable():
                    if len(self.typed_text) < 20:
                        self.typed_text += event.unicode
                        self.error_msg = ""
                    return True
                return True

        if self.modal_open:
            # Block all interactions with buttons/elements behind the modal
            if event.type in (
                pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                pygame.MOUSEMOTION, pygame.MOUSEWHEEL,
                pygame.KEYDOWN, pygame.KEYUP,
            ):
                return True

        if self.active and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._label_rect.inflate(14, 10).collidepoint(mouse_pos):
                self._pinned_open = not self._pinned_open
                return True
            if self._hover_open or self._pinned_open:
                for rect, callback in self._button_rects:
                    if rect.collidepoint(mouse_pos):
                        callback()
                        return True

        return False

    def draw(self, surface, mouse_pos, dev_actions=None):
        """Draw the DevOptions label in the bottom-left (with hover/click buttons) or the password modal."""
        self._ensure_fonts()
        w, h = surface.get_size()

        if self.modal_open:
            self._draw_modal(surface, w, h)
            return

        if not self.active:
            return

        # Small glowing label in the bottom-left corner
        label_text = "DevOptions"
        txt_surf = self._font_small.render(label_text, True, (110, 255, 175))
        label_rect = txt_surf.get_rect(topleft=(12, h - 26))
        self._label_rect = label_rect

        # Subtle glow backdrop behind the label
        glow = pygame.Surface((label_rect.width + 12, label_rect.height + 6), pygame.SRCALPHA)
        pygame.draw.rect(glow, (40, 220, 130, 55), glow.get_rect(), border_radius=5)
        pygame.draw.rect(glow, (110, 255, 175, 140), glow.get_rect(), width=1, border_radius=5)
        surface.blit(glow, (label_rect.x - 6, label_rect.y - 3))
        surface.blit(txt_surf, label_rect)

        # Check hover or click-pinned state on the label / expanded bar
        hover_label = label_rect.inflate(14, 10).collidepoint(mouse_pos)
        hover_bar = (self._hover_open or self._pinned_open) and self._active_hover_area.collidepoint(mouse_pos)
        self._hover_open = hover_label or hover_bar
        show_bar = self._hover_open or self._pinned_open

        self._button_rects = []
        if show_bar:
            buttons = list(dev_actions) if dev_actions else []
            buttons.append((None, t("dev.btn_desativar"), self.disable, (150, 45, 55)))

            bx = 12
            by = label_rect.y - 34
            btn_height = 26
            spacing = 6
            total_w = 0
            render_items = []

            for item in buttons:
                key_icon = item[0]
                label = item[1]
                cb = item[2]
                bg_color = item[3] if len(item) > 3 else (30, 58, 48)

                btn_surf = self._font_small.render(label, True, (235, 250, 240))
                icon_width = 0
                icon_surf = None
                if key_icon:
                    icon_surf = self._font_key.render(key_icon, True, (240, 255, 245))
                    icon_width = max(20, icon_surf.get_width() + 10) + 6

                bw = btn_surf.get_width() + icon_width + 14
                btn_rect = pygame.Rect(bx + total_w, by, bw, btn_height)
                render_items.append((btn_rect, icon_surf, icon_width, btn_surf, cb, bg_color))
                total_w += bw + spacing

            self._active_hover_area = pygame.Rect(bx - 4, by - 4, max(10, total_w), label_rect.bottom - by + 8)

            for btn_rect, icon_surf, icon_width, btn_surf, cb, bg_color in render_items:
                hovered = btn_rect.collidepoint(mouse_pos)
                final_color = tuple(min(255, c + 30) for c in bg_color) if hovered else bg_color
                pygame.draw.rect(surface, final_color, btn_rect, border_radius=4)
                pygame.draw.rect(surface, (110, 255, 175), btn_rect, width=1, border_radius=4)

                tx = btn_rect.x + 7
                if icon_surf is not None:
                    kw = icon_width - 6
                    key_rect = pygame.Rect(tx, btn_rect.y + 4, kw, btn_height - 8)
                    pygame.draw.rect(surface, (18, 28, 24), key_rect, border_radius=3)
                    pygame.draw.rect(surface, (140, 235, 185), key_rect, width=1, border_radius=3)
                    surface.blit(icon_surf, icon_surf.get_rect(center=key_rect.center))
                    tx += kw + 6

                surface.blit(btn_surf, (tx, btn_rect.y + 5))
                self._button_rects.append((btn_rect, cb))

    def _draw_modal(self, surface, w, h):
        overlay = pygame.Surface((w, h), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 165))
        surface.blit(overlay, (0, 0))

        mw, mh = 360, 140
        mx, my = (w - mw) // 2, (h - mh) // 2
        box = pygame.Rect(mx, my, mw, mh)
        pygame.draw.rect(surface, (20, 26, 32), box, border_radius=8)
        pygame.draw.rect(surface, (110, 255, 175), box, width=2, border_radius=8)

        title = self._font_modal.render(t("dev.modal_titulo"), True, (225, 245, 235))
        surface.blit(title, (mx + 20, my + 16))

        field = pygame.Rect(mx + 20, my + 52, mw - 40, 34)
        pygame.draw.rect(surface, (12, 16, 20), field, border_radius=5)
        pygame.draw.rect(surface, (90, 180, 135), field, width=1, border_radius=5)

        mask = "*" * len(self.typed_text)
        input_surf = self._font_modal.render(
            mask or t("dev.modal_placeholder"),
            True,
            (240, 245, 240) if mask else (110, 125, 120),
        )
        surface.blit(input_surf, (field.x + 10, field.y + 8))

        if self.error_msg:
            err_surf = self._font_small.render(self.error_msg, True, (255, 110, 110))
            surface.blit(err_surf, (mx + 20, my + 98))
        else:
            hint_surf = self._font_small.render(t("dev.modal_dica"), True, (150, 170, 165))
            surface.blit(hint_surf, (mx + 20, my + 98))
