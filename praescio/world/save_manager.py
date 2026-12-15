import json
import os
import pygame
from config import get_data_dir
from world.i18n import VALID_LANGUAGE_CODES, set_language


AVAILABLE_RESOLUTIONS = [
    {"label": "800 x 600 (4:3 Default)", "width": 800, "height": 600, "fullscreen": False},
    {"label": "1024 x 768 (4:3 Large)", "width": 1024, "height": 768, "fullscreen": False},
    {"label": "1280 x 720 (HD 16:9)", "width": 1280, "height": 720, "fullscreen": False},
    {"label": "1366 x 768 (WXGA 16:9)", "width": 1366, "height": 768, "fullscreen": False},
    {"label": "1600 x 900 (HD+ 16:9)", "width": 1600, "height": 900, "fullscreen": False},
    {"label": "1920 x 1080 (Full HD 16:9)", "width": 1920, "height": 1080, "fullscreen": False},
    {"label": "Fullscreen (Native)", "width": 0, "height": 0, "fullscreen": True},
]

DEFAULT_CONTROLS = {
    "move_up": pygame.K_w,
    "move_down": pygame.K_s,
    "move_left": pygame.K_a,
    "move_right": pygame.K_d,
    "sprint": pygame.K_LSHIFT,
    "interact": pygame.K_e,
    "flashlight": pygame.K_f,
    "mask": pygame.K_g,
    "cameras": pygame.K_c,
    "drop_item": pygame.K_q,
    "minigame_action": pygame.K_SPACE,
}

CONTROL_ACTION_I18N = [
    ("move_up", "ctrl.mover_cima"),
    ("move_down", "ctrl.mover_baixo"),
    ("move_left", "ctrl.mover_esquerda"),
    ("move_right", "ctrl.mover_direita"),
    ("sprint", "ctrl.correr"),
    ("interact", "ctrl.interagir"),
    ("flashlight", "ctrl.lanterna"),
    ("mask", "ctrl.mascara"),
    ("cameras", "ctrl.cameras"),
    ("drop_item", "ctrl.largar_item"),
    ("minigame_action", "ctrl.acao_minigame"),
]

_LEGACY_CONTROL_MAP = {
    "mover_cima": "move_up",
    "mover_baixo": "move_down",
    "mover_esquerda": "move_left",
    "mover_direita": "move_right",
    "correr": "sprint",
    "interagir": "interact",
    "lanterna": "flashlight",
    "mascara": "mask",
    "cameras": "cameras",
    "largar_item": "drop_item",
    "acao_minigame": "minigame_action",
}


class SaveConfigManager:
    """Manages persistent user storage:
    1) save_data.json: current night progress (Continue / Reset Run).
    2) settings.json : resolution, language, volumes (Master, Music, SFX), and keybindings.
    """

    DATA_DIR = get_data_dir()

    def __init__(self):
        os.makedirs(self.DATA_DIR, exist_ok=True)
        self.save_path = os.path.join(self.DATA_DIR, "save_data.json")
        self.config_path = os.path.join(self.DATA_DIR, "settings.json")

        self.config = self._default_config()
        self.load_config()

    @staticmethod
    def _default_config():
        return {
            "resolution_index": 0,
            "language": "en",
            "master_volume": 85,
            "music_volume": 70,
            "sfx_volume": 90,
            "devbox_active": False,
            "controls": dict(DEFAULT_CONTROLS),
        }

    # =========================================================================
    # RUN SAVE (NIGHT PROGRESS)
    # =========================================================================

    def has_active_save(self):
        return os.path.exists(self.save_path)

    def load_saved_night(self):
        if not self.has_active_save():
            return 1
        try:
            with open(self.save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            val = data.get("current_night", data.get("noite_atual", 1))
            return max(1, int(val))
        except Exception:
            return 1

    def save_night_progress(self, reached_night):
        data = {"current_night": max(1, int(reached_night))}
        try:
            with open(self.save_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def delete_run_save(self):
        if os.path.exists(self.save_path):
            try:
                os.remove(self.save_path)
            except Exception:
                pass

    # =========================================================================
    # SETTINGS (RESOLUTION, LANGUAGE, AUDIO, CONTROLS)
    # =========================================================================

    def load_config(self):
        default = self._default_config()
        if not os.path.exists(self.config_path):
            self.config = default
            set_language(self.config["language"])
            return

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            res_idx = raw.get("resolution_index", raw.get("indice_resolucao", 0))
            default["resolution_index"] = max(0, min(len(AVAILABLE_RESOLUTIONS) - 1, int(res_idx)))
            lang = str(raw.get("language", raw.get("idioma", "en")))
            default["language"] = lang if lang in VALID_LANGUAGE_CODES else "en"
            default["master_volume"] = max(0, min(100, int(raw.get("master_volume", raw.get("volume_geral", 85)))))
            default["music_volume"] = max(0, min(100, int(raw.get("music_volume", raw.get("volume_musica", 70)))))
            default["sfx_volume"] = max(0, min(100, int(raw.get("sfx_volume", raw.get("volume_sfx", 90)))))
            default["devbox_active"] = bool(raw.get("devbox_active", raw.get("devbox_ativo", False)))

            controls = dict(DEFAULT_CONTROLS)
            raw_controls = raw.get("controls", raw.get("controles", {}))
            for k, v in raw_controls.items():
                mapped_k = _LEGACY_CONTROL_MAP.get(k, k)
                if mapped_k in controls and isinstance(v, int):
                    controls[mapped_k] = v
            default["controls"] = controls
            self.config = default
        except Exception:
            self.config = default
        set_language(self.config["language"])

    def save_config(self, new_config):
        lang = new_config.get("language", "en")
        if lang not in VALID_LANGUAGE_CODES:
            lang = "en"
        self.config = {
            "resolution_index": new_config["resolution_index"],
            "language": lang,
            "master_volume": new_config["master_volume"],
            "music_volume": new_config["music_volume"],
            "sfx_volume": new_config["sfx_volume"],
            "devbox_active": new_config["devbox_active"],
            "controls": dict(new_config["controls"]),
        }
        set_language(self.config["language"])
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def clone_current_config(self):
        copy = dict(self.config)
        copy["controls"] = dict(self.config["controls"])
        return copy


class DisplayManager:
    """Maintains native 1:1 rendering without aspect-ratio stretching in any window or fullscreen mode."""

    BASE_LOGICAL_HEIGHT = 600

    def __init__(self):
        info = pygame.display.Info()
        self.monitor_w = info.current_w if info.current_w > 0 else 1920
        self.monitor_h = info.current_h if info.current_h > 0 else 1080

        self.window_surface = None
        self.logical_canvas = None
        self.window_w = 800
        self.window_h = 600
        self.logical_w = 800
        self.logical_h = 600
        self.direct_scale = True

    def apply_resolution(self, res_index):
        preset = AVAILABLE_RESOLUTIONS[max(0, min(len(AVAILABLE_RESOLUTIONS) - 1, res_index))]
        flags = 0

        if preset["fullscreen"]:
            flags = pygame.FULLSCREEN
            target_w, target_h = self.monitor_w, self.monitor_h
        else:
            target_w, target_h = preset["width"], preset["height"]

        try:
            self.window_surface = pygame.display.set_mode((target_w, target_h), flags)
        except Exception:
            self.window_surface = pygame.display.set_mode((800, 600))

        self.window_w, self.window_h = self.window_surface.get_size()
        self.logical_w = self.window_w
        self.logical_h = self.window_h
        self.direct_scale = True
        self.logical_canvas = self.window_surface

        return self.logical_w, self.logical_h

    def convert_mouse(self, physical_pos):
        if self.direct_scale:
            return physical_pos
        mx = int(physical_pos[0] * (self.logical_w / max(1, self.window_w)))
        my = int(physical_pos[1] * (self.logical_h / max(1, self.window_h)))
        return (mx, my)

    def present_frame(self):
        if not self.direct_scale and self.window_surface is not None and self.logical_canvas is not None:
            pygame.transform.smoothscale(self.logical_canvas, (self.window_w, self.window_h), self.window_surface)
        pygame.display.flip()
