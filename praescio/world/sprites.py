import os
import pygame
from config import get_resource_path


class SpriteManager:
    """Loads and caches transparent PNG sprites for items, structures, and keycap icons.
    Returns None if an asset file is missing so geometric fallbacks remain intact.
    """

    ITEMS_DIR = get_resource_path("assets", "sprites", "itens")
    STRUCTURES_DIR = get_resource_path("assets", "sprites", "estruturas")
    CHARACTERS_DIR = get_resource_path("assets", "sprites", "personagens")
    KENNEY_DIR = get_resource_path("assets", "Keyboard & Mouse", "Default")

    ITEM_FILE_MAP = {
        "FLASHLIGHT": "lanterna.png",
        "GAS_MASK": "mascara_gas.png",
        "TABLET": "tablet.png",
        "RADAR": "radar.png",
        "PADLOCK": "cadeado.png",
        "REPAIR_KIT": "kit_reparo.png",
        "CAMERA_FUSE": "fusivel.png",
        "SQUEEGEE": "rodo.png",
        "TRASH_BAG": "saco_lixo.png",
    }

    _world_cache = {}
    _slot_cache = {}
    _structures_cache = {}
    _characters_cache = {}
    _kenney_cache = {}

    @classmethod
    def clear_cache(cls):
        cls._world_cache.clear()
        cls._slot_cache.clear()
        cls._structures_cache.clear()
        cls._characters_cache.clear()
        cls._kenney_cache.clear()

    @classmethod
    def get_character_sprite(cls, character_name, filename):
        key = (character_name, filename)
        if key in cls._characters_cache:
            return cls._characters_cache[key]
        path = os.path.join(cls.CHARACTERS_DIR, character_name, filename)
        if not os.path.exists(path):
            cls._characters_cache[key] = None
            return None
        try:
            surf = pygame.image.load(path)
            if pygame.display.get_surface() is not None:
                surf = surf.convert_alpha()
            cls._characters_cache[key] = surf
            return surf
        except Exception:
            cls._characters_cache[key] = None
            return None

    @classmethod
    def _load_kenney(cls, base_name, size_px):
        key = (base_name, size_px)
        if key in cls._kenney_cache:
            return cls._kenney_cache[key]
        path = os.path.join(cls.KENNEY_DIR, f"{base_name}.png")
        if not os.path.exists(path):
            cls._kenney_cache[key] = None
            return None
        try:
            surf = pygame.image.load(path)
            if pygame.display.get_surface() is not None:
                surf = surf.convert_alpha()
            if surf.get_size() != (size_px, size_px):
                surf = pygame.transform.smoothscale(surf, (size_px, size_px))
            cls._kenney_cache[key] = surf
            return surf
        except Exception:
            cls._kenney_cache[key] = None
            return None

    @classmethod
    def get_char_icon(cls, char, size_px=20):
        ch = str(char).strip().lower()
        if len(ch) == 1 and ch.isalnum():
            return cls._load_kenney(f"keyboard_{ch}", size_px)
        return None

    @classmethod
    def get_key_icon(cls, key_code, size_px=24):
        special_map = {
            pygame.K_SPACE: "keyboard_space",
            pygame.K_RETURN: "keyboard_enter",
            pygame.K_ESCAPE: "keyboard_escape",
            pygame.K_TAB: "keyboard_tab",
            pygame.K_LSHIFT: "keyboard_shift",
            pygame.K_RSHIFT: "keyboard_shift",
            pygame.K_LCTRL: "keyboard_ctrl",
            pygame.K_RCTRL: "keyboard_ctrl",
            pygame.K_LALT: "keyboard_alt",
            pygame.K_RALT: "keyboard_alt",
            pygame.K_UP: "keyboard_arrow_up",
            pygame.K_DOWN: "keyboard_arrow_down",
            pygame.K_LEFT: "keyboard_arrow_left",
            pygame.K_RIGHT: "keyboard_arrow_right",
            pygame.K_BACKSPACE: "keyboard_backspace",
        }
        base_name = special_map.get(key_code)
        if base_name is None:
            key_name = pygame.key.name(key_code).lower()
            if len(key_name) == 1 and key_name.isalnum():
                base_name = f"keyboard_{key_name}"
            else:
                base_name = "keyboard_any"
        surf = cls._load_kenney(base_name, size_px)
        if surf is None:
            surf = cls._load_kenney("keyboard_any", size_px)
        return surf

    @classmethod
    def get_structure_sprite(cls, filename):
        if filename in cls._structures_cache:
            return cls._structures_cache[filename]
        path = os.path.join(cls.STRUCTURES_DIR, filename)
        if not os.path.exists(path):
            cls._structures_cache[filename] = None
            return None
        try:
            surf = pygame.image.load(path)
            if pygame.display.get_surface() is not None:
                surf = surf.convert_alpha()
            cls._structures_cache[filename] = surf
            return surf
        except Exception:
            cls._structures_cache[filename] = None
            return None

    @classmethod
    def get_item_sprite(cls, item_name, size_px):
        key = (item_name, size_px)
        cache = cls._slot_cache if size_px <= 28 else cls._world_cache
        if key in cache:
            return cache[key]

        filename = cls.ITEM_FILE_MAP.get(item_name)
        if not filename:
            cache[key] = None
            return None

        path = os.path.join(cls.ITEMS_DIR, filename)
        if not os.path.exists(path):
            cache[key] = None
            return None

        try:
            surf = pygame.image.load(path)
            if pygame.display.get_surface() is not None:
                surf = surf.convert_alpha()
            if surf.get_size() != (size_px, size_px):
                surf = pygame.transform.smoothscale(surf, (size_px, size_px))
            cache[key] = surf
            return surf
        except Exception:
            cache[key] = None
            return None
