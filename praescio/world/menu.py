import gc
import math
import os
import random
import webbrowser
import pygame
from config import GAME_VERSION, get_resource_path
from world.save_manager import (
    AVAILABLE_RESOLUTIONS, DEFAULT_CONTROLS, CONTROL_ACTION_I18N,
)
from world.sprites import SpriteManager
from world.i18n import (
    AVAILABLE_LANGUAGES, get_language_label, t,
    get_loading_tips, get_devlog_entries,
)

DEVLOG_DIR = get_resource_path("assets", "devlog")


def friendly_key_name(key_code):
    if key_code is None:
        return "..."
    special_map = {
        pygame.K_LSHIFT: "key.lshift",
        pygame.K_RSHIFT: "key.rshift",
        pygame.K_SPACE: "key.space",
        pygame.K_RETURN: "key.return",
        pygame.K_TAB: "key.tab",
        pygame.K_LCTRL: "key.lctrl",
        pygame.K_RCTRL: "key.rctrl",
        pygame.K_LALT: "key.lalt",
        pygame.K_UP: "key.up",
        pygame.K_DOWN: "key.down",
        pygame.K_LEFT: "key.left",
        pygame.K_RIGHT: "key.right",
    }
    if key_code in special_map:
        return t(special_map[key_code])
    return pygame.key.name(key_code).upper()


class LoadingScreen:
    """Manages smooth transitions between Menu / Nights / Death:
    1) FADE_OUT to black.
    2) Memory cleanup (gc.collect + cache clear + map generation).
    3) Black screen with Procedural Survival Tips Carousel + [ CONTINUE ] button.
    4) FADE_IN revealing the loaded shift.
    """

    def __init__(self, sound_system=None):
        self.sound_system = sound_system
        self.active = False
        self.phase = "INACTIVE"  # FADE_OUT -> LOAD -> WAIT -> FADE_IN
        self.alpha = 0.0
        self.title = "NIGHT 1"
        self.subtitle = ""
        self.load_callback = None

        self.current_tips = []
        self.tip_index = 0
        self.carousel_timer = 0.0
        self.TIP_INTERVAL = 4.8

        self._continue_btn_rect = pygame.Rect(0, 0, 220, 46)
        self._left_arrow_rect = pygame.Rect(0, 0, 36, 36)
        self._right_arrow_rect = pygame.Rect(0, 0, 36, 36)
        self._prev_hover = None
        self._black_surf = None
        self._surf_size = (0, 0)

        self.font_title = pygame.font.SysFont("Arial", 30, bold=True)
        self.font_sub = pygame.font.SysFont("Arial", 15, bold=True)
        self.font_tip = pygame.font.SysFont("Arial", 15)
        self.font_btn = pygame.font.SysFont("Arial", 18, bold=True)

    def _play_ui(self, key):
        if self.sound_system is not None:
            self.sound_system.play_ui_sfx(key)

    def start(self, title, subtitle, load_callback, skip_fade_out=False):
        self.active = True
        self.title = title
        self.subtitle = subtitle
        self.load_callback = load_callback
        self.current_tips = get_loading_tips()
        random.shuffle(self.current_tips)
        self.tip_index = 0
        self.carousel_timer = 0.0

        if skip_fade_out:
            self.alpha = 255.0
            self.phase = "LOAD"
        else:
            self.alpha = 0.0
            self.phase = "FADE_OUT"

    @property
    def blocking_game(self):
        return self.active and self.phase in ("FADE_OUT", "LOAD", "WAIT")

    def handle_event(self, event, mouse_pos):
        if not self.active or self.phase != "WAIT":
            return

        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                self._play_ui("UI_CLICK")
                self.phase = "FADE_IN"
            elif event.key == pygame.K_LEFT:
                self._play_ui("UI_CLICK")
                self.tip_index = (self.tip_index - 1) % len(self.current_tips)
                self.carousel_timer = 0.0
            elif event.key == pygame.K_RIGHT:
                self._play_ui("UI_CLICK")
                self.tip_index = (self.tip_index + 1) % len(self.current_tips)
                self.carousel_timer = 0.0

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._continue_btn_rect.collidepoint(mouse_pos):
                self._play_ui("UI_CLICK")
                self.phase = "FADE_IN"
            elif self._left_arrow_rect.collidepoint(mouse_pos):
                self._play_ui("UI_CLICK")
                self.tip_index = (self.tip_index - 1) % len(self.current_tips)
                self.carousel_timer = 0.0
            elif self._right_arrow_rect.collidepoint(mouse_pos):
                self._play_ui("UI_CLICK")
                self.tip_index = (self.tip_index + 1) % len(self.current_tips)
                self.carousel_timer = 0.0

    def update(self, dt, ui_ref=None):
        if not self.active:
            return

        if self.phase == "FADE_OUT":
            self.alpha = min(255.0, self.alpha + (255.0 / 0.55) * dt)
            if self.alpha >= 255.0:
                self.phase = "LOAD"

        elif self.phase == "LOAD":
            if ui_ref is not None:
                ui_ref.clear_shift_caches()
            if self.load_callback is not None:
                self.load_callback()
                self.load_callback = None
            gc.collect()
            self.phase = "WAIT"

        elif self.phase == "WAIT":
            self.carousel_timer += dt
            if self.carousel_timer >= self.TIP_INTERVAL:
                self.carousel_timer = 0.0
                self.tip_index = (self.tip_index + 1) % len(self.current_tips)

        elif self.phase == "FADE_IN":
            self.alpha = max(0.0, self.alpha - (255.0 / 0.55) * dt)
            if self.alpha <= 0.0:
                self.active = False
                self.phase = "INACTIVE"

    def _wrap_lines(self, text, font, max_w):
        words = text.split(" ")
        lines = []
        current = ""
        for w in words:
            test = f"{current} {w}".strip()
            if font.size(test)[0] <= max_w:
                current = test
            else:
                if current:
                    lines.append(current)
                current = w
        if current:
            lines.append(current)
        return lines

    def draw(self, surface, mouse_pos):
        if not self.active:
            return

        sw, sh = surface.get_size()
        if self._black_surf is None or self._surf_size != (sw, sh):
            self._black_surf = pygame.Surface((sw, sh))
            if pygame.display.get_surface() is not None:
                self._black_surf = self._black_surf.convert()
            self._black_surf.fill((8, 9, 12))
            self._surf_size = (sw, sh)

        if self.phase in ("LOAD", "WAIT"):
            surface.fill((8, 9, 12))
        else:
            self._black_surf.set_alpha(int(self.alpha))
            surface.blit(self._black_surf, (0, 0))

        if self.phase != "WAIT":
            self._prev_hover = None
            return

        cx = sw // 2
        title_surf = self.font_title.render(self.title, True, (240, 215, 75))
        surface.blit(title_surf, (cx - title_surf.get_width() // 2, 110))

        if self.subtitle:
            sub_surf = self.font_sub.render(self.subtitle, True, (150, 205, 175))
            surface.blit(sub_surf, (cx - sub_surf.get_width() // 2, 152))

        box_w = min(640, sw - 110)
        box_h = 140
        box_rect = pygame.Rect(cx - box_w // 2, sh // 2 - 65, box_w, box_h)
        pygame.draw.rect(surface, (16, 20, 28), box_rect, border_radius=10)
        pygame.draw.rect(surface, (65, 130, 195), box_rect, width=2, border_radius=10)

        lbl_tip = self.font_sub.render(t("load.nota"), True, (110, 205, 255))
        surface.blit(lbl_tip, (box_rect.x + 20, box_rect.y + 14))

        tip_prog = min(1.0, self.carousel_timer / self.TIP_INTERVAL)
        pygame.draw.rect(surface, (35, 45, 60), (box_rect.right - 120, box_rect.y + 20, 100, 5), border_radius=2)
        pygame.draw.rect(surface, (110, 205, 255), (box_rect.right - 120, box_rect.y + 20, int(100 * tip_prog), 5), border_radius=2)

        tip_txt = self.current_tips[self.tip_index]
        lines = self._wrap_lines(tip_txt, self.font_tip, box_w - 44)
        for idx, line in enumerate(lines[:4]):
            line_surf = self.font_tip.render(line, True, (225, 232, 242))
            surface.blit(line_surf, (box_rect.x + 22, box_rect.y + 44 + idx * 22))

        self._left_arrow_rect = pygame.Rect(box_rect.left - 46, box_rect.centery - 18, 36, 36)
        self._right_arrow_rect = pygame.Rect(box_rect.right + 10, box_rect.centery - 18, 36, 36)
        for arrow_rect, sym in ((self._left_arrow_rect, "<"), (self._right_arrow_rect, ">")):
            hov = arrow_rect.collidepoint(mouse_pos)
            pygame.draw.rect(surface, (38, 48, 65) if hov else (22, 26, 36), arrow_rect, border_radius=6)
            pygame.draw.rect(surface, (120, 185, 240) if hov else (70, 85, 110), arrow_rect, width=1, border_radius=6)
            st = self.font_btn.render(sym, True, (240, 245, 255))
            surface.blit(st, (arrow_rect.centerx - st.get_width() // 2, arrow_rect.centery - st.get_height() // 2))

        self._continue_btn_rect = pygame.Rect(cx - 120, sh - 118, 240, 48)
        hover_c = self._continue_btn_rect.collidepoint(mouse_pos)
        bg_col = (55, 165, 100) if hover_c else (38, 125, 75)
        pygame.draw.rect(surface, bg_col, self._continue_btn_rect, border_radius=8)
        pygame.draw.rect(surface, (160, 250, 190), self._continue_btn_rect, width=2, border_radius=8)
        cont_txt = self.font_btn.render(t("load.continuar"), True, (245, 255, 248))
        surface.blit(
            cont_txt,
            (self._continue_btn_rect.centerx - cont_txt.get_width() // 2,
             self._continue_btn_rect.centery - cont_txt.get_height() // 2),
        )

        cur_hover = None
        if hover_c:
            cur_hover = "CONT"
        elif self._left_arrow_rect.collidepoint(mouse_pos):
            cur_hover = "LEFT"
        elif self._right_arrow_rect.collidepoint(mouse_pos):
            cur_hover = "RIGHT"
        if cur_hover is not None and cur_hover != self._prev_hover:
            self._play_ui("UI_HOVER")
        self._prev_hover = cur_hover


class MenuManager:
    """Main Menu + Settings (Resolution, Language, Audio, Rebindable Controls, Confirmation Popups)
    + About Page (Project, Dual-AI Flow, Map Pipeline, Devlog, clickable GitHub link) + Pause Menu.
    """

    GITHUB_URL = "https://github.com/mateusdossantoscavalheiro-sudo"

    def __init__(self, save_mgr, sound_system=None, updater=None):
        self.save_mgr = save_mgr
        self.sound_system = sound_system
        self.updater = updater
        self.current_screen = "MAIN"       # "MAIN", "SETTINGS", "ABOUT"
        self.settings_origin = "MAIN"      # "MAIN" or "PAUSE"
        self.settings_tab = "GENERAL"      # "GENERAL" or "CONTROLS"
        self.about_tab = "PROJECT"         # "PROJECT", "AI", "MAPS", "DEVLOG"
        self.expanded_devlog = "v1.2"
        self.devlog_scroll = 0
        self._devlog_scroll_max = 0
        self._devlog_img_cache = {}

        self.draft_cfg = self.save_mgr.clone_current_config()
        self.pending_changes = False
        self.recording_key_action = None
        self.dragging_slider = None

        self.popup = None

        self.font_logo = pygame.font.SysFont("Arial", 38, bold=True)
        self.font_sub = pygame.font.SysFont("Arial", 14, bold=True)
        self.font_btn = pygame.font.SysFont("Arial", 16, bold=True)
        self.font_text = pygame.font.SysFont("Arial", 14)
        self.font_mono = pygame.font.SysFont("Consolas", 12, bold=True)

        self._active_buttons = []
        self._slider_rects = {}
        self._control_rects = {}
        self._github_link_rect = None
        self._anim_wave = 0.0
        self._prev_hover = None
        self._prev_ui_context = None

    def _play_ui(self, key):
        if self.sound_system is not None:
            self.sound_system.play_ui_sfx(key)

    def open_settings(self, origin="MAIN"):
        self.settings_origin = origin
        self.current_screen = "SETTINGS"
        self.settings_tab = "GENERAL"
        self.draft_cfg = self.save_mgr.clone_current_config()
        self.pending_changes = False
        self.recording_key_action = None
        self.popup = None

    def _mark_dirty(self):
        self.pending_changes = (self.draft_cfg != self.save_mgr.config)

    def open_confirm_popup(self, message, buttons):
        self.popup = {"message": message, "buttons": buttons, "rects": []}

    def update(self, dt):
        self._anim_wave += dt

    # =========================================================================
    # EVENT HANDLING
    # =========================================================================

    def handle_event(self, event, mouse_pos, callbacks, pause_mode=False):
        if self.recording_key_action is not None:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.recording_key_action = None
                elif event.key not in (pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4, pygame.K_F5):
                    old_key = self.draft_cfg["controls"][self.recording_key_action]
                    for act_k, val_k in self.draft_cfg["controls"].items():
                        if val_k == event.key and act_k != self.recording_key_action:
                            self.draft_cfg["controls"][act_k] = old_key
                    self.draft_cfg["controls"][self.recording_key_action] = event.key
                    self.recording_key_action = None
                    self._mark_dirty()
                    self._play_ui("UI_CLICK")
            return

        if self.popup is not None:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._play_ui("UI_CLICK")
                self.popup = None
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for btn_r, cb in self.popup.get("rects", []):
                    if btn_r.collidepoint(mouse_pos):
                        self._play_ui("UI_CLICK")
                        self.popup = None
                        cb()
                        return
            return

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging_slider = None

        if event.type == pygame.MOUSEMOTION and self.dragging_slider is not None:
            self._update_slider_value(self.dragging_slider, mouse_pos[0])
            return

        if event.type == pygame.MOUSEWHEEL and self.current_screen == "ABOUT" and self.about_tab == "DEVLOG":
            self.devlog_scroll = max(0, min(self._devlog_scroll_max, self.devlog_scroll - event.y * 36))
            return

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if pause_mode and self.current_screen != "SETTINGS":
                callbacks["on_resume_pause"]()
                return
            if self.current_screen == "ABOUT":
                self.current_screen = "MAIN"
                return
            if self.current_screen == "SETTINGS":
                self._try_exit_settings(callbacks, pause_mode)
                return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.current_screen == "SETTINGS" and self.settings_tab == "GENERAL":
                for vol_key, bar_r in self._slider_rects.items():
                    if bar_r.inflate(8, 10).collidepoint(mouse_pos):
                        self._play_ui("UI_CLICK")
                        self.dragging_slider = vol_key
                        self._update_slider_value(vol_key, mouse_pos[0])
                        return

            if self.current_screen == "SETTINGS" and self.settings_tab == "CONTROLS":
                for ctrl_key, ctrl_r in self._control_rects.items():
                    if ctrl_r.collidepoint(mouse_pos):
                        self._play_ui("UI_CLICK")
                        self.recording_key_action = ctrl_key
                        return

            if self.current_screen == "ABOUT" and self._github_link_rect and self._github_link_rect.collidepoint(mouse_pos):
                self._play_ui("UI_CLICK")
                try:
                    webbrowser.open(self.GITHUB_URL)
                except Exception:
                    pass
                return

            for btn_r, enabled, action_cb in self._active_buttons:
                if enabled and btn_r.collidepoint(mouse_pos):
                    self._play_ui("UI_CLICK")
                    action_cb()
                    return

    def _update_slider_value(self, key, mouse_x):
        r = self._slider_rects.get(key)
        if r is None:
            return
        pct = max(0.0, min(1.0, (mouse_x - r.x) / max(1, r.width)))
        self.draft_cfg[key] = int(round(pct * 100))
        self._mark_dirty()

    def _try_exit_settings(self, callbacks, pause_mode):
        def exit_without_saving():
            self.draft_cfg = self.save_mgr.clone_current_config()
            self.pending_changes = False
            self.current_screen = "PAUSE" if (pause_mode or self.settings_origin == "PAUSE") else "MAIN"

        def apply_and_exit():
            callbacks["on_apply_settings"](self.draft_cfg)
            self.pending_changes = False
            self.current_screen = "PAUSE" if (pause_mode or self.settings_origin == "PAUSE") else "MAIN"

        if self.pending_changes:
            self.open_confirm_popup(
                t("cfg.confirm_sair"),
                [
                    (t("cfg.btn_aplicar_sair"), (50, 160, 95), apply_and_exit),
                    (t("cfg.btn_descartar"), (185, 65, 65), exit_without_saving),
                    (t("menu.btn_cancelar"), (70, 80, 98), lambda: None),
                ],
            )
        else:
            exit_without_saving()

    # =========================================================================
    # SCREEN RENDERING
    # =========================================================================

    def _draw_menu_background(self, surface):
        sw, sh = surface.get_size()
        surface.fill((12, 14, 20))
        step = 48
        offset = int((self._anim_wave * 12) % step)
        for x in range(-step + offset, sw, step):
            pygame.draw.line(surface, (20, 24, 34), (x, 0), (x, sh), width=1)
        for y in range(-step + offset, sh, step):
            pygame.draw.line(surface, (20, 24, 34), (0, y), (sw, y), width=1)

        pulse_r = int(110 + 18 * math.sin(self._anim_wave * 1.8))
        pygame.draw.circle(surface, (28, 40, 56), (sw // 2, 115), pulse_r, width=1)

    def _add_button(self, surface, rect, text, mouse_pos, callback, enabled=True, base_color=(32, 40, 54), accent_color=(75, 155, 225)):
        hover = enabled and rect.collidepoint(mouse_pos) and self.popup is None and self.recording_key_action is None
        if not enabled:
            bg = (22, 24, 30)
            border = (50, 54, 65)
            txt_col = (105, 110, 122)
        elif hover:
            bg = tuple(min(255, c + 22) for c in base_color)
            border = accent_color
            txt_col = (250, 252, 255)
        else:
            bg = base_color
            border = tuple(max(40, int(c * 0.72)) for c in accent_color)
            txt_col = (225, 232, 242)

        pygame.draw.rect(surface, bg, rect, border_radius=7)
        pygame.draw.rect(surface, border, rect, width=2, border_radius=7)
        txt_surf = self.font_btn.render(text, True, txt_col)
        surface.blit(txt_surf, (rect.centerx - txt_surf.get_width() // 2, rect.centery - txt_surf.get_height() // 2))
        self._active_buttons.append((rect, enabled, callback))

    def draw(self, surface, mouse_pos, callbacks, global_agent=None, pause_mode=False):
        self._active_buttons.clear()
        self._slider_rects.clear()
        self._control_rects.clear()
        self._github_link_rect = None

        sw, sh = surface.get_size()

        if pause_mode and self.current_screen != "SETTINGS":
            self._draw_pause_menu(surface, sw, sh, mouse_pos, callbacks)
        elif self.current_screen == "MAIN":
            self._draw_main(surface, sw, sh, mouse_pos, callbacks, global_agent)
        elif self.current_screen == "SETTINGS":
            self._draw_settings(surface, sw, sh, mouse_pos, callbacks, pause_mode)
        elif self.current_screen == "ABOUT":
            self._draw_about(surface, sw, sh, mouse_pos)

        if self.popup is not None:
            self._draw_confirm_popup(surface, sw, sh, mouse_pos)

        self._update_hover_sound(mouse_pos, pause_mode)

    def _update_hover_sound(self, mouse_pos, pause_mode):
        cur_ctx = (self.current_screen, self.settings_tab, pause_mode, self.popup is not None)
        cur_hover = None

        if self.popup is not None:
            for idx, (btn_r, _) in enumerate(self.popup.get("rects", [])):
                if btn_r.collidepoint(mouse_pos):
                    cur_hover = ("POPUP", idx)
                    break
        elif self.recording_key_action is None:
            for idx, (btn_r, enabled, _) in enumerate(self._active_buttons):
                if enabled and btn_r.collidepoint(mouse_pos):
                    cur_hover = ("BTN", idx, btn_r.x, btn_r.y)
                    break
            if cur_hover is None and self.current_screen == "SETTINGS" and self.settings_tab == "CONTROLS":
                for ctrl_key, ctrl_r in self._control_rects.items():
                    if ctrl_r.collidepoint(mouse_pos):
                        cur_hover = ("CTRL", ctrl_key)
                        break
            if cur_hover is None and self.current_screen == "ABOUT" and self._github_link_rect:
                if self._github_link_rect.collidepoint(mouse_pos):
                    cur_hover = ("GITHUB",)

        if cur_ctx == self._prev_ui_context:
            if cur_hover is not None and cur_hover != self._prev_hover:
                self._play_ui("UI_HOVER")

        self._prev_ui_context = cur_ctx
        self._prev_hover = cur_hover

    def _draw_main(self, surface, sw, sh, mouse_pos, callbacks, global_agent):
        self._draw_menu_background(surface)
        cx = sw // 2

        logo_surf = self.font_logo.render("PRAESCIO", True, (235, 65, 90))
        surface.blit(logo_surf, (cx - logo_surf.get_width() // 2, 54))

        sub_surf = self.font_sub.render(t("menu.subtitulo"), True, (135, 195, 235))
        surface.blit(sub_surf, (cx - sub_surf.get_width() // 2, 102))

        has_save = self.save_mgr.has_active_save()
        saved_night = self.save_mgr.load_saved_night()
        ai_gen = global_agent.learned_generations if (global_agent and global_agent.created) else 0
        status_str = (
            t("menu.status_save", noite=saved_night, ger=ai_gen)
            if has_save else t("menu.status_sem_save", ger=ai_gen)
        )
        st_surf = self.font_mono.render(status_str, True, (230, 205, 105) if has_save else (150, 160, 178))
        surface.blit(st_surf, (cx - st_surf.get_width() // 2, 132))

        bw, bh = 280, 44
        spacing = 11
        y0 = 172

        def confirm_new_game():
            self.open_confirm_popup(
                t("menu.confirm_novo_jogo"),
                [
                    (t("menu.btn_iniciar_novo"), (200, 55, 70), callbacks["on_new_game"]),
                    (t("menu.btn_cancelar"), (70, 80, 98), lambda: None),
                ],
            )

        def confirm_reset_run():
            self.open_confirm_popup(
                t("menu.confirm_reset"),
                [
                    (t("menu.btn_resetar"), (215, 130, 45), callbacks["on_reset_run"]),
                    (t("menu.btn_cancelar"), (70, 80, 98), lambda: None),
                ],
            )

        def confirm_quit():
            self.open_confirm_popup(
                t("menu.confirm_quitar"),
                [
                    (t("menu.btn_sair"), (195, 55, 65), callbacks["on_quit"]),
                    (t("menu.btn_cancelar"), (70, 80, 98), lambda: None),
                ],
            )

        cont_label = t("menu.continuar_noite", noite=saved_night) if has_save else t("menu.continuar_sem_save")
        items = [
            (t("menu.novo_jogo"), True, confirm_new_game, (44, 30, 38), (235, 80, 100)),
            (cont_label, has_save, callbacks["on_continue"], (28, 52, 42), (80, 220, 140)),
            (t("menu.resetar_run"), has_save, confirm_reset_run, (48, 38, 28), (230, 165, 65)),
            (t("menu.configuracoes"), True, lambda: self.open_settings("MAIN"), (30, 40, 56), (95, 175, 240)),
            (t("menu.sobre_projeto"), True, lambda: (setattr(self, "current_screen", "ABOUT"), setattr(self, "about_tab", "PROJECT")), (30, 40, 56), (145, 140, 235)),
            (t("menu.quitar"), True, confirm_quit, (42, 28, 32), (200, 75, 80)),
        ]

        for idx, (lbl, enabled, cb, c_base, c_acc) in enumerate(items):
            r = pygame.Rect(cx - bw // 2, y0 + idx * (bh + spacing), bw, bh)
            self._add_button(surface, r, lbl, mouse_pos, cb, enabled=enabled, base_color=c_base, accent_color=c_acc)

        footer = self.font_mono.render(t("menu.rodape"), True, (105, 115, 135))
        surface.blit(footer, (cx - footer.get_width() // 2, sh - 26))

        ver_surf = self.font_mono.render(f"v{GAME_VERSION}", True, (125, 138, 158))
        surface.blit(ver_surf, (sw - ver_surf.get_width() - 16, sh - 26))

        if self.updater and self.updater.available:
            upd_label = t("menu.nova_versao", ver=self.updater.latest_version)
            upd_r = pygame.Rect(sw - 340, sh - 64, 324, 30)
            self._add_button(
                surface, upd_r, upd_label, mouse_pos, self.updater.open_download,
                base_color=(28, 66, 48), accent_color=(95, 235, 155),
            )

    def _draw_settings(self, surface, sw, sh, mouse_pos, callbacks, pause_mode):
        self._draw_menu_background(surface)
        cx = sw // 2

        panel_w = min(740, sw - 36)
        panel_h = sh - 44
        px = cx - panel_w // 2
        py = 22
        pygame.draw.rect(surface, (18, 22, 30), (px, py, panel_w, panel_h), border_radius=10)
        pygame.draw.rect(surface, (75, 145, 215), (px, py, panel_w, panel_h), width=2, border_radius=10)

        tit = self.font_btn.render(t("cfg.titulo"), True, (235, 240, 250))
        surface.blit(tit, (px + 22, py + 16))

        tab1_r = pygame.Rect(px + panel_w - 310, py + 11, 140, 30)
        tab2_r = pygame.Rect(px + panel_w - 160, py + 11, 140, 30)
        self._add_button(
            surface, tab1_r, t("cfg.aba_geral"), mouse_pos,
            lambda: setattr(self, "settings_tab", "GENERAL"),
            base_color=(42, 75, 110) if self.settings_tab == "GENERAL" else (26, 32, 44),
            accent_color=(110, 200, 255),
        )
        self._add_button(
            surface, tab2_r, t("cfg.aba_controles"), mouse_pos,
            lambda: setattr(self, "settings_tab", "CONTROLS"),
            base_color=(42, 75, 110) if self.settings_tab == "CONTROLS" else (26, 32, 44),
            accent_color=(110, 200, 255),
        )
        pygame.draw.line(surface, (50, 62, 82), (px + 16, py + 50), (px + panel_w - 16, py + 50), width=1)

        if self.settings_tab == "GENERAL":
            self._draw_general_settings_tab(surface, px, py + 66, panel_w, mouse_pos)
        else:
            self._draw_controls_settings_tab(surface, px, py + 58, panel_w, panel_h, mouse_pos)

        ry = py + panel_h - 52
        pygame.draw.line(surface, (50, 62, 82), (px + 16, ry - 10), (px + panel_w - 16, ry - 10), width=1)

        if self.pending_changes:
            av = self.font_mono.render(t("cfg.pendentes"), True, (245, 195, 80))
            surface.blit(av, (px + 22, ry + 12))
        else:
            av = self.font_mono.render(t("cfg.sincronizadas"), True, (120, 195, 145))
            surface.blit(av, (px + 22, ry + 12))

        def apply_now():
            callbacks["on_apply_settings"](self.draft_cfg)
            self.pending_changes = False

        apply_r = pygame.Rect(px + panel_w - 280, ry, 128, 38)
        back_r = pygame.Rect(px + panel_w - 140, ry, 120, 38)

        self._add_button(
            surface, apply_r, t("cfg.aplicar"), mouse_pos, apply_now,
            enabled=self.pending_changes,
            base_color=(42, 115, 68), accent_color=(95, 235, 145),
        )
        self._add_button(
            surface, back_r, t("cfg.voltar"), mouse_pos,
            lambda: self._try_exit_settings(callbacks, pause_mode),
            base_color=(46, 52, 68), accent_color=(165, 185, 215),
        )

    def _draw_general_settings_tab(self, surface, px, y_start, panel_w, mouse_pos):
        cy = y_start
        # 1. Resolution selector
        lbl_res = self.font_btn.render(t("cfg.resolucao"), True, (215, 225, 240))
        surface.blit(lbl_res, (px + 28, cy + 8))

        res_idx = self.draft_cfg["resolution_index"]
        res_name = t(f"res.{res_idx}")

        def prev_res():
            self.draft_cfg["resolution_index"] = (self.draft_cfg["resolution_index"] - 1) % len(AVAILABLE_RESOLUTIONS)
            self._mark_dirty()

        def next_res():
            self.draft_cfg["resolution_index"] = (self.draft_cfg["resolution_index"] + 1) % len(AVAILABLE_RESOLUTIONS)
            self._mark_dirty()

        bx_ctrl = px + 300
        self._add_button(surface, pygame.Rect(bx_ctrl, cy, 38, 36), "<", mouse_pos, prev_res)
        res_box = pygame.Rect(bx_ctrl + 44, cy, 260, 36)
        pygame.draw.rect(surface, (26, 32, 44), res_box, border_radius=6)
        pygame.draw.rect(surface, (85, 130, 185), res_box, width=1, border_radius=6)
        nr_surf = self.font_sub.render(res_name, True, (245, 220, 110))
        surface.blit(nr_surf, (res_box.centerx - nr_surf.get_width() // 2, res_box.centery - nr_surf.get_height() // 2))
        self._add_button(surface, pygame.Rect(res_box.right + 6, cy, 38, 36), ">", mouse_pos, next_res)

        prop_hint = self.font_mono.render(t("cfg.dica_prop"), True, (135, 165, 195))
        surface.blit(prop_hint, (px + 28, cy + 44))
        cy += 78

        # 2. Language selector (English / Português (BR) / Español)
        lbl_lang = self.font_btn.render(t("cfg.idioma"), True, (215, 225, 240))
        surface.blit(lbl_lang, (px + 28, cy + 8))

        cur_code = self.draft_cfg.get("language", "en")
        lang_codes = [c for c, _ in AVAILABLE_LANGUAGES]
        lang_idx = lang_codes.index(cur_code) if cur_code in lang_codes else 0

        def prev_lang():
            self.draft_cfg["language"] = lang_codes[(lang_idx - 1) % len(lang_codes)]
            self._mark_dirty()

        def next_lang():
            self.draft_cfg["language"] = lang_codes[(lang_idx + 1) % len(lang_codes)]
            self._mark_dirty()

        self._add_button(surface, pygame.Rect(bx_ctrl, cy, 38, 36), "<", mouse_pos, prev_lang)
        lang_box = pygame.Rect(bx_ctrl + 44, cy, 260, 36)
        pygame.draw.rect(surface, (26, 32, 44), lang_box, border_radius=6)
        pygame.draw.rect(surface, (85, 130, 185), lang_box, width=1, border_radius=6)
        nl_surf = self.font_sub.render(get_language_label(cur_code), True, (130, 235, 180))
        surface.blit(nl_surf, (lang_box.centerx - nl_surf.get_width() // 2, lang_box.centery - nl_surf.get_height() // 2))
        self._add_button(surface, pygame.Rect(lang_box.right + 6, cy, 38, 36), ">", mouse_pos, next_lang)
        cy += 58

        # 3. Volume sliders (Master, Music, SFX)
        volumes = [
            ("master_volume", t("cfg.vol_geral")),
            ("music_volume", t("cfg.vol_musica")),
            ("sfx_volume", t("cfg.vol_sfx")),
        ]
        for vol_key, vol_label in volumes:
            val_v = self.draft_cfg[vol_key]
            lv_surf = self.font_btn.render(vol_label, True, (215, 225, 240))
            surface.blit(lv_surf, (px + 28, cy + 2))

            def adjust(k=vol_key, delta=0):
                self.draft_cfg[k] = max(0, min(100, self.draft_cfg[k] + delta))
                self._mark_dirty()

            self._add_button(surface, pygame.Rect(bx_ctrl, cy - 2, 32, 30), "-", mouse_pos, lambda k=vol_key: adjust(k, -5))
            bar_r = pygame.Rect(bx_ctrl + 40, cy + 6, 230, 14)
            self._slider_rects[vol_key] = bar_r
            pygame.draw.rect(surface, (28, 34, 46), bar_r, border_radius=7)
            fill_w = int((val_v / 100.0) * bar_r.width)
            if fill_w > 0:
                pygame.draw.rect(surface, (75, 195, 140), (bar_r.x, bar_r.y, fill_w, bar_r.height), border_radius=7)
            pygame.draw.rect(surface, (110, 145, 180), bar_r, width=1, border_radius=7)
            pygame.draw.circle(surface, (240, 250, 245), (bar_r.x + fill_w, bar_r.centery), 8)

            self._add_button(surface, pygame.Rect(bar_r.right + 8, cy - 2, 32, 30), "+", mouse_pos, lambda k=vol_key: adjust(k, +5))
            pv_surf = self.font_mono.render(f"{val_v:3d}%", True, (235, 240, 245))
            surface.blit(pv_surf, (bar_r.right + 48, cy + 6))
            cy += 54

    def _draw_controls_settings_tab(self, surface, px, y_start, panel_w, panel_h, mouse_pos):
        if self.recording_key_action is not None:
            blink = (int(self._anim_wave * 4.5) % 2 == 0)
            warn_col = (255, 215, 75) if blink else (255, 130, 85)
            m_surf = self.font_sub.render(t("cfg.gravando_tecla"), True, warn_col)
            surface.blit(m_surf, (px + 24, y_start))
        else:
            m_surf = self.font_mono.render(t("cfg.dica_controles"), True, (150, 180, 210))
            surface.blit(m_surf, (px + 24, y_start + 2))

        def reset_controls():
            self.draft_cfg["controls"] = dict(DEFAULT_CONTROLS)
            self._mark_dirty()

        self._add_button(
            surface, pygame.Rect(px + panel_w - 190, y_start - 4, 168, 26),
            t("cfg.restaurar_padrao"), mouse_pos, reset_controls,
            base_color=(45, 42, 56), accent_color=(175, 155, 230),
        )

        col_w = (panel_w - 56) // 2
        y_grid = y_start + 32
        row_h = 38

        for idx, (action_key, i18n_key) in enumerate(CONTROL_ACTION_I18N):
            col = idx % 2
            row = idx // 2
            lx = px + 22 + col * (col_w + 14)
            ly = y_grid + row * row_h

            pygame.draw.rect(surface, (24, 29, 39), (lx, ly, col_w, 32), border_radius=5)
            a_surf = self.font_text.render(t(i18n_key), True, (215, 222, 235))
            surface.blit(a_surf, (lx + 10, ly + 7))

            recording_this = (self.recording_key_action == action_key)
            key_r = pygame.Rect(lx + col_w - 114, ly + 3, 108, 26)
            self._control_rects[action_key] = key_r

            hov = key_r.collidepoint(mouse_pos) and self.recording_key_action is None
            if recording_this:
                k_bg = (95, 65, 22)
                k_bd = (255, 210, 70)
                k_txt = "" if (int(self._anim_wave * 5) % 2 == 0) else "..."
            else:
                k_bg = (46, 58, 78) if hov else (34, 42, 58)
                k_bd = (120, 190, 245) if hov else (75, 95, 125)
                k_txt = friendly_key_name(self.draft_cfg["controls"].get(action_key))

            pygame.draw.rect(surface, k_bg, key_r, border_radius=5)
            pygame.draw.rect(surface, k_bd, key_r, width=2 if recording_this else 1, border_radius=5)
            if recording_this:
                k_surf = self.font_mono.render(k_txt, True, (255, 230, 120))
                surface.blit(k_surf, (key_r.centerx - k_surf.get_width() // 2, key_r.centery - k_surf.get_height() // 2))
            else:
                key_code = self.draft_cfg["controls"].get(action_key)
                k_icon = SpriteManager.get_key_icon(key_code, 22) if key_code is not None else None
                if k_icon is not None:
                    surface.blit(k_icon, (key_r.centerx - k_icon.get_width() // 2, key_r.centery - k_icon.get_height() // 2))
                else:
                    k_surf = self.font_mono.render(k_txt, True, (235, 242, 255))
                    surface.blit(k_surf, (key_r.centerx - k_surf.get_width() // 2, key_r.centery - k_surf.get_height() // 2))

    def _draw_about(self, surface, sw, sh, mouse_pos):
        self._draw_menu_background(surface)
        cx = sw // 2
        pw = min(880, sw - 40)
        ph = sh - 44
        px = cx - pw // 2
        py = 22

        pygame.draw.rect(surface, (18, 22, 30), (px, py, pw, ph), border_radius=10)
        pygame.draw.rect(surface, (135, 120, 230), (px, py, pw, ph), width=2, border_radius=10)

        tit = self.font_btn.render(t("sobre.titulo"), True, (245, 215, 95))
        surface.blit(tit, (px + 22, py + 16))

        tabs = [
            ("PROJECT", t("sobre.aba_projeto")),
            ("AI", t("sobre.aba_ias")),
            ("MAPS", t("sobre.aba_mapas")),
            ("DEVLOG", t("sobre.aba_devlog")),
        ]
        tab_w = 118
        tab_gap = 8
        tabs_x = px + pw - (len(tabs) * tab_w + (len(tabs) - 1) * tab_gap) - 18
        for idx, (tab_key, tab_lbl) in enumerate(tabs):
            tab_r = pygame.Rect(tabs_x + idx * (tab_w + tab_gap), py + 11, tab_w, 30)
            active = (self.about_tab == tab_key)
            self._add_button(
                surface, tab_r, tab_lbl, mouse_pos,
                lambda c=tab_key: setattr(self, "about_tab", c),
                base_color=(62, 52, 108) if active else (26, 32, 44),
                accent_color=(175, 160, 255) if active else (110, 140, 185),
            )

        pygame.draw.line(surface, (55, 62, 85), (px + 18, py + 48), (px + pw - 18, py + 48), width=1)

        if self.about_tab == "PROJECT":
            self._draw_about_project(surface, px, py, pw, ph, mouse_pos)
        elif self.about_tab == "AI":
            self._draw_about_ai(surface, px, py, pw, ph)
        elif self.about_tab == "MAPS":
            self._draw_about_maps(surface, px, py, pw, ph)
        elif self.about_tab == "DEVLOG":
            self._draw_about_devlog(surface, px, py, pw, ph, mouse_pos)

        git_r = pygame.Rect(px + 24, py + ph - 54, 415, 38)
        self._github_link_rect = git_r
        hov_g = git_r.collidepoint(mouse_pos) and self.popup is None
        pygame.draw.rect(surface, (36, 52, 78) if hov_g else (26, 34, 50), git_r, border_radius=7)
        pygame.draw.rect(surface, (115, 200, 255) if hov_g else (75, 125, 175), git_r, width=2, border_radius=7)
        git_surf = self.font_mono.render(t("sobre.github"), True, (150, 225, 255))
        surface.blit(git_surf, (git_r.centerx - git_surf.get_width() // 2, git_r.centery - git_surf.get_height() // 2))

        self._add_button(
            surface, pygame.Rect(px + pw - 144, py + ph - 54, 120, 38),
            t("cfg.voltar"), mouse_pos, lambda: setattr(self, "current_screen", "MAIN"),
        )

    def _draw_about_project(self, surface, px, py, pw, ph, mouse_pos):
        blocks = [
            (t("sobre.proj_h1"), (115, 210, 255), [
                t("sobre.proj_b1_1"),
                t("sobre.proj_b1_2"),
                t("sobre.proj_b1_3"),
                t("sobre.proj_b1_4"),
            ]),
            (t("sobre.proj_h2"), (130, 235, 165), [
                t("sobre.proj_b2_1"),
                t("sobre.proj_b2_2"),
                t("sobre.proj_b2_3"),
                t("sobre.proj_b2_4"),
            ]),
            (t("sobre.proj_h3"), (245, 185, 110), [
                t("sobre.proj_b3_1"),
                t("sobre.proj_b3_2"),
            ]),
        ]
        cy = py + 66
        for header, h_col, lines in blocks:
            surface.blit(self.font_sub.render(header, True, h_col), (px + 26, cy))
            cy += 22
            for line in lines:
                surface.blit(self.font_text.render(line, True, (218, 225, 236)), (px + 28, cy))
                cy += 21
            cy += 16

    def _draw_animated_arrow(self, surface, p1, p2, color, phase_offset=0.0):
        pygame.draw.line(surface, color, p1, p2, width=2)
        ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        size = 7
        a1 = (p2[0] - size * math.cos(ang - 0.45), p2[1] - size * math.sin(ang - 0.45))
        a2 = (p2[0] - size * math.cos(ang + 0.45), p2[1] - size * math.sin(ang + 0.45))
        pygame.draw.polygon(surface, color, [p2, a1, a2])
        frac = (self._anim_wave * 0.65 + phase_offset) % 1.0
        dot_x = int(p1[0] + (p2[0] - p1[0]) * frac)
        dot_y = int(p1[1] + (p2[1] - p1[1]) * frac)
        pygame.draw.circle(surface, (255, 250, 210), (dot_x, dot_y), 3)

    def _draw_about_ai(self, surface, px, py, pw, ph):
        diag = pygame.Rect(px + 24, py + 60, pw - 48, 178)
        pygame.draw.rect(surface, (13, 16, 23), diag, border_radius=8)
        pygame.draw.rect(surface, (55, 72, 98), diag, width=1, border_radius=8)

        diag_title = self.font_mono.render(t("sobre.ia_titulo"), True, (150, 205, 255))
        surface.blit(diag_title, (diag.x + 14, diag.y + 8))

        nw, nh, gap = 192, 54, 46
        tot_w = nw * 3 + gap * 2
        x0 = diag.centerx - tot_w // 2
        nodes = [
            (x0, diag.y + 38, nw, nh, t("sobre.ia_n1_t"), t("sobre.ia_n1_s"), (65, 165, 235)),
            (x0 + nw + gap, diag.y + 38, nw, nh, t("sobre.ia_n2_t"), t("sobre.ia_n2_s"), (235, 155, 65)),
            (x0 + (nw + gap) * 2, diag.y + 38, nw, nh, t("sobre.ia_n3_t"), t("sobre.ia_n3_s"), (235, 75, 95)),
            (x0 + nw + gap, diag.y + 114, nw, 50, t("sobre.ia_n4_t"), t("sobre.ia_n4_s"), (140, 225, 130)),
        ]
        for nx, ny, w_n, h_n, t1, t2, color in nodes:
            pulse = 0.7 + 0.3 * math.sin(self._anim_wave * 2.5 + nx * 0.02)
            col_b = tuple(min(255, int(c * pulse)) for c in color)
            pygame.draw.rect(surface, (22, 27, 38), (nx, ny, w_n, h_n), border_radius=6)
            pygame.draw.rect(surface, col_b, (nx, ny, w_n, h_n), width=2, border_radius=6)
            s1 = self.font_mono.render(t1, True, color)
            s2 = self.font_mono.render(t2, True, (205, 212, 225))
            surface.blit(s1, (nx + w_n // 2 - s1.get_width() // 2, ny + 9))
            surface.blit(s2, (nx + w_n // 2 - s2.get_width() // 2, ny + 28))

        y_mid = diag.y + 38 + nh // 2
        self._draw_animated_arrow(surface, (x0 + nw + 2, y_mid), (x0 + nw + gap - 2, y_mid), (95, 185, 245), 0.0)
        self._draw_animated_arrow(surface, (x0 + nw * 2 + gap + 2, y_mid), (x0 + (nw + gap) * 2 - 2, y_mid), (245, 165, 85), 0.33)
        self._draw_animated_arrow(surface, (x0 + (nw + gap) * 2 + nw // 2, diag.y + 38 + nh + 2), (x0 + nw * 2 + gap + 2, diag.y + 139), (235, 90, 110), 0.66)
        self._draw_animated_arrow(surface, (x0 + nw + gap + nw // 2, diag.y + 114), (x0 + nw + gap + nw // 2, diag.y + 38 + nh + 2), (140, 225, 130), 0.2)

        cy = diag.bottom + 14
        items = [
            (t("sobre.ia_h1"), (245, 175, 95), t("sobre.ia_d1")),
            (t("sobre.ia_h2"), (140, 225, 130), t("sobre.ia_d2")),
            (t("sobre.ia_h3"), (135, 205, 255), t("sobre.ia_d3")),
        ]
        for header, h_col, desc in items:
            surface.blit(self.font_sub.render(header, True, h_col), (px + 26, cy))
            cy += 20
            for line in self._wrap_about_text(desc, pw - 56):
                surface.blit(self.font_text.render(line, True, (218, 225, 236)), (px + 28, cy))
                cy += 19
            cy += 6

    def _draw_about_maps(self, surface, px, py, pw, ph):
        diag = pygame.Rect(px + 24, py + 60, pw - 48, 178)
        pygame.draw.rect(surface, (13, 16, 23), diag, border_radius=8)
        pygame.draw.rect(surface, (55, 72, 98), diag, width=1, border_radius=8)

        diag_title = self.font_mono.render(t("sobre.map_titulo"), True, (150, 205, 255))
        surface.blit(diag_title, (diag.x + 14, diag.y + 8))

        ew, eh, gap = 160, 56, 36
        tot_w = ew * 4 + gap * 3
        x0 = diag.centerx - tot_w // 2
        stages = [
            (x0, diag.y + 42, ew, eh, t("sobre.map_e1_t"), t("sobre.map_e1_s"), (115, 195, 245)),
            (x0 + ew + gap, diag.y + 42, ew, eh, t("sobre.map_e2_t"), t("sobre.map_e2_s"), (175, 155, 245)),
            (x0 + (ew + gap) * 2, diag.y + 42, ew, eh, t("sobre.map_e3_t"), t("sobre.map_e3_s"), (125, 230, 155)),
            (x0 + (ew + gap) * 3, diag.y + 42, ew, eh, t("sobre.map_e4_t"), t("sobre.map_e4_s"), (245, 195, 95)),
        ]
        for idx, (ex, ey, w_e, h_e, t1, t2, color) in enumerate(stages):
            active = (int(self._anim_wave * 1.4) % 4) == idx
            bg = (30, 38, 54) if active else (22, 27, 38)
            pygame.draw.rect(surface, bg, (ex, ey, w_e, h_e), border_radius=6)
            pygame.draw.rect(surface, color, (ex, ey, w_e, h_e), width=2 if active else 1, border_radius=6)
            s1 = self.font_mono.render(t1, True, color)
            s2 = self.font_mono.render(t2, True, (205, 212, 225))
            surface.blit(s1, (ex + w_e // 2 - s1.get_width() // 2, ey + 11))
            surface.blit(s2, (ex + w_e // 2 - s2.get_width() // 2, ey + 31))
            if idx < len(stages) - 1:
                self._draw_animated_arrow(surface, (ex + w_e + 2, ey + h_e // 2), (ex + w_e + gap - 2, ey + h_e // 2), (120, 175, 220), idx * 0.25)

        gy = diag.y + 116
        lbl_bfs = self.font_mono.render(t("sobre.map_bfs"), True, (140, 225, 165))
        bfs_w = lbl_bfs.get_width() + 14 + 14 * 18
        gx = diag.centerx - bfs_w // 2
        surface.blit(lbl_bfs, (gx, gy + 14))
        bfs_step = int(self._anim_wave * 4.5) % 14
        for c in range(14):
            rx = gx + lbl_bfs.get_width() + 14 + c * 18
            reached = c <= bfs_step
            pygame.draw.rect(surface, (55, 185, 120) if reached else (30, 36, 48), (rx, gy + 10, 14, 22), border_radius=3)
            pygame.draw.rect(surface, (90, 130, 160), (rx, gy + 10, 14, 22), width=1, border_radius=3)

        cy = diag.bottom + 14
        items = [
            (t("sobre.map_h1"), (115, 195, 245), t("sobre.map_d1")),
            (t("sobre.map_h2"), (175, 155, 245), t("sobre.map_d2")),
            (t("sobre.map_h3"), (125, 230, 155), t("sobre.map_d3")),
        ]
        for header, h_col, desc in items:
            surface.blit(self.font_sub.render(header, True, h_col), (px + 26, cy))
            cy += 20
            for line in self._wrap_about_text(desc, pw - 56):
                surface.blit(self.font_text.render(line, True, (218, 225, 236)), (px + 28, cy))
                cy += 19
            cy += 6

    def _get_devlog_image(self, filename, max_w, max_h):
        key = (filename, max_w, max_h)
        if key in self._devlog_img_cache:
            return self._devlog_img_cache[key]
        path = os.path.join(DEVLOG_DIR, filename)
        if not os.path.exists(path):
            self._devlog_img_cache[key] = None
            return None
        try:
            img = pygame.image.load(path)
            if pygame.display.get_surface() is not None:
                img = img.convert_alpha()
            iw, ih = img.get_size()
            scale = min(max_w / max(1, iw), max_h / max(1, ih))
            nw, nh = max(16, int(iw * scale)), max(16, int(ih * scale))
            surf = pygame.transform.smoothscale(img, (nw, nh))
            self._devlog_img_cache[key] = surf
            return surf
        except Exception:
            self._devlog_img_cache[key] = None
            return None

    def _draw_about_devlog(self, surface, px, py, pw, ph, mouse_pos):
        area_top = py + 58
        area_bot = py + ph - 64
        area_h = max(120, area_bot - area_top)
        item_w = pw - 56
        clip_rect = pygame.Rect(px + 20, area_top, pw - 40, area_h)

        devlog_entries = get_devlog_entries()
        total_h = 0
        for item in devlog_entries:
            total_h += 32
            if self.expanded_devlog == item["version"]:
                total_h += 164
        self._devlog_scroll_max = max(0, total_h - area_h + 10)
        self.devlog_scroll = max(0, min(self._devlog_scroll_max, self.devlog_scroll))

        prev_clip = surface.get_clip()
        surface.set_clip(clip_rect)

        cy = area_top - self.devlog_scroll
        for item in devlog_entries:
            ver = item["version"]
            expanded = (self.expanded_devlog == ver)
            hdr_h = 28
            hdr_r = pygame.Rect(px + 24, cy, item_w, hdr_h)

            if hdr_r.bottom >= area_top and hdr_r.top <= area_bot:
                def toggle_ver(v=ver):
                    self.expanded_devlog = None if self.expanded_devlog == v else v

                arrow = "v" if expanded else ">"
                lbl = f"  [{arrow}]  {ver}  —  {item['title']}"
                clipped_mouse = mouse_pos if clip_rect.collidepoint(mouse_pos) else (-9999, -9999)
                self._add_button(
                    surface, hdr_r, lbl, clipped_mouse, toggle_ver,
                    base_color=(44, 38, 76) if expanded else (24, 29, 40),
                    accent_color=(175, 160, 255) if expanded else (85, 115, 155),
                )
            cy += hdr_h + 4

            if expanded:
                body_h = 158
                body_r = pygame.Rect(px + 24, cy, item_w, body_h)
                if body_r.bottom >= area_top and body_r.top <= area_bot:
                    pygame.draw.rect(surface, (14, 17, 24), body_r, border_radius=6)
                    pygame.draw.rect(surface, (75, 85, 125), body_r, width=1, border_radius=6)

                    img_box_w = 230
                    txt_w = item_w - img_box_w - 34
                    tx, ty = body_r.x + 14, body_r.y + 10

                    surface.blit(self.font_sub.render(t("sobre.devlog_impl"), True, (130, 235, 165)), (tx, ty))
                    ty += 19
                    for line in self._wrap_about_text(item["impl"], txt_w)[:3]:
                        surface.blit(self.font_text.render(line, True, (220, 226, 238)), (tx + 4, ty))
                        ty += 18
                    ty += 6
                    surface.blit(self.font_sub.render(t("sobre.devlog_corr"), True, (245, 195, 100)), (tx, ty))
                    ty += 19
                    for line in self._wrap_about_text(item["fix"], txt_w)[:3]:
                        surface.blit(self.font_text.render(line, True, (210, 218, 230)), (tx + 4, ty))
                        ty += 18

                    img_r = pygame.Rect(body_r.right - img_box_w - 10, body_r.y + 10, img_box_w, body_h - 20)
                    pygame.draw.rect(surface, (20, 24, 34), img_r, border_radius=5)
                    pygame.draw.rect(surface, (65, 80, 110), img_r, width=1, border_radius=5)
                    img_surf = self._get_devlog_image(item["image"], img_r.width - 8, img_r.height - 8)
                    if img_surf is not None:
                        surface.blit(img_surf, (img_r.centerx - img_surf.get_width() // 2, img_r.centery - img_surf.get_height() // 2))

                cy += body_h + 6

        surface.set_clip(prev_clip)

        if self._devlog_scroll_max > 0:
            bar_x = px + pw - 22
            pygame.draw.rect(surface, (26, 32, 46), (bar_x, area_top, 6, area_h), border_radius=3)
            h_frac = max(0.14, area_h / max(1, total_h))
            thumb_h = int(area_h * h_frac)
            thumb_y = area_top + int((area_h - thumb_h) * (self.devlog_scroll / self._devlog_scroll_max))
            pygame.draw.rect(surface, (130, 120, 225), (bar_x, thumb_y, 6, thumb_h), border_radius=3)

    def _wrap_about_text(self, text, max_w):
        words = text.split(" ")
        lines, current = [], ""
        for w in words:
            test = f"{current} {w}".strip()
            if self.font_text.size(test)[0] <= max_w:
                current = test
            else:
                if current:
                    lines.append(current)
                current = w
        if current:
            lines.append(current)
        return lines

    def _draw_pause_menu(self, surface, sw, sh, mouse_pos, callbacks):
        veil = pygame.Surface((sw, sh))
        veil.fill((8, 10, 15))
        veil.set_alpha(185)
        surface.blit(veil, (0, 0))

        cx, cy = sw // 2, sh // 2
        box = pygame.Rect(cx - 175, cy - 135, 350, 270)
        pygame.draw.rect(surface, (18, 22, 30), box, border_radius=10)
        pygame.draw.rect(surface, (95, 165, 225), box, width=2, border_radius=10)

        tit = self.font_btn.render(t("pausa.titulo"), True, (240, 220, 95))
        surface.blit(tit, (cx - tit.get_width() // 2, box.y + 20))

        bw, bh = 250, 42
        self._add_button(
            surface, pygame.Rect(cx - bw // 2, box.y + 66, bw, bh),
            t("pausa.continuar"), mouse_pos, callbacks["on_resume_pause"],
            base_color=(32, 62, 46), accent_color=(90, 225, 145),
        )
        self._add_button(
            surface, pygame.Rect(cx - bw // 2, box.y + 120, bw, bh),
            t("pausa.configuracoes"), mouse_pos, lambda: self.open_settings("PAUSE"),
            base_color=(32, 44, 62), accent_color=(100, 185, 245),
        )
        self._add_button(
            surface, pygame.Rect(cx - bw // 2, box.y + 174, bw, bh),
            t("pausa.voltar_menu"), mouse_pos, callbacks["on_return_menu"],
            base_color=(54, 34, 40), accent_color=(225, 95, 105),
        )

    def _draw_confirm_popup(self, surface, sw, sh, mouse_pos):
        dark = pygame.Surface((sw, sh))
        dark.fill((5, 6, 10))
        dark.set_alpha(205)
        surface.blit(dark, (0, 0))

        cx, cy = sw // 2, sh // 2
        bw = min(520, sw - 60)
        bh = 175
        box = pygame.Rect(cx - bw // 2, cy - bh // 2, bw, bh)
        pygame.draw.rect(surface, (22, 26, 36), box, border_radius=10)
        pygame.draw.rect(surface, (235, 185, 75), box, width=2, border_radius=10)

        words = self.popup["message"].split(" ")
        lines, current = [], ""
        for w in words:
            test = f"{current} {w}".strip()
            if self.font_btn.size(test)[0] <= bw - 44:
                current = test
            else:
                lines.append(current)
                current = w
        if current:
            lines.append(current)

        for idx, line in enumerate(lines[:3]):
            sl = self.font_btn.render(line, True, (240, 242, 248))
            surface.blit(sl, (cx - sl.get_width() // 2, box.y + 26 + idx * 24))

        buttons = self.popup["buttons"]
        n_b = len(buttons)
        btn_w = 142
        btn_gap = 14
        tot_w = n_b * btn_w + (n_b - 1) * btn_gap
        start_x = cx - tot_w // 2
        btn_y = box.bottom - 54

        pop_rects = []
        for idx, (btn_lbl, btn_col, btn_cb) in enumerate(buttons):
            rb = pygame.Rect(start_x + idx * (btn_w + btn_gap), btn_y, btn_w, 38)
            hov = rb.collidepoint(mouse_pos)
            bg = tuple(min(255, c + 25) for c in btn_col) if hov else btn_col
            pygame.draw.rect(surface, bg, rb, border_radius=7)
            pygame.draw.rect(surface, (240, 245, 255), rb, width=2 if hov else 1, border_radius=7)
            st = self.font_sub.render(btn_lbl, True, (250, 252, 255))
            surface.blit(st, (rb.centerx - st.get_width() // 2, rb.centery - st.get_height() // 2))
            pop_rects.append((rb, btn_cb))

        self.popup["rects"] = pop_rects
