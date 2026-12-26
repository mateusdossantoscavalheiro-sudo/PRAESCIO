import os
import sys
import pygame

GAME_VERSION = "1.6.0"
GITHUB_REPO = "mateusdossantoscavalheiro-sudo/PRAESCIO"
IS_WEB = (sys.platform == "emscripten")


def get_resource_path(*parts: str) -> str:
    """Resolve asset paths both in normal execution and packaged (.exe PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, *parts)


def get_data_dir() -> str:
    """Return the persistent user data directory (saves, settings, and global AI memory)."""
    if IS_WEB:
        path = "/tmp/PRAESCIO"
        os.makedirs(path, exist_ok=True)
        return path
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    path = os.path.join(base, "PRAESCIO")
    os.makedirs(path, exist_ok=True)
    return path


# Screen resolution and frame rate
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
FPS = 60

# Grid and world settings
TILE_SIZE = 48
PLAYER_SPEED = 260
INTERACTION_DISTANCE = 65

# Architectural map generation parameters (in tiles)
MAP_WIDTH_TILES = 44
MAP_HEIGHT_TILES = 32
CORRIDOR_WIDTH = 3

# Inventory settings
MAX_INVENTORY_SLOTS = 5
SLOT_WIDTH = 44
SLOT_HEIGHT = 44
SLOT_SPACING = 8

# Vision and lighting settings (Fog of War)
DARKNESS_OPACITY = 245
MIN_VISION_RADIUS = 70
FLASHLIGHT_RANGE = 280
FLASHLIGHT_CONE_ANGLE = 50

# Shift clock settings (Survival)
NIGHT_DURATION_SECONDS = 450.0   # 7 minutes and 30 seconds total
SECONDS_PER_HOUR = 75.0          # 450s / 6 hours = 75 seconds per hour
START_HOUR = 0                   # 00:00 AM
END_HOUR = 6                     # 06:00 AM

# Generator QTE minigame settings
QTE_RADIUS = 65
QTE_NEEDLE_SPEED = 220.0
QTE_ZONE_WIDTH_DEG = 40.0
QTE_TOTAL_HITS = 3

# Door forcing settings
DOOR_FORCE_CLICK_GAIN = 22.0
DOOR_FORCE_DECAY_PER_SEC = 35.0

# Locker hiding and panic settings
LOCKER_SAFE_TIME = 8.0
LOCKER_LOCKOUT_TIME = 120.0
HEARTBEAT_PULSE_SPEED = 2.4

# Ventilation duct settings
VENT_COOLDOWN = 1.2
VENT_BREAK_INTERVAL = 55.0

# Surveillance camera (CCTV) system settings
CAMERA_BREAK_INTERVAL = 70.0
COLOR_TABLET = (30, 160, 190)
COLOR_FUSE = (220, 190, 40)
COLOR_TERMINAL = (50, 120, 160)
COLOR_BROKEN_CAMERA = (80, 85, 90)

# Toxic gas and gas mask settings
GAS_LEAK_HOUR = 2
MASK_FILTER_DURATION = 180.0
SUFFOCATION_TIME_NO_MASK = 30.0

# Environment and player color palette
COLOR_BACKGROUND = (18, 18, 22)
COLOR_FLOOR = (30, 32, 38)
COLOR_WALL = (65, 70, 85)
COLOR_WALL_BORDER = (90, 95, 115)
COLOR_PLAYER = (80, 210, 130)

# Interactable and item colors
COLOR_GENERATOR = (230, 160, 30)
COLOR_GENERATOR_ON = (60, 200, 100)
COLOR_VENT = (140, 70, 180)
COLOR_VENT_BROKEN = (50, 45, 60)
COLOR_REPAIR_KIT = (50, 170, 220)
COLOR_CAMERA = (40, 200, 220)
COLOR_MASK = (100, 140, 60)
COLOR_FLASHLIGHT = (240, 240, 180)
COLOR_PADLOCK = (200, 180, 70)
COLOR_DOOR = (150, 90, 50)
COLOR_DOOR_OPEN = (95, 60, 35)
COLOR_DOOR_LOCKED = (180, 50, 50)
COLOR_LOCKER = (70, 75, 85)
COLOR_LOCKER_OCCUPIED = (50, 55, 65)

# UI colors
COLOR_SLOT_BG = (35, 38, 46)
COLOR_SLOT_BORDER = (80, 85, 100)
COLOR_SLOT_ACTIVE = (255, 215, 0)
COLOR_CLOCK_BG = (25, 28, 35)
COLOR_CLOCK_TEXT = (220, 225, 235)
COLOR_QTE_ZONE = (225, 55, 55)
COLOR_QTE_NEEDLE = (245, 245, 245)
COLOR_HEART = (235, 50, 75)
COLOR_TOXIC_GAS = (45, 130, 55, 65)

# Task and utility item colors
COLOR_SQUEEGEE = (120, 180, 200)
COLOR_OIL_SPILL = (20, 22, 26)
COLOR_VALVE_INACTIVE = (180, 80, 70)
COLOR_VALVE_ACTIVE = (70, 210, 120)
COLOR_TRASH_BAG = (60, 60, 65)
COLOR_INCINERATOR = (210, 70, 40)
COLOR_RADAR = (50, 215, 165)

# Player movement settings
PLAYER_WALK_SPEED = 160.0
SPRINT_MULTIPLIER = 1.6
MAX_STAMINA = 100.0
STAMINA_DRAIN_PER_SEC = 25.0       # Lasts 4 seconds of continuous sprinting
STAMINA_RECOVERY_PER_SEC = 18.0    # Recovers in ~5.5 seconds
WALK_NOISE_RADIUS = 55.0
SPRINT_NOISE_RADIUS = 310.0

# Entity ("The Monster") settings - calibrated for fair reaction & escape window
COLOR_ENTITY = (215, 45, 75)
ENTITY_PATROL_SPEED = 132.0
ENTITY_ALERT_SPEED = 188.0
ENTITY_SPOTTED_ROAR_DURATION = 2.0
ENTITY_VISION_RANGE_DARK = 280.0
ENTITY_VISION_RANGE_LIT = 580.0
ENTITY_VISION_ANGLE = 130.0

# Acoustic event radii (in pixels)
NOISE_STEP_WALK = 125.0
NOISE_STEP_SPRINT = 310.0
NOISE_FLASHLIGHT_CLICK = 145.0
NOISE_DOOR = 190.0
NOISE_DOOR_LOCK = 130.0
NOISE_DOOR_FORCE = 420.0
NOISE_DOOR_BROKEN = 620.0
NOISE_VENT = 235.0
NOISE_LOCKER_USE = 145.0
NOISE_LOCKER_PANIC = 520.0
NOISE_PANEL_REPAIR = 140.0
NOISE_PANEL_DONE = 480.0
NOISE_GENERATOR_ON = 720.0
NOISE_GENERATOR_FAIL_GLOBAL = 3400.0  # Echoes across the entire facility
NOISE_MONSTER_PRESENCE = 760.0
NOISE_MONSTER_SABOTAGE = 680.0

# Vent transition timings (Fade-Out / Crawl / Fade-In)
VENT_FADE_DURATION = 0.40
VENT_TRAVEL_BASE_DURATION = 0.55
