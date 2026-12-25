import math
import os
import random
import pygame
from config import (
    SCREEN_WIDTH, SCREEN_HEIGHT, TILE_SIZE, MAX_INVENTORY_SLOTS,
    SLOT_WIDTH, SLOT_HEIGHT, SLOT_SPACING,
    COLOR_SLOT_BG, COLOR_SLOT_BORDER, COLOR_SLOT_ACTIVE,
    MASK_FILTER_DURATION, SUFFOCATION_TIME_NO_MASK,
    INTERACTION_DISTANCE,
)
from world.interactables import (
    Generator, SurveillanceCamera, VentilationDuct,
    Locker, Door, SecurityTerminal,
)
from world.sprites import SpriteManager
from world.i18n import t

_HUD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "hud")
# Normalized inner window for both barra_filtro_moldura.png & barra_stamina_moldura.png
# (offset_x, offset_y, width, height) relative to the trimmed frame dimensions (1860x361)
HUD_BAR_INNER_NORM = (0.0527, 0.2438, 0.9005, 0.5152)
HUD_BAR_BASE_W = 240
HUD_BAR_BASE_H = 47


class UIManager:
    def __init__(self):
        self.font_popup = pygame.font.SysFont("Arial", 18, bold=True)
        self.font_slot = pygame.font.SysFont("Arial", 12, bold=True)
        self.font_menu = pygame.font.SysFont("Arial", 13, bold=True)
        self.font_f3 = pygame.font.SysFont("Consolas", 11, bold=True)
        self.font_f3_title = pygame.font.SysFont("Consolas", 12, bold=True)
        self.font_cctv = pygame.font.SysFont("Arial", 22, bold=True)
        self.font_victory = pygame.font.SysFont("Arial", 36, bold=True)

        self._text_cache = {}
        self.screen_w = SCREEN_WIDTH
        self.screen_h = SCREEN_HEIGHT

        # Base Minimap + Scaled Heatmap cache (refreshed at 10 Hz for zero FPS cost)
        self._minimap_map_id = None
        self._minimap_base_tiny = None
        self._minimap_scaled = None
        self._minimap_scale = 4
        self._minimap_next_refresh = 0.0

        # Reusable translucent panels for F3/F2 overlays
        self._alpha_panel_cache = {}
        self._mental_scaled_cache = None
        self._mental_next_refresh = 0

        self.gas_surf = None
        self.visor_surf = None
        self.black_fade_surf = None
        self._cctv_static_frames = []

        # Layered pixel-art HUD bar sprites (loaded/scaled once per resolution)
        self._hud_bar_size = (HUD_BAR_BASE_W, HUD_BAR_BASE_H)
        self._hud_bar_inner = (0, 0, 1, 1)
        self._stamina_frame_surf = None
        self._stamina_fill_surf = None
        self._filter_frame_surf = None
        self._filter_fill_surf = None
        self._bar_alert_surf = None
        self._slot_size = SLOT_WIDTH
        self._slot_active_surf = None
        self._slot_inactive_surf = None
        self._radar_frame_size = 168
        self._radar_frame_surf = None

        self.update_resolution(SCREEN_WIDTH, SCREEN_HEIGHT)

    def _load_hud_bar_sprites(self, scale=1.0):
        """Load and resize the layered pixel-art HUD bar sprites once (never inside game loop)."""
        bw = max(120, round(HUD_BAR_BASE_W * scale))
        bh = max(24, round(HUD_BAR_BASE_H * scale))
        ox = int(bw * HUD_BAR_INNER_NORM[0]) - 1
        oy = int(bh * HUD_BAR_INNER_NORM[1]) - 1
        iw = int(bw * HUD_BAR_INNER_NORM[2]) + 2
        ih = int(bh * HUD_BAR_INNER_NORM[3]) + 2
        self._hud_bar_size = (bw, bh)
        self._hud_bar_inner = (ox, oy, iw, ih)
        self._bar_alert_surf = pygame.Surface((iw, ih), pygame.SRCALPHA)

        has_display = pygame.display.get_surface() is not None

        def _load(fname, target_size):
            path = os.path.join(_HUD_DIR, fname)
            if not os.path.exists(path):
                return None
            img = pygame.image.load(path)
            if has_display:
                img = img.convert_alpha()
            return pygame.transform.smoothscale(img, target_size)

        self._stamina_frame_surf = _load("barra_stamina_moldura.png", (bw, bh))
        self._stamina_fill_surf = _load("barra_stamina_fill.png", (iw, ih))
        self._filter_frame_surf = _load("barra_filtro_moldura.png", (bw, bh))
        self._filter_fill_surf = _load("barra_filtro_fill.png", (iw, ih))
        for _s, _a in (
            (self._stamina_frame_surf, 195),
            (self._stamina_fill_surf, 190),
            (self._filter_frame_surf, 195),
            (self._filter_fill_surf, 190),
        ):
            if _s is not None:
                _s.set_alpha(_a)

        slot_sz = max(54, round(62 * scale))
        self._slot_size = slot_sz
        self._slot_active_surf = _load("slot_ativo.png", (slot_sz, slot_sz))
        self._slot_inactive_surf = _load("slot_inativo.png", (slot_sz, slot_sz))
        if self._slot_active_surf is not None:
            self._slot_active_surf.set_alpha(215)
        if self._slot_inactive_surf is not None:
            self._slot_inactive_surf.set_alpha(175)

        radar_sz = max(144, round(168 * scale))
        self._radar_frame_size = radar_sz
        self._radar_frame_surf = _load("radar_moldura.png", (radar_sz, radar_sz))
        if self._radar_frame_surf is not None:
            self._radar_frame_surf.set_alpha(185)

    def _load_mask_visor_sprite(self, width, height):
        """Load mascara_gas.png scaled to screen size with low opacity for visibility."""
        path = os.path.join(_HUD_DIR, "mascara_gas.png")
        if os.path.exists(path):
            try:
                img = pygame.image.load(path)
                if pygame.display.get_surface() is not None:
                    img = img.convert_alpha()
                scaled = pygame.transform.smoothscale(img, (width, height))
                scaled.set_alpha(105)
                return scaled
            except Exception:
                pass
        return self._generate_tactical_mask_visor(width, height)

    def _draw_layered_bar(self, surface, x, y, pct, frame_surf, fill_surf, alert_rgba=None):
        """Draw a 2-layer clipped pixel-art HUD bar with optional <25% blinking alert."""
        pct = max(0.0, min(1.0, pct))
        ox, oy, iw, ih = self._hud_bar_inner
        visible_w = int(iw * pct)

        if visible_w > 0 and fill_surf is not None:
            surface.blit(fill_surf, (x + ox, y + oy), area=pygame.Rect(0, 0, visible_w, ih))
            if alert_rgba is not None and pct < 0.25 and (pygame.time.get_ticks() // 250) % 2 == 0:
                self._bar_alert_surf.fill(alert_rgba)
                surface.blit(self._bar_alert_surf, (x + ox, y + oy), area=pygame.Rect(0, 0, visible_w, ih))

        if frame_surf is not None:
            surface.blit(frame_surf, (x, y))

    def update_resolution(self, width, height):
        """Recreate fullscreen surfaces and scale crisp native UI fonts for the resolution."""
        self.screen_w = width
        self.screen_h = height
        s = max(1.10, min(1.75, height / 540.0))
        self.font_popup = pygame.font.SysFont("Arial", round(18 * s), bold=True)
        self.font_slot = pygame.font.SysFont("Arial", round(14 * s), bold=True)
        self.font_menu = pygame.font.SysFont("Arial", round(13 * s), bold=True)
        self.font_f3 = pygame.font.SysFont("Consolas", round(11 * s), bold=True)
        self.font_f3_title = pygame.font.SysFont("Consolas", round(12 * s), bold=True)
        self.font_cctv = pygame.font.SysFont("Arial", round(22 * s), bold=True)
        self.font_victory = pygame.font.SysFont("Arial", round(36 * s), bold=True)
        self._text_cache.clear()

        self.gas_surf = pygame.Surface((width, height))
        if pygame.display.get_surface() is not None:
            self.gas_surf = self.gas_surf.convert()
        self.gas_surf.fill((40, 125, 45))

        self.visor_surf = self._load_mask_visor_sprite(width, height)
        self._load_hud_bar_sprites(scale=max(1.0, min(1.35, height / 720.0)))

        self.black_fade_surf = pygame.Surface((width, height))
        if pygame.display.get_surface() is not None:
            self.black_fade_surf = self.black_fade_surf.convert()
        self.black_fade_surf.fill((0, 0, 0))

        self._cctv_static_frames = self._generate_cctv_static_frames(width, height)

    def _ensure_resolution(self, surface):
        sw, sh = surface.get_size()
        if sw != self.screen_w or sh != self.screen_h:
            self.update_resolution(sw, sh)
        return sw, sh

    def clear_shift_caches(self):
        """Called during loading screens to free memory and warm up the next shift."""
        self._text_cache.clear()
        self._minimap_map_id = None
        self._minimap_base_tiny = None
        self._minimap_scaled = None
        self._mental_scaled_cache = None

    def _generate_tactical_mask_visor(self, width, height):
        surf = pygame.Surface((width, height), pygame.SRCALPHA)
        surf.fill((12, 16, 15, 115))

        visor_rect = pygame.Rect(58, 38, width - 116, height - 96)
        pygame.draw.rect(surf, (0, 0, 0, 0), visor_rect, border_radius=95)

        glass = pygame.Surface((visor_rect.width, visor_rect.height), pygame.SRCALPHA)
        pygame.draw.rect(glass, (30, 65, 50, 14), (0, 0, visor_rect.width, visor_rect.height), border_radius=95)
        pygame.draw.polygon(glass, (180, 230, 210, 10), [(70, 0), (145, 0), (45, visor_rect.height), (0, visor_rect.height)])
        surf.blit(glass, visor_rect.topleft)

        pygame.draw.rect(surf, (28, 36, 34, 125), visor_rect, width=10, border_radius=95)
        pygame.draw.rect(surf, (65, 85, 78, 95), visor_rect.inflate(-14, -14), width=2, border_radius=88)

        cx = width // 2
        by = height
        pygame.draw.polygon(surf, (16, 20, 19, 105), [
            (cx - 85, by), (cx - 32, by - 68), (cx, by - 78), (cx + 32, by - 68), (cx + 85, by)
        ])
        pygame.draw.lines(surf, (60, 76, 72, 95), False, [
            (cx - 82, by), (cx - 32, by - 68), (cx, by - 78), (cx + 32, by - 68), (cx + 82, by)
        ], width=3)

        pygame.draw.circle(surf, (20, 26, 24, 115), (36, by - 26), 54)
        pygame.draw.circle(surf, (58, 72, 68, 100), (36, by - 26), 54, width=3)
        pygame.draw.circle(surf, (20, 26, 24, 115), (width - 36, by - 26), 54)
        pygame.draw.circle(surf, (58, 72, 68, 100), (width - 36, by - 26), 54, width=3)

        if pygame.display.get_surface() is not None:
            surf = surf.convert_alpha()
        return surf

    def _generate_cctv_static_frames(self, width, height):
        frames = []
        bw, bh = 160, 120
        rng = random.Random(1337)
        has_display = pygame.display.get_surface() is not None
        for idx_f in range(5):
            buf = bytearray(bw * bh * 3)
            interference_band = (idx_f * 23) % bh
            pos = 0
            for y in range(bh):
                scanline = 0.55 if (y % 2 == 1) else 1.0
                in_band = abs(y - interference_band) <= 3
                for _ in range(bw):
                    base = rng.randint(145, 245) if in_band else rng.randint(25, 210)
                    v = int(base * scanline)
                    buf[pos] = int(v * 0.88)
                    buf[pos + 1] = min(255, int(v * 1.02))
                    buf[pos + 2] = int(v * 0.92)
                    pos += 3
            tiny_surf = pygame.image.frombuffer(bytes(buf), (bw, bh), "RGB")
            full_surf = pygame.transform.scale(tiny_surf, (width, height))
            if has_display:
                full_surf = full_surf.convert()
            frames.append(full_surf)
        return frames

    def _txt(self, font, text, color):
        """Lightweight text surface cache to avoid repeated font.render() at 60 FPS."""
        key = (id(font), text, color)
        surf = self._text_cache.get(key)
        if surf is None:
            if len(self._text_cache) >= 384:
                self._text_cache.clear()
            surf = font.render(text, True, color)
            self._text_cache[key] = surf
        return surf

    def _draw_translucent_box(self, surface, x, y, w, h, border_color=(70, 130, 190), alpha=140):
        key = (w, h, alpha)
        box = self._alpha_panel_cache.get(key)
        if box is None:
            if len(self._alpha_panel_cache) >= 24:
                self._alpha_panel_cache.clear()
            box = pygame.Surface((w, h))
            if pygame.display.get_surface() is not None:
                box = box.convert()
            box.fill((12, 15, 22))
            box.set_alpha(alpha)
            self._alpha_panel_cache[key] = box
        surface.blit(box, (x, y))
        pygame.draw.rect(surface, border_color, (x, y, w, h), width=1, border_radius=4)

    def draw_inventory(self, surface, player):
        sw, sh = self._ensure_resolution(surface)
        slot_sz = self._slot_size if (self._slot_active_surf is not None and self._slot_inactive_surf is not None) else SLOT_WIDTH
        spacing = max(SLOT_SPACING, 10)
        total_w = (MAX_INVENTORY_SLOTS * slot_sz) + ((MAX_INVENTORY_SLOTS - 1) * spacing)
        start_x = (sw - total_w) // 2
        pos_y = sh - slot_sz - 16
        use_sprites = self._slot_active_surf is not None and self._slot_inactive_surf is not None
        icon_sz = max(28, int(slot_sz * 0.56))

        for i in range(MAX_INVENTORY_SLOTS):
            slot_x = start_x + i * (slot_sz + spacing)
            is_active = (i == player.active_slot)

            if use_sprites:
                frame = self._slot_active_surf if is_active else self._slot_inactive_surf
                surface.blit(frame, (slot_x, pos_y))
            else:
                slot_rect = pygame.Rect(slot_x, pos_y, slot_sz, slot_sz)
                pygame.draw.rect(surface, COLOR_SLOT_BG, slot_rect, border_radius=5)
                if is_active:
                    pygame.draw.rect(surface, COLOR_SLOT_ACTIVE, slot_rect, width=3, border_radius=5)
                else:
                    pygame.draw.rect(surface, COLOR_SLOT_BORDER, slot_rect, width=1, border_radius=5)

            if i < len(player.inventory):
                item = player.inventory[i]
                slot_surf = SpriteManager.get_item_sprite(item.name, icon_sz)
                if slot_surf is not None:
                    ix = slot_x + (slot_sz - slot_surf.get_width()) // 2
                    iy = pos_y + (slot_sz - slot_surf.get_height()) // 2
                    surface.blit(slot_surf, (ix, iy))
                else:
                    ir_sz = max(24, int(slot_sz * 0.45))
                    icon_rect = pygame.Rect(
                        slot_x + (slot_sz - ir_sz) // 2,
                        pos_y + (slot_sz - ir_sz) // 2,
                        ir_sz, ir_sz,
                    )
                    pygame.draw.rect(surface, item.color, icon_rect, border_radius=3)
                    pygame.draw.rect(surface, (255, 255, 255), icon_rect, width=1, border_radius=3)

            num_color = (255, 210, 95) if is_active else (175, 180, 195)
            num_txt = self._txt(self.font_slot, str(i + 1), num_color)
            surface.blit(num_txt, (slot_x + 8, pos_y + 6))

    def draw_vent_menu(self, surface, origin_vent, vents):
        sw, sh = self._ensure_resolution(surface)
        width = 190
        height = 145
        x = sw - width - 20
        y = sh - height - 20

        panel = pygame.Rect(x, y, width, height)
        pygame.draw.rect(surface, (22, 24, 30), panel, border_radius=6)
        pygame.draw.rect(surface, (140, 70, 180), panel, width=2, border_radius=6)

        title = self._txt(self.font_menu, t("ui.vent_titulo", id=origin_vent.identifier), (240, 240, 240))
        surface.blit(title, (x + 12, y + 8))

        for idx, vent in enumerate(vents):
            line_y = y + 30 + idx * 24
            key_str = str(idx + 1)

            if vent == origin_vent:
                status = t("ui.vent_atual")
                color = (130, 135, 150)
            elif vent.broken:
                status = t("ui.vent_travado")
                color = (220, 60, 60)
            else:
                status = t("ui.vent_livre")
                color = (70, 210, 120)

            line_txt = self._txt(self.font_menu, t("ui.vent_linha", tecla=key_str, id=vent.identifier, status=status), color)
            surface.blit(line_txt, (x + 12, line_y))

        esc_txt = self._txt(self.font_slot, t("ui.esc_fechar"), (150, 150, 160))
        surface.blit(esc_txt, (x + 12, y + height - 18))

    def draw_cctv_overlay(self, surface, current_cam, transition_intensity=0.0):
        sw, sh = self._ensure_resolution(surface)
        ticks = pygame.time.get_ticks()
        static_frame = self._cctv_static_frames[(ticks // 45) % len(self._cctv_static_frames)]

        if current_cam.broken:
            surface.fill((8, 10, 12))
            static_frame.set_alpha(155)
            surface.blit(static_frame, (0, 0))
            off_txt = self._txt(self.font_cctv, t("ui.cftv_sinal_perdido", cam=current_cam.name), (235, 65, 65))
            surface.blit(off_txt, ((sw - off_txt.get_width()) // 2, sh // 2 - 20))
            hint_txt = self._txt(self.font_menu, t("ui.cftv_quebrada_dica"), (205, 205, 215))
            surface.blit(hint_txt, ((sw - hint_txt.get_width()) // 2, sh // 2 + 20))
            return

        if transition_intensity > 0.0:
            static_alpha = 252 if transition_intensity >= 0.55 else int(46 + (transition_intensity / 0.55) * 206)
        else:
            static_alpha = 46

        static_frame.set_alpha(static_alpha)
        surface.blit(static_frame, (0, 0))

        bar_y = (ticks // 14) % sh
        pygame.draw.rect(surface, (180, 215, 195), (12, bar_y, sw - 24, 2))
        if transition_intensity > 0.25:
            bar_y2 = (ticks // 5) % sh
            pygame.draw.rect(surface, (235, 245, 240), (10, bar_y2, sw - 20, 10))

        border_color = (40, 220, 120)
        pygame.draw.rect(surface, border_color, (10, 10, sw - 20, sh - 20), width=3)
        if (ticks // 450) % 2 == 0:
            pygame.draw.circle(surface, (235, 45, 45), (40, 40), 7)
        rec_txt = self._txt(self.font_cctv, t("ui.cftv_rec"), (240, 240, 240))
        surface.blit(rec_txt, (55, 28))

        cam_status = t("ui.cftv_sinc") if transition_intensity > 0.45 else t("ui.cftv_op")
        channel_txt = self._txt(self.font_cctv, f"{current_cam.name} - {cam_status}", border_color)
        surface.blit(channel_txt, (40, sh - 60))

        hint_txt = self._txt(self.font_menu, t("ui.cftv_dica"), (200, 200, 210))
        surface.blit(hint_txt, (40, sh - 35))

    def draw_mask_overlay(self, surface, player=None):
        self._ensure_resolution(surface)
        bob_x = 0.0
        bob_y = 0.0
        if player is not None and getattr(player, "_is_moving", False):
            t_sec = pygame.time.get_ticks() * 0.001
            if getattr(player, "sprinting", False):
                bob_x = math.sin(t_sec * 10.5) * 9.0
                bob_y = abs(math.sin(t_sec * 10.5)) * 10.0 - 5.0
            else:
                bob_x = math.sin(t_sec * 6.0) * 2.5
                bob_y = abs(math.sin(t_sec * 6.0)) * 3.0 - 1.5
        surface.blit(self.visor_surf, (round(bob_x), round(bob_y)))

    def draw_gas_fog(self, surface, wave_phase):
        self._ensure_resolution(surface)
        gas_alpha = int(55 + math.sin(wave_phase) * 20)
        self.gas_surf.set_alpha(gas_alpha)
        surface.blit(self.gas_surf, (0, 0))

    def draw_status_bars(self, surface, player, gas_active, y_base=68):
        """Draw layered pixel-art stamina/gas bars and return the bottom Y coordinate."""
        bw, bh = self._hud_bar_size

        # 1. Stamina label + bar
        stamina_txt = self._txt(self.font_slot, t("ui.exausto") if player.exhausted else t("ui.folego"), (230, 230, 240))
        lbl_y = y_base + 4
        bar_y = lbl_y + stamina_txt.get_height() + 2
        surface.blit(stamina_txt, (20, lbl_y))

        stamina_pct = player.stamina / max(0.001, player.max_stamina)
        if self._stamina_frame_surf is not None and self._stamina_fill_surf is not None:
            stamina_alert = (220, 60, 50, 110) if player.exhausted else (240, 160, 40, 95)
            self._draw_layered_bar(surface, 18, bar_y, stamina_pct, self._stamina_frame_surf, self._stamina_fill_surf, alert_rgba=stamina_alert)
            y_end = bar_y + bh + 4
        else:
            stamina_w = 180
            bg_rect = pygame.Rect(20, bar_y, stamina_w, 12)
            fg_rect = pygame.Rect(20, bar_y, int(stamina_w * stamina_pct), 12)
            stamina_color = (220, 70, 70) if player.exhausted else (210, 190, 60) if player.sprinting else (80, 160, 230)
            pygame.draw.rect(surface, (30, 30, 35), bg_rect, border_radius=3)
            pygame.draw.rect(surface, stamina_color, fg_rect, border_radius=3)
            pygame.draw.rect(surface, (200, 205, 215), bg_rect, width=1, border_radius=3)
            y_end = bar_y + 16

        # 2. Suffocation / Gas mask filter bar
        gas_y = y_end + 4
        if gas_active and not player.wearing_mask:
            air_pct = max(0.0, min(1.0, player.suffocation_timer / SUFFOCATION_TIME_NO_MASK))
            air_bg = pygame.Rect(20, gas_y, bw, 18)
            air_fg = pygame.Rect(20, gas_y, int(bw * air_pct), 18)
            pygame.draw.rect(surface, (30, 30, 30), air_bg, border_radius=4)
            pygame.draw.rect(surface, (220, 50, 50), air_fg, border_radius=4)
            pygame.draw.rect(surface, (255, 255, 255), air_bg, width=2, border_radius=4)
            air_txt = self._txt(self.font_slot, t("ui.asfixia"), (240, 240, 240))
            surface.blit(air_txt, (24, gas_y + 20))
            y_end = gas_y + 22 + air_txt.get_height()

        elif player.wearing_mask:
            filter_pct = max(0.0, min(1.0, player.filter_remaining / max(0.001, MASK_FILTER_DURATION)))
            if self._filter_frame_surf is not None and self._filter_fill_surf is not None:
                self._draw_layered_bar(surface, 18, gas_y, filter_pct, self._filter_frame_surf, self._filter_fill_surf, alert_rgba=(220, 45, 45, 115))
                filter_txt = self._txt(self.font_slot, t("ui.filtro_mascara", pct=int(filter_pct * 100)), (240, 240, 240))
                surface.blit(filter_txt, (22, gas_y + bh + 2))
                y_end = gas_y + bh + 4 + filter_txt.get_height()
            else:
                bar_w = 180
                f_bg = pygame.Rect(20, gas_y, bar_w, 16)
                f_fg = pygame.Rect(20, gas_y, int(bar_w * filter_pct), 16)
                pygame.draw.rect(surface, (30, 30, 30), f_bg, border_radius=4)
                pygame.draw.rect(surface, (60, 180, 100), f_fg, border_radius=4)
                pygame.draw.rect(surface, (255, 255, 255), f_bg, width=2, border_radius=4)
                filter_txt = self._txt(self.font_slot, t("ui.filtro_mascara", pct=int(filter_pct * 100)), (240, 240, 240))
                surface.blit(filter_txt, (25, gas_y + 18))
                y_end = gas_y + 20 + filter_txt.get_height()

        # 3. Panic lockout warning
        if player.locker_lockout_timer > 0:
            lock_txt = self._txt(
                self.font_slot,
                t("ui.panico_bloqueio", seg=int(player.locker_lockout_timer)),
                (240, 80, 80),
            )
            surface.blit(lock_txt, (20, y_end + 4))
            y_end += lock_txt.get_height() + 8

        return y_end

    def draw_door_force_bar(self, surface, door, key_label="SPACE"):
        sw, sh = self._ensure_resolution(surface)
        bar_w = 260
        bar_h = 24
        cx = (sw - bar_w) // 2
        cy = sh // 2 + 50
        pygame.draw.rect(surface, (25, 25, 30), (cx, cy, bar_w, bar_h), border_radius=4)
        prog_px = int((door.force_progress / 100.0) * bar_w)
        pygame.draw.rect(surface, (230, 80, 50), (cx, cy, prog_px, bar_h), border_radius=4)
        pygame.draw.rect(surface, (255, 255, 255), (cx, cy, bar_w, bar_h), width=2, border_radius=4)
        force_txt = self._txt(self.font_popup, t("ui.forcar_porta", tecla=key_label), (240, 240, 240))
        surface.blit(force_txt, ((sw - force_txt.get_width()) // 2, cy - 28))

    def draw_popup(self, surface, message):
        sw, sh = self._ensure_resolution(surface)
        txt_surf = self._txt(self.font_popup, message, (240, 240, 240))
        box_w = txt_surf.get_width() + 30
        box_h = txt_surf.get_height() + 16
        pos_x = (sw - box_w) // 2
        pos_y = sh - 140
        box_rect = pygame.Rect(pos_x, pos_y, box_w, box_h)
        pygame.draw.rect(surface, (20, 20, 25), box_rect, border_radius=6)
        pygame.draw.rect(surface, (230, 180, 50), box_rect, width=2, border_radius=6)
        surface.blit(txt_surf, (pos_x + 15, pos_y + 8))

    def draw_vent_transition(self, surface, black_alpha, travel_text=""):
        if black_alpha <= 0:
            return
        sw, sh = self._ensure_resolution(surface)
        self.black_fade_surf.set_alpha(min(255, max(0, int(black_alpha))))
        surface.blit(self.black_fade_surf, (0, 0))
        if black_alpha >= 175 and travel_text:
            txt_surf = self._txt(self.font_popup, travel_text, (195, 160, 235))
            surface.blit(txt_surf, ((sw - txt_surf.get_width()) // 2, sh // 2 - 12))

    def draw_end_screens(self, surface, player, clock, night_manager, entity=None, global_agent=None):
        sw, sh = self._ensure_resolution(surface)
        if entity is not None and entity.captured_player:
            cap_surf = self._txt(self.font_victory, t("ui.fim_jogo"), (225, 45, 65))
            surface.blit(cap_surf, ((sw - cap_surf.get_width()) // 2, sh // 2 - 22))
        elif player.dead_from_gas:
            death_surf = self._txt(self.font_victory, t("ui.fim_jogo"), (220, 50, 50))
            surface.blit(death_surf, ((sw - death_surf.get_width()) // 2, sh // 2 - 22))
        elif clock.victory:
            win_surf = self._txt(self.font_victory, t("ui.noite_concluida", n=night_manager.current_night), (80, 220, 120))
            surface.blit(win_surf, ((sw - win_surf.get_width()) // 2, sh // 2 - 22))

    # =========================================================================
    # F3 OVERLAY: LIVE TELEMETRY + THERMAL HEATMAP MINIMAP
    # =========================================================================

    @staticmethod
    def _thermal_color(norm):
        """Thermal gradient: Cold Blue -> Cyan -> Green -> Yellow -> Orange -> Hot Red."""
        if norm <= 0.25:
            frac = norm / 0.25
            return (int(25 + 10 * frac), int(75 + 135 * frac), int(215 + 25 * frac))
        elif norm <= 0.50:
            frac = (norm - 0.25) / 0.25
            return (int(35 + 25 * frac), int(210 + 20 * frac), int(240 - 140 * frac))
        elif norm <= 0.78:
            frac = (norm - 0.50) / 0.28
            return (int(60 + 190 * frac), int(230 - 25 * frac), int(100 - 65 * frac))
        else:
            frac = min(1.0, (norm - 0.78) / 0.22)
            return (250, int(205 - 160 * frac), int(35 + 15 * frac))

    def _prepare_minimap_base(self, game_map):
        w_t, h_t = game_map.width_tiles, game_map.height_tiles
        base = pygame.Surface((w_t, h_t))
        if pygame.display.get_surface() is not None:
            base = base.convert()
        base.fill((22, 25, 32))

        for room in game_map.rooms:
            bx, by, bw, bh = room.bounds[0]
            if room.module_id == "A1":
                room_col = (24, 42, 50)
            elif room.module_id == "G1":
                room_col = (48, 38, 24)
            else:
                room_col = (28, 31, 40)
            pygame.draw.rect(base, room_col, (bx + 1, by + 1, bw - 2, bh - 2))

        for y in range(h_t):
            row = game_map.grid[y]
            for x in range(w_t):
                if row[x] == 1:
                    base.set_at((x, y), (92, 98, 118))

        self._minimap_map_id = id(game_map)
        self._minimap_base_tiny = base
        self._minimap_next_refresh = 0.0

    def _update_heatmap_surface(self, game_map, telemetry):
        if self._minimap_map_id != id(game_map) or self._minimap_base_tiny is None:
            self._prepare_minimap_base(game_map)

        now = pygame.time.get_ticks()
        if self._minimap_scaled is not None and now < self._minimap_next_refresh:
            return self._minimap_scaled

        self._minimap_next_refresh = now + 100  # 10 Hz

        tiny = self._minimap_base_tiny.copy()
        hm = telemetry.recent_heatmap
        max_h = max(0.8, telemetry.max_recent_heat)
        grid = game_map.grid

        for y in range(game_map.height_tiles):
            hm_row = hm[y]
            g_row = grid[y]
            for x in range(game_map.width_tiles):
                val = hm_row[x]
                if val > 0.025 and g_row[x] == 0:
                    norm = min(1.0, math.sqrt(val / max_h))
                    tiny.set_at((x, y), self._thermal_color(norm))

        scale = self._minimap_scale
        self._minimap_scaled = pygame.transform.scale(
            tiny,
            (game_map.width_tiles * scale, game_map.height_tiles * scale),
        )
        return self._minimap_scaled

    def draw_debug_hud(
        self, surface, fps, game_map, player, current_room,
        telemetry=None, flashlight_active=False, mouse_pos=(400, 300),
        player_screen_pos=(400, 300), left_anchor_y=136
    ):
        if telemetry is None:
            return
        sw, sh = self._ensure_resolution(surface)
        f = self.font_f3
        ft = self.font_f3_title

        # 1. LEFT PANEL: BEHAVIORAL TELEMETRY & LIVE INDICES
        px_l = 8
        py_l = max(130, min(195, left_anchor_y + 6))
        w_l = 250
        h_l = min(392, sh - py_l - 8)
        self._draw_translucent_box(surface, px_l, py_l, w_l, h_l, border_color=(65, 145, 215))

        cy = py_l + 6
        total_pts = telemetry.get_total_score()
        surface.blit(self._txt(ft, t("dbg.f3_titulo", pts=total_pts), (110, 210, 255)), (px_l + 7, cy))
        cy += 16

        surface.blit(self._txt(f, t("dbg.perfil_ia", val=telemetry.dominant_style), (255, 215, 80)), (px_l + 7, cy))
        cy += 14
        surface.blit(self._txt(f, t("dbg.abertura", val=telemetry.opening_profile), (190, 230, 195)), (px_l + 7, cy))
        cy += 17

        ind = telemetry.dynamic_indices
        trends = telemetry.trends

        if telemetry.continuous_g1_time >= telemetry.GENERATOR_CAMPING_THRESHOLD_SEC:
            det_g1 = f"CAMP! {int(telemetry.continuous_g1_time)}s (+{telemetry.g1_camping_points:.0f}pt)"
        elif telemetry.continuous_g1_time > 0.0:
            det_g1 = f"G1 {telemetry.continuous_g1_time:.1f}/5s ({int(telemetry.generator_room_time)}s)"
        else:
            det_g1 = f"Tot {int(telemetry.generator_room_time)}s (+{telemetry.g1_camping_points:.0f}pt)"

        live_metrics = [
            (t("dbg.m_luz"), ind["light_exposure"], trends["light_exposure"], (245, 225, 95),
             f"{int(telemetry.flashlight_on_time)}s ON | {telemetry.flashlight_toggles}x"),
            (t("dbg.m_corrida"), ind["sprint_pressure"], trends["sprint_pressure"], (240, 115, 75),
             f"{int(telemetry.sprint_time)}s | {telemetry.sprint_bursts}x | Ex:{telemetry.exhausted_count}"),
            (t("dbg.m_camp"), ind["generator_camping"], trends["generator_camping"], (245, 160, 50), det_g1),
            (t("dbg.m_cftv"), ind["cctv_blindness"], trends["cctv_blindness"], (70, 205, 225),
             f"{int(telemetry.total_cctv_time)}s | {telemetry.cctv_uses}x | Sw:{telemetry.camera_switches}"),
            (t("dbg.m_dutos"), ind["vent_usage"], trends["vent_usage"], (175, 105, 235),
             f"{telemetry.vent_uses}x | {telemetry.get_favorite_vent()}"),
            (t("dbg.m_armario"), ind["locker_refuge"], trends["locker_refuge"], (130, 195, 150),
             f"{telemetry.locker_uses}x | {int(telemetry.hidden_time)}s | Pan:{telemetry.panic_ejections}"),
        ]

        for label, value, arrow_dir, bar_color, detail in live_metrics:
            if cy + 28 > py_l + h_l - 36:
                break
            if arrow_dir > 0:
                arrow_str, arrow_col = "▲", (255, 120, 95)
            elif arrow_dir < 0:
                arrow_str, arrow_col = "▼", (110, 195, 255)
            else:
                arrow_str, arrow_col = "•", (145, 150, 165)

            surface.blit(self._txt(f, f"{label}", (225, 230, 240)), (px_l + 7, cy))
            bx = px_l + 66
            bw = 72
            pygame.draw.rect(surface, (30, 34, 44), (bx, cy + 2, bw, 8), border_radius=2)
            fill = int((value / 100.0) * bw)
            if fill > 0:
                pygame.draw.rect(surface, bar_color, (bx, cy + 2, fill, 8), border_radius=2)
            pygame.draw.rect(surface, (85, 95, 115), (bx, cy + 2, bw, 8), width=1, border_radius=2)

            pct_surf = self._txt(f, f"{int(value):3d}%", (235, 235, 245))
            surface.blit(pct_surf, (bx + bw + 5, cy))
            surface.blit(self._txt(f, arrow_str, arrow_col), (bx + bw + 36, cy))
            cy += 13

            surface.blit(self._txt(f, f"  └ {detail}", (165, 178, 198)), (px_l + 7, cy))
            cy += 16

        if cy + 26 <= py_l + h_l - 4:
            p_str = t(
                "dbg.portas",
                a=telemetry.doors_opened, f=telemetry.doors_closed,
                t=telemetry.doors_locked, arr=telemetry.doors_forced,
            )
            surface.blit(self._txt(f, p_str, (205, 210, 225)), (px_l + 7, cy))
            cy += 14
            r_str = t(
                "dbg.consertos",
                g=telemetry.generator_repairs, d=telemetry.vent_repairs,
                c=telemetry.camera_repairs, tar=telemetry.tasks_completed,
            )
            surface.blit(self._txt(f, r_str, (180, 220, 190)), (px_l + 7, cy))

        # 2. RIGHT PANEL: SCALED HEATMAP MINIMAP + ITEMS & ROUTES
        scale = self._minimap_scale
        mw = game_map.width_tiles * scale
        mh = game_map.height_tiles * scale
        w_r = mw + 16
        px_r = sw - w_r - 8
        py_r = 58
        h_r = 368
        self._draw_translucent_box(surface, px_r, py_r, w_r, h_r, border_color=(220, 140, 65))

        surface.blit(self._txt(ft, t("dbg.heatmap"), (255, 195, 95)), (px_r + 8, py_r + 5))

        mx0 = px_r + 8
        my0 = py_r + 22
        hm_surf = self._update_heatmap_surface(game_map, telemetry)
        surface.blit(hm_surf, (mx0, my0))
        pygame.draw.rect(surface, (130, 140, 165), (mx0 - 1, my0 - 1, mw + 2, mh + 2), width=1)

        for door in game_map.doors:
            ptx = mx0 + (door.rect.centerx // TILE_SIZE) * scale
            pty = my0 + (door.rect.centery // TILE_SIZE) * scale
            col_d = (230, 65, 65) if door.locked else ((90, 210, 120) if door.open else (190, 130, 70))
            pygame.draw.rect(surface, col_d, (ptx, pty, scale, scale))

        for vent in game_map.vents:
            vtx = mx0 + (vent.rect.centerx // TILE_SIZE) * scale
            vty = my0 + (vent.rect.centery // TILE_SIZE) * scale
            col_v = (220, 55, 55) if vent.broken else (185, 95, 245)
            pygame.draw.rect(surface, col_v, (vtx, vty, scale, scale))

        for obj in game_map.interactables:
            if isinstance(obj, Generator):
                gtx = mx0 + (obj.rect.x // TILE_SIZE) * scale
                gty = my0 + (obj.rect.y // TILE_SIZE) * scale
                col_g = (70, 235, 125) if obj.is_on else (245, 170, 40)
                pygame.draw.rect(surface, col_g, (gtx, gty, scale * 2, scale))
            elif getattr(obj, "collectible", False):
                itx = mx0 + int((obj.rect.centerx / game_map.total_width) * mw)
                ity = my0 + int((obj.rect.centery / game_map.total_height) * mh)
                pygame.draw.rect(surface, (245, 245, 255), (itx - 1, ity - 1, 2, 2))

        j_mx = mx0 + int((player.rect.centerx / game_map.total_width) * mw)
        j_my = my0 + int((player.rect.centery / game_map.total_height) * mh)
        if flashlight_active:
            ang_l = math.atan2(mouse_pos[1] - player_screen_pos[1], mouse_pos[0] - player_screen_pos[0])
            lx_end = j_mx + int(math.cos(ang_l) * 14)
            ly_end = j_my + int(math.sin(ang_l) * 14)
            pygame.draw.line(surface, (255, 245, 140), (j_mx, j_my), (lx_end, ly_end), width=2)
        pygame.draw.circle(surface, (255, 255, 255), (j_mx, j_my), 4)
        pygame.draw.circle(surface, (60, 240, 130), (j_mx, j_my), 3)

        dy = my0 + mh + 5
        surface.blit(self._txt(f, t("dbg.frio"), (110, 175, 255)), (mx0, dy))
        for step in range(20):
            col_g = self._thermal_color(step / 19.0)
            pygame.draw.rect(surface, col_g, (mx0 + 32 + step * 5, dy + 3, 5, 6))
        surface.blit(self._txt(f, t("dbg.quente"), (255, 100, 90)), (mx0 + 136, dy))
        dy += 16

        sector_name = current_room.module_id if current_room else t("dbg.corredor")
        next_sector, next_prob = telemetry.predict_next_sector()
        pred_str = f"{next_sector} ({int(next_prob * 100)}%)" if next_sector else t("dbg.aprendendo")

        surface.blit(self._txt(f, t("dbg.setor", s=sector_name), (220, 230, 245)), (px_r + 8, dy))
        dy += 14
        surface.blit(self._txt(f, t("dbg.prev_rota", p=pred_str), (255, 205, 110)), (px_r + 8, dy))
        dy += 16

        surface.blit(self._txt(f, t("dbg.prioridade"), (140, 215, 255)), (px_r + 8, dy))
        dy += 13
        if telemetry.pickup_order:
            top_items = [f"{idx+1}.{n[:8]}" for idx, (n, _) in enumerate(telemetry.pickup_order[:3])]
            surface.blit(self._txt(f, f" {' '.join(top_items[:2])}", (220, 235, 220)), (px_r + 8, dy))
            dy += 13
            if len(telemetry.pickup_order) >= 3:
                rest_items = " ".join(f"{idx+3}.{n[:8]}" for idx, (n, _) in enumerate(telemetry.pickup_order[2:4]))
                surface.blit(self._txt(f, f" {rest_items}", (220, 235, 220)), (px_r + 8, dy))
                dy += 13
        else:
            surface.blit(self._txt(f, t("dbg.nenhum_item"), (150, 155, 170)), (px_r + 8, dy))
            dy += 13

        surface.blit(self._txt(f, t("dbg.ignorados", pts=telemetry.ignored_items_points), (255, 155, 135)), (px_r + 8, dy))
        dy += 13
        if telemetry.ignored_items:
            sorted_ign = sorted(telemetry.ignored_items.items(), key=lambda x: x[1], reverse=True)
            ign_txt = ", ".join(f"{k[:8]}({v}x)" for k, v in sorted_ign[:2])
            surface.blit(self._txt(f, f" {ign_txt}", (245, 185, 170)), (px_r + 8, dy))
        else:
            surface.blit(self._txt(f, t("dbg.nenhum_ign"), (150, 155, 170)), (px_r + 8, dy))
        dy += 14

        floor_count = len(telemetry.remaining_map_items)
        floor_sample = ", ".join(n[:7] for n in telemetry.remaining_map_items[:2])
        suf = "..." if floor_count > 2 else ""
        floor_str = t("dbg.no_mapa", qtd=floor_count, amostra=floor_sample, suf=suf) if floor_count > 0 else t("dbg.no_mapa_zero")
        surface.blit(self._txt(f, floor_str[:27], (185, 195, 215)), (px_r + 8, dy))

        footer1 = f"FPS: {fps:4.1f} | {game_map.current_topology[:14]}"
        surface.blit(self._txt(f, footer1, (130, 225, 165)), (px_r + 8, py_r + h_r - 28))
        surface.blit(self._txt(f, t("dbg.f3_rodape"), (150, 165, 185)), (px_r + 8, py_r + h_r - 15))

    # =========================================================================
    # F2 OVERLAY: MONSTER NEURAL NET + HONEST MENTAL MAP
    # =========================================================================

    def _update_monster_mental_map(self, game_map, entity):
        if self._minimap_map_id != id(game_map) or self._minimap_base_tiny is None:
            self._prepare_minimap_base(game_map)

        now = pygame.time.get_ticks()
        if self._mental_scaled_cache is not None and now < self._mental_next_refresh:
            return self._mental_scaled_cache

        self._mental_next_refresh = now + 150
        tiny = self._minimap_base_tiny.copy()
        visited = entity.brain.inspected_sectors

        for room in game_map.rooms:
            bx, by, bw, bh = room.bounds[0]
            if room.module_id in visited:
                age = entity.shift_lifetime - visited[room.module_id]
                freshness = max(0.0, 1.0 - age / 45.0)
                room_col = (int(28 + 20 * freshness), int(34 + 40 * freshness), int(44 + 50 * freshness))
            else:
                room_col = (16, 17, 22)
            pygame.draw.rect(tiny, room_col, (bx + 1, by + 1, bw - 2, bh - 2))

        scale = self._minimap_scale
        self._mental_scaled_cache = pygame.transform.scale(
            tiny,
            (game_map.width_tiles * scale, game_map.height_tiles * scale),
        )
        return self._mental_scaled_cache

    def draw_monster_ai_panel(self, surface, fps, game_map, entity, global_agent, power_on, left_anchor_y=136):
        if entity is None:
            return
        sw, sh = self._ensure_resolution(surface)
        brain = entity.brain
        f = self.font_f3
        ft = self.font_f3_title

        # 1. LEFT PANEL: LIVE NEURAL NETWORK + DECISION + LAST 5 MOVES
        px_l = 8
        py_l = max(130, min(185, left_anchor_y + 6))
        w_l = 258
        h_l = min(402, sh - py_l - 8)
        self._draw_translucent_box(surface, px_l, py_l, w_l, h_l, border_color=(225, 75, 105))

        cy = py_l + 6
        surface.blit(self._txt(ft, t("dbg.f2_titulo"), (255, 130, 150)), (px_l + 7, cy))
        cy += 16

        net_top = cy + 2
        net_h = 148
        col_in_x = px_l + 54
        col_hid_x = px_l + 126
        col_out_x = px_l + 194

        pos_in = [(col_in_x, net_top + 6 + int(i * ((net_h - 12) / (brain.N_IN - 1)))) for i in range(brain.N_IN)]
        pos_hid = [(col_hid_x, net_top + 16 + int(h * ((net_h - 32) / (brain.N_HID - 1)))) for h in range(brain.N_HID)]
        pos_out = [(col_out_x, net_top + 20 + int(o * ((net_h - 40) / (brain.N_OUT - 1)))) for o in range(brain.N_OUT)]

        for h in range(brain.N_HID):
            for i in range(brain.N_IN):
                w = brain.w1[h][i]
                flow = abs(w) * (0.25 + 0.75 * brain.current_inputs[i])
                if flow > 0.22:
                    intens = min(255, int(70 + flow * 110))
                    col_l = (65, intens, 150) if w >= 0 else (intens, 75, 85)
                    pygame.draw.line(surface, col_l, pos_in[i], pos_hid[h], width=2 if flow > 0.85 else 1)

        for o in range(brain.N_OUT):
            for h in range(brain.N_HID):
                w = brain.w2[o][h]
                flow = abs(w * brain.current_hidden[h])
                if flow > 0.18:
                    intens = min(255, int(75 + flow * 125))
                    col_l = (80, 190, intens) if w >= 0 else (intens, 85, 75)
                    esp = 2 if (o == brain.current_action_idx and flow > 0.45) else 1
                    pygame.draw.line(surface, col_l, pos_hid[h], pos_out[o], width=esp)

        for i, (nx, ny) in enumerate(pos_in):
            val = brain.current_inputs[i]
            col_n = (int(45 + 195 * val), int(75 + 165 * val), int(110 + 90 * val))
            pygame.draw.circle(surface, col_n, (nx, ny), 4)
            pygame.draw.circle(surface, (210, 220, 235), (nx, ny), 4, width=1)
            surface.blit(self._txt(f, brain.INPUT_NAMES[i][:7], (185, 198, 215)), (px_l + 6, ny - 5))

        for h, (nx, ny) in enumerate(pos_hid):
            val = brain.current_hidden[h]
            mag = min(1.0, abs(val))
            col_h = (int(60 + 180 * mag), int(120 + 110 * mag), 235) if val >= 0 else (235, int(85 + 90 * mag), 110)
            pygame.draw.circle(surface, col_h, (nx, ny), 5)
            pygame.draw.circle(surface, (230, 230, 240), (nx, ny), 5, width=1)

        short_labels = (
            t("dbg.out_cacar"), t("dbg.out_som"), t("dbg.out_gerad"),
            t("dbg.out_rota"), t("dbg.out_cilad"), t("dbg.out_busca"),
        )
        for o, (nx, ny) in enumerate(pos_out):
            prob = brain.current_probs[o]
            is_act = (o == brain.current_action_idx)
            col_o = (255, 210, 65) if is_act else (int(50 + 170 * prob), int(90 + 130 * prob), 140)
            rad_o = 6 if is_act else 4
            pygame.draw.circle(surface, col_o, (nx, ny), rad_o)
            pygame.draw.circle(surface, (255, 255, 255) if is_act else (180, 190, 205), (nx, ny), rad_o, width=1)
            txt_c = (255, 225, 95) if is_act else (165, 175, 190)
            surface.blit(self._txt(f, f"{short_labels[o]}", txt_c), (nx + 9, ny - 6))

        cy = net_top + net_h + 6

        cur_prob = int(brain.current_probs[brain.current_action_idx] * 100)
        surface.blit(self._txt(f, t("dbg.quer_fazer", acao=brain.current_action_name, prob=cur_prob), (255, 215, 85)), (px_l + 7, cy))
        cy += 14
        surface.blit(self._txt(f, t("dbg.alvo_atual", alvo=brain.current_target_desc[:26]), (205, 230, 210)), (px_l + 7, cy))
        cy += 15
        surface.blit(self._txt(f, t("dbg.volatil", p=brain.training_steps, r=brain.cumulative_reward), (145, 215, 255)), (px_l + 7, cy))
        cy += 13

        if global_agent and global_agent.created:
            g_str = t("dbg.global_ok", g=global_agent.learned_generations, f=global_agent.acceleration_factor)
            col_g = (130, 235, 165)
        else:
            g_str = t("dbg.global_vazia")
            col_g = (165, 170, 185)
        surface.blit(self._txt(f, g_str, col_g), (px_l + 7, cy))
        cy += 16

        surface.blit(self._txt(ft, t("dbg.ultimos_mov"), (255, 165, 130)), (px_l + 7, cy))
        cy += 14
        for idx, mov in enumerate(list(brain.recent_moves)[:5]):
            if cy + 12 > py_l + h_l - 4:
                break
            col_m = (240, 240, 245) if idx == 0 else (165, 175, 192)
            surface.blit(self._txt(f, f"{idx+1}. {mov[:31]}", col_m), (px_l + 7, cy))
            cy += 13

        # 2. RIGHT PANEL: MENTAL MAP + SEES / HEARS / KNOWS
        scale = self._minimap_scale
        mw = game_map.width_tiles * scale
        mh = game_map.height_tiles * scale
        w_r = mw + 20
        px_r = sw - w_r - 8
        py_r = 58
        h_r = 378
        self._draw_translucent_box(surface, px_r, py_r, w_r, h_r, border_color=(225, 90, 115))

        surface.blit(self._txt(ft, t("dbg.mente_titulo"), (255, 145, 160)), (px_r + 8, py_r + 5))

        mx0 = px_r + 10
        my0 = py_r + 22
        mental_surf = self._update_monster_mental_map(game_map, entity)
        surface.blit(mental_surf, (mx0, my0))
        pygame.draw.rect(surface, (150, 110, 125), (mx0 - 1, my0 - 1, mw + 2, mh + 2), width=1)

        if entity.path_tiles:
            astar_pts = [(mx0 + tx * scale + scale // 2, my0 + ty * scale + scale // 2) for (tx, ty) in entity.path_tiles]
            e_mx = mx0 + int((entity.rect.centerx / game_map.total_width) * mw)
            e_my = my0 + int((entity.rect.centery / game_map.total_height) * mh)
            astar_pts.insert(0, (e_mx, e_my))
            if len(astar_pts) >= 2:
                pygame.draw.lines(surface, (235, 110, 85), False, astar_pts, width=2)
            ax_f, ay_f = astar_pts[-1]
            pygame.draw.circle(surface, (255, 200, 80), (ax_f, ay_f), 3, width=1)

        for echo in entity.heard_visual_echoes:
            ex_m = mx0 + int((echo["x"] / game_map.total_width) * mw)
            ey_m = my0 + int((echo["y"] / game_map.total_height) * mh)
            prog = 1.0 - (echo["ttl"] / echo["max_ttl"])
            rad_e = int(4 + (16 if echo["global"] else 9) * prog)
            col_e = (255, 90, 90) if echo["global"] else (110, 220, 255)
            pygame.draw.circle(surface, col_e, (ex_m, ey_m), rad_e, width=1)

        if brain.last_clue_pos is not None and brain.clue_age < 25.0:
            px_m = mx0 + int((brain.last_clue_pos[0] / game_map.total_width) * mw)
            py_m = my0 + int((brain.last_clue_pos[1] / game_map.total_height) * mh)
            pygame.draw.circle(surface, (255, 220, 75), (px_m, py_m), 4, width=1)

        e_mx = mx0 + int((entity.rect.centerx / game_map.total_width) * mw)
        e_my = my0 + int((entity.rect.centery / game_map.total_height) * mh)
        ang_m = entity.look_angle
        for off_a in (-0.45, 0.0, 0.45):
            vx = e_mx + int(math.cos(ang_m + off_a) * 14)
            vy = e_my + int(math.sin(ang_m + off_a) * 14)
            pygame.draw.line(surface, (255, 180, 95), (e_mx, e_my), (vx, vy), width=1)
        pygame.draw.circle(surface, (255, 255, 255), (e_mx, e_my), 4)
        pygame.draw.circle(surface, (230, 45, 75), (e_mx, e_my), 3)

        dy = my0 + mh + 6

        vis_col = (255, 95, 95) if brain.vision_level >= 0.9 else ((255, 225, 95) if brain.vision_level > 0.1 else (160, 170, 185))
        surface.blit(self._txt(f, t("dbg.ve"), (255, 195, 120)), (px_r + 8, dy))
        dy += 13
        surface.blit(self._txt(f, f" {brain.vision_state[:26]}", vis_col), (px_r + 8, dy))
        dy += 15

        sound_pct = int(brain.sound_level * 100)
        sound_col = (120, 230, 255) if sound_pct > 10 else (155, 165, 180)
        surface.blit(self._txt(f, t("dbg.escuta", pct=sound_pct), (130, 215, 255)), (px_r + 8, dy))
        dy += 13
        if brain.recent_sounds_log:
            for s_log in list(brain.recent_sounds_log)[:2]:
                surface.blit(self._txt(f, f" • {s_log[:25]}", sound_col), (px_r + 8, dy))
                dy += 13
        else:
            surface.blit(self._txt(f, t("dbg.nenhum_ruido"), (150, 155, 170)), (px_r + 8, dy))
            dy += 13
        dy += 2

        surface.blit(self._txt(f, t("dbg.sabe"), (170, 235, 175)), (px_r + 8, dy))
        dy += 13
        for note in brain.get_knowledge_summary(power_on)[:4]:
            if dy + 12 > py_r + h_r - 28:
                break
            surface.blit(self._txt(f, f" • {note[:25]}", (215, 225, 235)), (px_r + 8, dy))
            dy += 13

        if entity.spotted_roar_timer > 0.0:
            tac_state = t("dbg.est_rugindo", t=entity.spotted_roar_timer)
        elif entity.vent_state is not None:
            tac_state = t("dbg.est_duto")
        elif entity.forcing_door is not None:
            tac_state = t("dbg.est_arrombando")
        elif entity.ambush_timer > 0:
            tac_state = t("dbg.est_isca")
        else:
            tac_state = t("dbg.est_vel")
        surface.blit(self._txt(f, f"FPS: {fps:4.1f} | {tac_state}", (130, 225, 165)), (px_r + 8, py_r + h_r - 27))
        surface.blit(self._txt(f, t("dbg.f2_rodape"), (150, 165, 185)), (px_r + 8, py_r + h_r - 14))

    # =========================================================================
    # BROKEN VENT DIRECTIONAL ARROW & TACTICAL RADAR
    # =========================================================================

    def draw_broken_vent_arrow(self, surface, player, player_screen_pos, vents):
        broken_vents = [v for v in vents if v.broken]
        if not broken_vents:
            return

        jx, jy = player.rect.center
        target_vent = min(broken_vents, key=lambda v: (v.rect.centerx - jx) ** 2 + (v.rect.centery - jy) ** 2)
        dx = target_vent.rect.centerx - jx
        dy = target_vent.rect.centery - jy
        dist_px = math.hypot(dx, dy)
        if dist_px < 48.0:
            return

        ang = math.atan2(dy, dx)
        px, py = player_screen_pos
        pulse = 4.0 * math.sin(pygame.time.get_ticks() * 0.008)
        orbit_r = 56.0 + pulse

        cx = px + math.cos(ang) * orbit_r
        cy = py + math.sin(ang) * orbit_r

        tip = (cx + math.cos(ang) * 11, cy + math.sin(ang) * 11)
        left = (cx + math.cos(ang + 2.45) * 9, cy + math.sin(ang + 2.45) * 9)
        right = (cx + math.cos(ang - 2.45) * 9, cy + math.sin(ang - 2.45) * 9)
        back = (cx - math.cos(ang) * 3, cy - math.sin(ang) * 3)

        pygame.draw.polygon(surface, (245, 155, 55), [tip, left, back, right])
        pygame.draw.polygon(surface, (255, 240, 190), [tip, left, back, right], width=1)

        dist_m = int(dist_px / TILE_SIZE)
        lbl = self._txt(self.font_f3, t("ui.duto_seta", id=target_vent.identifier, dist=dist_m), (255, 210, 115))
        surface.blit(lbl, (int(cx - lbl.get_width() // 2), int(cy + 11)))

    def draw_tactical_radar(self, surface, game_map, player, entity):
        sw, sh = self._ensure_resolution(surface)
        has_frame = self._radar_frame_surf is not None
        if has_frame:
            frame_sz = self._radar_frame_size
            radar_r = int(frame_sz * 0.345)
            cx = sw - frame_sz // 2 - 14
            cy = sh - frame_sz // 2 - 14
            surface.blit(self._radar_frame_surf, (cx - frame_sz // 2, cy - frame_sz // 2))
        else:
            size = 128
            frame_sz = size
            radar_r = size // 2
            cx = sw - radar_r - 16
            cy = sh - radar_r - 16
            pygame.draw.circle(surface, (10, 22, 20), (cx, cy), radar_r)

        range_tiles = 6.5
        px_per_tile = (radar_r - 8) / range_tiles

        pygame.draw.circle(surface, (25, 75, 65), (cx, cy), int(radar_r * 0.66), width=1)
        pygame.draw.circle(surface, (25, 75, 65), (cx, cy), int(radar_r * 0.33), width=1)

        jtx = player.rect.centerx / TILE_SIZE
        jty = player.rect.centery / TILE_SIZE
        min_tx = max(0, int(jtx - range_tiles - 1))
        max_tx = min(game_map.width_tiles - 1, int(jtx + range_tiles + 1))
        min_ty = max(0, int(jty - range_tiles - 1))
        max_ty = min(game_map.height_tiles - 1, int(jty + range_tiles + 1))

        grid = game_map.grid
        block_size = max(4, int(math.ceil(px_per_tile)))
        for ty in range(min_ty, max_ty + 1):
            row = grid[ty]
            for tx in range(min_tx, max_tx + 1):
                if row[tx] == 1:
                    dx_t = (tx + 0.5) - jtx
                    dy_t = (ty + 0.5) - jty
                    if dx_t * dx_t + dy_t * dy_t <= (range_tiles - 0.3) ** 2:
                        rx = int(cx + dx_t * px_per_tile - block_size // 2)
                        ry = int(cy + dy_t * px_per_tile - block_size // 2)
                        pygame.draw.rect(surface, (55, 130, 115), (rx, ry, block_size, block_size))

        sweep_ang = (pygame.time.get_ticks() * 0.0028) % (2.0 * math.pi)
        vx = cx + int(math.cos(sweep_ang) * (radar_r - 4))
        vy = cy + int(math.sin(sweep_ang) * (radar_r - 4))
        pygame.draw.line(surface, (60, 210, 155), (cx, cy), (vx, vy), width=2)

        if entity is not None and entity.vent_state is None:
            ex_t = (entity.rect.centerx / TILE_SIZE) - jtx
            ey_t = (entity.rect.centery / TILE_SIZE) - jty
            if math.hypot(ex_t, ey_t) <= range_tiles - 0.2:
                bx = int(cx + ex_t * px_per_tile)
                by = int(cy + ey_t * px_per_tile)
                pulse_r = 4 + int(2 * abs(math.sin(pygame.time.get_ticks() * 0.012)))
                pygame.draw.circle(surface, (255, 65, 75), (bx, by), pulse_r)
                pygame.draw.circle(surface, (255, 210, 210), (bx, by), pulse_r, width=1)

        pygame.draw.circle(surface, (90, 245, 155), (cx, cy), 3)
        if not has_frame:
            pygame.draw.circle(surface, (65, 200, 160), (cx, cy), radar_r, width=2)
        lbl_rad = self._txt(self.font_f3, t("ui.radar"), (110, 235, 190))
        surface.blit(lbl_rad, (cx - lbl_rad.get_width() // 2, cy - frame_sz // 2 - 13))

    # =========================================================================
    # FLOATING LABELS (CAMERAS, VENTS, VALVES) & FIXED INTERACTION PROMPTS
    # =========================================================================

    def _draw_floating_label(self, surface, cx, top_y, prefix, char_code, text_color, alpha, bob_phase):
        if alpha <= 8:
            return
        bob = math.sin(pygame.time.get_ticks() * 0.0045 + bob_phase) * 3.5
        char_icon = SpriteManager.get_char_icon(char_code, 19) if char_code else None
        txt_surf = self.font_f3.render(prefix, True, text_color)

        pad_x = 6
        gap = 4 if char_icon is not None else 0
        width = pad_x * 2 + txt_surf.get_width() + gap + (char_icon.get_width() if char_icon else 0)
        height = max(22, txt_surf.get_height() + 6)

        box = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(box, (12, 16, 24, int(195 * (alpha / 255.0))), (0, 0, width, height), border_radius=5)
        pygame.draw.rect(box, (*text_color, int(215 * (alpha / 255.0))), (0, 0, width, height), width=1, border_radius=5)

        cur_x = pad_x
        t_alpha = txt_surf.copy()
        t_alpha.set_alpha(alpha)
        box.blit(t_alpha, (cur_x, (height - txt_surf.get_height()) // 2))
        cur_x += txt_surf.get_width() + gap
        if char_icon is not None:
            ic_alpha = char_icon.copy()
            ic_alpha.set_alpha(alpha)
            box.blit(ic_alpha, (cur_x, (height - char_icon.get_height()) // 2))

        surface.blit(box, (int(cx - width // 2), int(top_y - height - 6 + bob)))

    def _draw_fixed_bottom_prompt(self, surface, cx, bottom_y, key_code, action_text, border_color=(130, 210, 255)):
        icon = SpriteManager.get_key_icon(key_code, 22)
        txt_surf = self.font_f3.render(action_text, True, (240, 245, 252))

        pad_x = 6
        gap = 5 if icon is not None else 0
        width = pad_x * 2 + (icon.get_width() if icon else 0) + gap + txt_surf.get_width()
        height = 24

        box = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(box, (10, 14, 22, 215), (0, 0, width, height), border_radius=5)
        pygame.draw.rect(box, (*border_color, 225), (0, 0, width, height), width=1, border_radius=5)

        cur_x = pad_x
        if icon is not None:
            box.blit(icon, (cur_x, (height - icon.get_height()) // 2))
            cur_x += icon.get_width() + gap
        box.blit(txt_surf, (cur_x, (height - txt_surf.get_height()) // 2))

        surface.blit(box, (int(cx - width // 2), int(bottom_y + 5)))

    def draw_proximity_indicators(
        self, surface, camera_offset, game_map, night_manager, player,
        visible_room, controls, power_on, vent_cooldown=0.0, zoom=1.0
    ):
        def _zrect(rect):
            if zoom == 1.0:
                return rect.move(camera_offset)
            return pygame.Rect(
                round((rect.x + camera_offset[0]) * zoom),
                round((rect.y + camera_offset[1]) * zoom),
                round(rect.width * zoom),
                round(rect.height * zoom),
            )

        LABEL_DIST = 185.0
        FULL_FADE_DIST = 125.0
        px_j, py_j = player.rect.center
        k_inter = controls["interact"]
        held_item = player.selected_item()
        item_name = held_item.name if held_item else None

        # 1. MAP INTERACTABLES
        for idx, obj in enumerate(game_map.interactables):
            if not isinstance(obj, Door) and game_map.get_current_room(obj.rect.center) != visible_room:
                continue

            dist = math.hypot(obj.rect.centerx - px_j, obj.rect.centery - py_j)
            r = _zrect(obj.rect)

            if isinstance(obj, SurveillanceCamera) and dist <= LABEL_DIST:
                alpha = 255 if dist <= FULL_FADE_DIST else int(255 * (1.0 - (dist - FULL_FADE_DIST) / (LABEL_DIST - FULL_FADE_DIST)))
                cam_num = str(obj.identifier).split(" ")[0]
                col_c = (255, 110, 110) if obj.broken else (115, 235, 175)
                lbl = t("prompt.cam_off") if obj.broken else t("prompt.cam")
                self._draw_floating_label(surface, r.centerx, r.top, lbl, cam_num, col_c, alpha, idx * 0.9)

            elif isinstance(obj, VentilationDuct) and dist <= LABEL_DIST:
                alpha = 255 if dist <= FULL_FADE_DIST else int(255 * (1.0 - (dist - FULL_FADE_DIST) / (LABEL_DIST - FULL_FADE_DIST)))
                col_v = (255, 115, 100) if obj.broken else (130, 205, 255)
                lbl = t("prompt.duto_off") if obj.broken else t("prompt.duto")
                self._draw_floating_label(surface, r.centerx, r.top, lbl, obj.identifier, col_v, alpha, idx * 1.1)

            if dist <= INTERACTION_DISTANCE:
                action = None
                col_b = (130, 210, 255)
                if isinstance(obj, Door):
                    if obj.locked:
                        action, col_b = t("prompt.arrombar"), (255, 175, 85)
                    elif item_name == "PADLOCK" and not obj.open:
                        action, col_b = t("prompt.trancar"), (245, 210, 90)
                    else:
                        action = t("prompt.fechar") if obj.open else t("prompt.abrir")
                elif isinstance(obj, Locker):
                    action = t("prompt.esconder")
                elif isinstance(obj, Generator):
                    if not obj.is_on:
                        action, col_b = t("prompt.ligar"), (245, 210, 85)
                elif isinstance(obj, SecurityTerminal):
                    action = t("prompt.cameras") if power_on else t("prompt.sem_energia")
                elif isinstance(obj, SurveillanceCamera):
                    if obj.broken:
                        action, col_b = t("prompt.consertar"), (255, 165, 85)
                elif isinstance(obj, VentilationDuct):
                    if obj.broken:
                        action, col_b = t("prompt.consertar"), (255, 165, 85)
                    elif vent_cooldown <= 0.0:
                        action = t("prompt.abrir")
                elif obj.collectible:
                    action, col_b = t("prompt.pegar"), (135, 235, 165)

                if action:
                    self._draw_fixed_bottom_prompt(surface, r.centerx, r.bottom, k_inter, action, border_color=col_b)

        # 2. INCINERATOR
        inc = night_manager.incinerator
        if inc is not None and inc.room_ref == visible_room:
            if inc.is_near((px_j, py_j), INTERACTION_DISTANCE) and item_name == "TRASH_BAG":
                r = _zrect(inc.rect)
                self._draw_fixed_bottom_prompt(surface, r.centerx, r.bottom, k_inter, t("prompt.incinerar"), border_color=(255, 165, 80))

        # 3. PHYSICAL TASKS
        for idx, task_item in enumerate(night_manager.physical_tasks):
            if task_item.room_ref != visible_room:
                continue
            if task_item.completed and task_item.task_type != "VALVE":
                continue

            dist = math.hypot(task_item.rect.centerx - px_j, task_item.rect.centery - py_j)
            r = _zrect(task_item.rect)

            if task_item.task_type == "VALVE" and dist <= LABEL_DIST:
                alpha = 255 if dist <= FULL_FADE_DIST else int(255 * (1.0 - (dist - FULL_FADE_DIST) / (LABEL_DIST - FULL_FADE_DIST)))
                if task_item.completed:
                    self._draw_floating_label(surface, r.centerx, r.top, t("prompt.ok"), str(task_item.sequence_order), (120, 230, 145), int(alpha * 0.75), idx * 1.3)
                else:
                    self._draw_floating_label(surface, r.centerx, r.top, t("prompt.valvula"), str(task_item.sequence_order), (255, 190, 90), alpha, idx * 1.3)

            if not task_item.completed and task_item.rect.inflate(30, 30).collidepoint((px_j, py_j)):
                task_actions = {
                    "PANEL": (t("prompt.segurar"), (245, 210, 85)),
                    "DOCUMENT": (t("prompt.pegar"), (150, 225, 255)),
                    "OIL": (t("prompt.limpar"), (145, 235, 175)),
                    "VALVE": (t("prompt.girar"), (255, 180, 90)),
                    "TRASH": (t("prompt.pegar"), (165, 230, 165)),
                }
                act_t, col_t = task_actions.get(task_item.task_type, (t("prompt.usar"), (130, 210, 255)))
                self._draw_fixed_bottom_prompt(surface, r.centerx, r.bottom, k_inter, act_t, border_color=col_t)
