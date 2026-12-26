import math
import os
import random
from array import array
import pygame
from config import (
    get_resource_path,
    TILE_SIZE,
    NOISE_STEP_WALK, NOISE_STEP_SPRINT,
    NOISE_FLASHLIGHT_CLICK, NOISE_DOOR, NOISE_DOOR_LOCK,
    NOISE_DOOR_FORCE, NOISE_DOOR_BROKEN,
    NOISE_VENT, NOISE_LOCKER_USE, NOISE_LOCKER_PANIC,
    NOISE_PANEL_REPAIR, NOISE_PANEL_DONE,
    NOISE_GENERATOR_ON, NOISE_GENERATOR_FAIL_GLOBAL,
    NOISE_MONSTER_PRESENCE, NOISE_MONSTER_SABOTAGE,
)

SFX_DIR = get_resource_path("assets", "sounds", "sfx")
MUSIC_DIR = get_resource_path("assets", "sounds", "music")


def _slices_from_onsets(onsets, window, pre=0.02, gap=0.01):
    """Convert attack timestamps (onsets) of a long recording into individual (start, end) slices."""
    slices = []
    for i, o in enumerate(onsets):
        start = max(0.0, o - pre)
        end = o + window
        if i + 1 < len(onsets):
            end = min(end, onsets[i + 1] - gap)
        if end - start >= 0.12:
            slices.append((round(start, 3), round(end, 3)))
    return slices


# Onsets (seconds) measured in long footstep recordings.
_WALK_ONSETS = [0.3, 1.64, 3.19, 4.14, 6.08]
_SPRINT_ONSETS = [
    0.88, 1.7, 2.12, 2.56, 3.4, 3.81, 4.24, 5.08, 5.92, 6.77, 7.18, 7.6, 7.99, 8.42,
    8.83, 9.24, 10.15, 11.06, 11.97, 12.86, 13.26, 14.65, 15.1, 15.52, 15.95, 17.65,
    18.5, 19.34, 20.19,
]
_MONSTER_RUN_ONSETS = [0.92, 1.13, 1.36, 1.61, 2.08, 2.31, 2.55, 2.77, 3.0, 3.25, 3.48, 3.7]

# =============================================================================
# SFX CATALOG: file + slices (trimmed silence) + relative volume + fades
# vol        : final relative volume (0..1) applied after peak normalization
# peak       : normalization target peak (0..1)
# fade_ms / fade_in_ms : prevent clicks at slice boundaries
# speed      : simple resampling factor (1.0 = original)
# =============================================================================
SFX_CATALOG = {
    # --- Player ---
    "STEP_WALK": {"file": "footstep-walk.mp3", "slices": _slices_from_onsets(_WALK_ONSETS, 0.36), "vol": 0.40, "fade_ms": 60},
    "STEP_SPRINT": {"file": "footstep-run.mp3", "slices": _slices_from_onsets(_SPRINT_ONSETS, 0.30), "vol": 0.62, "fade_ms": 50},
    "FLASHLIGHT_ON": {"file": "torch-on.mp3", "slices": [(0.09, 0.40)], "vol": 0.45, "fade_ms": 30},
    "FLASHLIGHT_OFF": {"file": "torch-off.mp3", "slices": [(0.05, 0.36)], "vol": 0.45, "fade_ms": 30},
    "MASK_ON": {"file": "mask-in.mp3", "slices": [(0.21, 1.32)], "vol": 0.55, "fade_ms": 60},
    "MASK_OFF": {"file": "mask-out.mp3", "slices": [(0.07, 0.85)], "vol": 0.55, "fade_ms": 60},
    "MASK_BREATHING": {"file": "mask-breath.mp3", "slices": [(0.04, 41.18)], "vol": 0.38, "fade_ms": 0, "fade_in_ms": 120},
    # --- Doors ---
    "DOOR_OPEN": {"file": "open-door.mp3", "slices": [(0.0, 1.38)], "vol": 0.60, "fade_ms": 120},
    "DOOR_CLOSE": {"file": "close-door.mp3", "slices": [(0.03, 0.46)], "vol": 0.58, "fade_ms": 40},
    "DOOR_LOCK": {"file": "lock-door.mp3", "slices": [(0.49, 0.86)], "vol": 0.55, "fade_ms": 60},
    "DOOR_FORCE": {"file": "break-in-door.mp3", "slices": [(0.05, 1.78)], "vol": 0.72, "fade_ms": 80},
    "DOOR_FORCE_LOOP": {"file": "break-in-door.mp3", "slices": [(0.05, 1.78)], "vol": 0.65, "fade_ms": 0, "fade_in_ms": 20},
    "DOOR_BROKEN": {"file": "door-slam.mp3", "slices": [(0.04, 0.78)], "vol": 0.95, "fade_ms": 80},
    # --- Locker ---
    "LOCKER_ENTER": {"file": "steel-cabinet-in.mp3", "slices": [(0.70, 2.56)], "vol": 0.55, "fade_ms": 200},
    "LOCKER_EXIT": {"file": "steel-cabinet-out.mp3", "slices": [(0.77, 1.18)], "vol": 0.60, "fade_ms": 80},
    "LOCKER_PANIC": {"file": "deep-breath.wav", "slices": [(0.02, 4.25)], "vol": 0.85, "fade_ms": 250},
    # --- Vents ---
    "VENT_OPEN": {"file": "vent-open.mp3", "slices": [(0.47, 1.85)], "vol": 0.62, "fade_ms": 100},
    "VENT_CLOSE": {"file": "vent-close.mp3", "slices": [(0.68, 2.25)], "vol": 0.62, "fade_ms": 120},
    "VENT_ENTER": {"file": "airduct-in.mp3", "slices": [(0.03, 0.74)], "vol": 0.65, "fade_ms": 80},
    "VENT_EXIT": {"file": "airduct-out.mp3", "slices": [(0.03, 0.66)], "vol": 0.65, "fade_ms": 80},
    "VENT_REPAIRED": {"file": "airduct-repaired.mp3", "slices": [(0.03, 2.47)], "vol": 0.70, "fade_ms": 150},
    "VENT_BROKEN": {"file": "airduct-shatter.mp3", "slices": [(0.03, 1.82)], "vol": 0.85, "fade_ms": 150},
    # --- Cameras / CCTV ---
    "CAMERA_BROKEN": {"file": "cam-shatter.mp3", "slices": [(0.0, 1.12)], "vol": 0.70, "fade_ms": 100},
    "CAMERA_REPAIRED": {"file": "cam-repaired.wav", "slices": [(0.0, 2.02)], "vol": 0.65, "fade_ms": 120},
    "CCTV_STATIC": {"file": "cftv-estatic.mp3", "slices": [(0.0, 0.40)], "vol": 0.50, "fade_ms": 150},
    "CCTV_LOOP": {"file": "cftv-estatic.mp3", "slices": [(0.0, 15.03)], "vol": 0.10, "fade_ms": 0, "fade_in_ms": 0},
    # --- Panels / Generator ---
    "PANEL_REPAIR": {"file": "eletric-panel-fixing.mp3", "slices": [(0.0, 5.03)], "vol": 0.50, "fade_ms": 0, "fade_in_ms": 10},
    "PANEL_DONE": {"file": "eletric-panel-finished.mp3", "slices": [(0.03, 2.25)], "vol": 0.80, "fade_ms": 200},
    "GENERATOR_ON": {"file": "generator-on.wav", "slices": [(0.02, 2.13)], "vol": 0.75, "fade_ms": 100},
    "GENERATOR_FAIL": {"file": "generator-error.mp3", "slices": [(0.0, 4.02)], "vol": 1.0, "fade_ms": 300},
    "GENERATOR_TRIP": {"file": "power-cut.wav", "slices": [(0.02, 1.75)], "vol": 0.85, "fade_ms": 200},
    # --- Entity ---
    "MONSTER_AMBIENT": {"file": "monster-ambience-grunt.mp3", "slices": [(0.12, 1.50)], "vol": 0.80, "fade_ms": 100},
    "MONSTER_LURE": {"file": "monster-trap-grunt.wav", "slices": [(0.12, 1.26)], "vol": 0.85, "fade_ms": 100},
    "MONSTER_ROAR": {"file": "monter-groar.wav", "slices": [(0.10, 2.50)], "vol": 1.0, "fade_ms": 150},
    "MONSTER_STEP": {"file": "monster-step.wav", "slices": [(0.08, 0.40)], "vol": 0.50, "fade_ms": 60},
    "MONSTER_RUN": {"file": "monster-run.wav", "slices": _slices_from_onsets(_MONSTER_RUN_ONSETS, 0.30, gap=0.015), "vol": 0.65, "fade_ms": 40},
    "MONSTER_LOCKER_1": {"file": "grunt-locker1.wav", "slices": [(0.22, 0.96)], "vol": 0.72, "fade_ms": 80},
    "MONSTER_LOCKER_2": {"file": "grunt-locker2.wav", "slices": [(2.25, 3.18)], "vol": 0.72, "fade_ms": 80},
    "MONSTER_LOCKER_3": {"file": "grunt-locker3.wav", "slices": [(0.16, 0.68)], "vol": 0.72, "fade_ms": 60},
    "MONSTER_LOCKER_4": {"file": "grunt-locker4.wav", "slices": [(6.30, 7.35)], "vol": 0.72, "fade_ms": 80},
    # --- Items / Tasks ---
    "ITEM_PICKUP": {"file": "item-taked.mp3", "slices": [(0.08, 0.72)], "vol": 0.40, "fade_ms": 60},
    "DROP_LIGHT": {"file": "torch, repair-kit, fuse, lock - dropped.wav", "slices": [(0.19, 0.72)], "vol": 0.45, "fade_ms": 80},
    "DROP_HEAVY": {"file": "tape, cam, mask, radar - dropped.wav", "slices": [(0.17, 1.85)], "vol": 0.50, "fade_ms": 150},
    "TRASH": {"file": "trash.wav", "slices": [(0.08, 0.78)], "vol": 0.65, "fade_ms": 80},
    "DOCUMENT_PICKUP": {"file": "document-pick.wav", "slices": [(0.05, 0.86)], "vol": 0.45, "fade_ms": 80},
    "VALVE": {"file": "turn-valve.wav", "slices": [(0.05, 0.92)], "vol": 0.55, "fade_ms": 80},
    "VALVE_PRESSURE": {"file": "valve-pressure.wav", "slices": [(0.02, 1.61)], "vol": 0.44, "fade_ms": 40, "fade_in_ms": 40},
    "MOP": {"file": "mop-floor.wav", "slices": [(0.04, 3.0)], "vol": 0.65, "fade_ms": 200, "speed": 1.4},
    # --- UI ---
    "UI_HOVER": {"file": "blip-mouseon.mp3", "slices": [(0.03, 0.43)], "vol": 0.08, "fade_ms": 60},
    "UI_CLICK": {"file": "blip-click.mp3", "slices": [(0.03, 0.29)], "vol": 0.15, "fade_ms": 40},
}

# Sound events that reuse another catalog audio clip
AUDIO_ALIAS = {
    "GAS_SABOTAGE": "VENT_BROKEN",
    "FLASHLIGHT": "FLASHLIGHT_ON",
    "DOOR": "DOOR_OPEN",
    "LOCKER_USE": "LOCKER_ENTER",
    "EQUIP_SABOTAGE": "VENT_BROKEN",
}

# Maximum distance (px) at which each spatial sound is audible to the player (default 850)
AUDIO_RANGE = {
    "STEP_WALK": 520.0,
    "STEP_SPRINT": 760.0,
    "FLASHLIGHT_ON": 480.0,
    "FLASHLIGHT_OFF": 480.0,
    "MONSTER_STEP": 500.0,
    "MONSTER_RUN": 760.0,
    "MONSTER_AMBIENT": 1150.0,
    "MONSTER_LURE": 1200.0,
    "MONSTER_ROAR": 1500.0,
    "DOOR_BROKEN": 1100.0,
    "LOCKER_PANIC": 1000.0,
    "VENT_BROKEN": 1050.0,
    "CAMERA_BROKEN": 980.0,
    "GENERATOR_ON": 1100.0,
    "GENERATOR_TRIP": 1350.0,
    "ITEM_PICKUP": 400.0,
}

# Reserved mixer channels for continuous loops
LOOP_CHANNELS = {"PANEL": 0, "CCTV": 1, "DOOR_FORCE": 2, "MASK": 3, "VALVE": 4}


class SoundWave:
    """Represents a physical acoustic wave propagating through the map for the monster to hear."""

    def __init__(self, x, y, max_radius, sound_type, description, intensity=1.0, origin="PLAYER", global_echo=False):
        self.x = float(x)
        self.y = float(y)
        self.max_radius = float(max_radius)
        self.sound_type = sound_type
        self.description = description
        self.intensity = float(intensity)
        self.origin = origin
        self.global_echo = global_echo
        self.age = 0.0
        self.visual_duration = 1.1 if not global_echo else 1.8
        self.processed_by_ai = False

    @property
    def active(self):
        return self.age < self.visual_duration

    def update(self, dt):
        self.age += dt


class SoundSystem:
    """Manages both:
    1) Real SFX playback (assets/sounds/sfx): sliced, normalized, with variations,
       stereo panning, distance attenuation, and continuous loops.
    2) Physical sound wave propagation (with wall muffling) for AI hearing.
       Waves with origin 'WORLD' play audio but are NOT heard by the monster.
    """

    DEFAULT_RADII = {
        "STEP_WALK": (NOISE_STEP_WALK, "Walking footsteps", 0.40, False),
        "STEP_SPRINT": (NOISE_STEP_SPRINT, "Running footsteps", 0.72, False),
        "FLASHLIGHT_ON": (NOISE_FLASHLIGHT_CLICK, "Flashlight click", 0.45, False),
        "FLASHLIGHT_OFF": (NOISE_FLASHLIGHT_CLICK, "Flashlight click", 0.45, False),
        "DOOR_OPEN": (NOISE_DOOR, "Door creak", 0.55, False),
        "DOOR_CLOSE": (NOISE_DOOR * 0.8, "Door closing", 0.50, False),
        "DOOR_LOCK": (NOISE_DOOR_LOCK, "Padlock locking", 0.40, False),
        "DOOR_FORCE": (NOISE_DOOR_FORCE, "Forcing lock", 0.85, False),
        "DOOR_BROKEN": (NOISE_DOOR_BROKEN, "DOOR BROKEN!", 0.95, False),
        "VENT_OPEN": (NOISE_VENT * 0.7, "Vent cover opening", 0.45, False),
        "VENT_CLOSE": (NOISE_VENT * 0.7, "Vent cover closing", 0.45, False),
        "VENT_ENTER": (NOISE_VENT, "Entering vent", 0.65, False),
        "VENT_EXIT": (NOISE_VENT, "Exiting vent", 0.65, False),
        "VENT_REPAIRED": (190.0, "Vent repaired", 0.50, False),
        "VENT_BROKEN": (NOISE_MONSTER_SABOTAGE, "Vent destroyed!", 0.90, False),
        "CAMERA_BROKEN": (NOISE_MONSTER_SABOTAGE * 0.8, "Camera destroyed!", 0.85, False),
        "CAMERA_REPAIRED": (150.0, "Camera repaired", 0.45, False),
        "LOCKER_ENTER": (NOISE_LOCKER_USE, "Locker door", 0.45, False),
        "LOCKER_EXIT": (NOISE_LOCKER_USE, "Locker door", 0.45, False),
        "LOCKER_PANIC": (NOISE_LOCKER_PANIC, "PANIC BREATHING!", 0.92, False),
        "PANEL_REPAIR": (NOISE_PANEL_REPAIR, "Working on panel", 0.42, False),
        "PANEL_DONE": (NOISE_PANEL_DONE, "PANEL RESTORED!", 0.88, False),
        "GENERATOR_ON": (NOISE_GENERATOR_ON, "Generator started", 0.90, False),
        "GENERATOR_FAIL": (NOISE_GENERATOR_FAIL_GLOBAL, "GENERATOR BLAST (ECHO)", 1.0, True),
        "GENERATOR_TRIP": (900.0, "Power outage", 0.80, False),
        # Items and tasks
        "DROP_LIGHT": (110.0, "Item dropped", 0.35, False),
        "DROP_HEAVY": (190.0, "Heavy item dropped", 0.50, False),
        "TRASH": (150.0, "Trash bag", 0.35, False),
        "VALVE": (170.0, "Turning valve", 0.40, False),
        "MOP": (210.0, "Mopping floor", 0.45, False),
        # Entity-emitted sounds (heard by the player for direction/lure cues)
        "MONSTER_AMBIENT": (NOISE_MONSTER_PRESENCE, "Entity grunt", 0.80, False),
        "MONSTER_LURE": (NOISE_MONSTER_PRESENCE * 1.15, "Ambush growl!", 0.92, False),
        "MONSTER_ROAR": (NOISE_MONSTER_PRESENCE * 1.35, "HUNTING ROAR!", 1.0, False),
        "MONSTER_STEP": (210.0, "Heavy footsteps", 0.35, False),
        "MONSTER_RUN": (340.0, "Heavy sprinting", 0.60, False),
        "GAS_SABOTAGE": (NOISE_GENERATOR_FAIL_GLOBAL, "VENTILATION RUPTURE!", 1.0, True),
    }

    def __init__(self):
        self.active_waves = []
        self.audio_available = False
        self.sounds = {}              # key -> [(Sound, rel_vol), ...]
        self._last_variant = {}
        self._loops = {}              # loop_name -> (key, vol_mult, channel)
        self._step_timer = 0.0
        self._channels = 2
        self.sfx_factor = 0.765       # (85% master * 90% sfx)
        self.music_factor = 0.595
        self.current_music = None
        self.missing_files = []
        self._init_audio()

    # =========================================================================
    # AUDIO LOADING AND CLIP PREPARATION
    # =========================================================================

    def _init_audio(self):
        try:
            if pygame.mixer.get_init():
                pygame.mixer.quit()
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(32)
            pygame.mixer.set_reserved(len(LOOP_CHANNELS))
            self._freq, _, self._channels = pygame.mixer.get_init()
            self.audio_available = True
            self._load_catalog()
        except Exception:
            self.audio_available = False

    def _load_catalog(self):
        decoded_raw = {}
        for key, cfg in SFX_CATALOG.items():
            path = os.path.join(SFX_DIR, cfg["file"])
            if not os.path.exists(path) and path.lower().endswith(".mp3"):
                ogg_path = path[:-4] + ".ogg"
                if os.path.exists(ogg_path):
                    path = ogg_path
            if not os.path.exists(path):
                self.missing_files.append(cfg["file"])
                continue
            try:
                if path not in decoded_raw:
                    decoded_raw[path] = pygame.mixer.Sound(path).get_raw()
                raw_bytes = decoded_raw[path]
                variants = []
                for start, end in cfg["slices"]:
                    clip = self._build_clip(raw_bytes, start, end, cfg)
                    if clip is not None:
                        variants.append(clip)
                if variants:
                    self.sounds[key] = variants
            except Exception:
                self.missing_files.append(cfg["file"])
        decoded_raw.clear()

    def _build_clip(self, raw_bytes, start, end, cfg):
        channels = self._channels
        freq = self._freq
        bytes_per_frame = channels * 2
        total_frames = len(raw_bytes) // bytes_per_frame
        f0 = max(0, int(start * freq))
        f1 = min(total_frames, int(end * freq))
        if f1 - f0 < int(0.02 * freq):
            return None

        seg = array("h")
        seg.frombytes(raw_bytes[f0 * bytes_per_frame:f1 * bytes_per_frame])

        speed = cfg.get("speed", 1.0)
        if abs(speed - 1.0) > 0.01:
            seg = self._resample(seg, channels, speed)

        peak_sample = seg[::8] if len(seg) > 8192 else seg
        peak = max(max(peak_sample), -min(peak_sample))
        if peak < 30:
            peak = max(max(seg), -min(seg))
            if peak < 30:
                return None

        gain = cfg.get("peak", 0.9) * 32767.0 / peak
        cfg_vol = cfg["vol"]
        effective_vol = cfg_vol * gain

        # Only rescale PCM in Python when the source recording is quiet enough to need gain > 1.0
        if effective_vol > 1.0:
            pcm_factor = min(gain, 32766.0 / max(1, max(max(seg), -min(seg))))
            seg = array("h", [int(x * pcm_factor) for x in seg])
            effective_vol = min(1.0, cfg_vol * (gain / max(1e-6, pcm_factor)))

        self._apply_fades(seg, channels, freq, cfg.get("fade_in_ms", 3), cfg.get("fade_ms", 20))
        return (pygame.mixer.Sound(buffer=seg.tobytes()), effective_vol)

    @staticmethod
    def _resample(seg, channels, speed):
        n = len(seg) // channels
        new_n = max(1, int(n / speed))
        if channels == 2:
            out = array("h")
            for j in range(new_n):
                i = min(n - 1, int(j * speed)) * 2
                out.append(seg[i])
                out.append(seg[i + 1])
            return out
        return array("h", [seg[min(n - 1, int(j * speed))] for j in range(new_n)])

    @staticmethod
    def _apply_fades(seg, channels, freq, fade_in_ms, fade_out_ms):
        n = len(seg) // channels
        n_in = min(n // 2, int(freq * fade_in_ms / 1000.0))
        n_out = min(n // 2, int(freq * fade_out_ms / 1000.0))
        for k in range(n_in):
            g = k / n_in
            for c in range(channels):
                idx = k * channels + c
                seg[idx] = int(seg[idx] * g)
        for k in range(n_out):
            g = k / n_out
            q = n - 1 - k
            for c in range(channels):
                idx = q * channels + c
                seg[idx] = int(seg[idx] * g)

    # =========================================================================
    # VOLUMES, PLAYBACK, AND LOOPS
    # =========================================================================

    def apply_volumes(self, master_vol, sfx_vol, music_vol):
        """Apply menu volume settings (0..100)."""
        m = max(0.0, min(1.0, master_vol / 100.0))
        self.sfx_factor = m * max(0.0, min(1.0, sfx_vol / 100.0))
        self.music_factor = m * max(0.0, min(1.0, music_vol / 100.0))
        if self.audio_available:
            for _, (key, vol_mult, channel) in self._loops.items():
                clip = self.sounds.get(key)
                if clip:
                    try:
                        channel.set_volume(clip[0][1] * vol_mult * self.sfx_factor)
                    except Exception:
                        pass
            try:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.set_volume(self.music_factor)
            except Exception:
                pass

    def _pick_variant(self, key):
        variants = self.sounds.get(key)
        if not variants:
            return None
        if len(variants) == 1:
            return variants[0]
        last = self._last_variant.get(key, -1)
        candidates = [i for i in range(len(variants)) if i != last]
        idx = random.choice(candidates)
        self._last_variant[key] = idx
        return variants[idx]

    def _play(self, key, dist_vol=1.0, pan=0.0):
        if not self.audio_available or self.sfx_factor <= 0.003:
            return
        clip = self._pick_variant(key)
        if clip is None:
            return
        sound, rel_vol = clip
        vol = rel_vol * dist_vol * self.sfx_factor
        if vol <= 0.004:
            return
        try:
            channel = sound.play()
            if channel is None:
                return
            if self._channels >= 2 and pan:
                left = vol * (1.0 - max(0.0, pan))
                right = vol * (1.0 + min(0.0, pan))
                channel.set_volume(left, right)
            else:
                channel.set_volume(vol)
        except Exception:
            pass

    def play_ui_sfx(self, sound_key, vol=1.0):
        """Play a non-spatial SFX (UI, pickup, static...) without emitting a monster wave."""
        self._play(sound_key, dist_vol=vol)

    def set_loop(self, name, key, active, vol_mult=1.0, fade_ms=160):
        """Enable/disable (idempotently) a continuous loop on a reserved channel."""
        if not self.audio_available:
            return
        current = self._loops.get(name)
        if active:
            if current is not None and current[0] == key:
                return
            clip = self.sounds.get(key)
            if not clip or self.sfx_factor <= 0.003:
                return
            sound, rel_vol = clip[0]
            try:
                channel = pygame.mixer.Channel(LOOP_CHANNELS[name])
                channel.play(sound, loops=-1, fade_ms=70)
                channel.set_volume(rel_vol * vol_mult * self.sfx_factor)
                self._loops[name] = (key, vol_mult, channel)
            except Exception:
                pass
        elif current is not None:
            try:
                current[2].fadeout(fade_ms)
            except Exception:
                pass
            del self._loops[name]

    def update_spatial_loop(self, name, key, active, source_pos=None, listener_pos=None, max_range=460.0, vol_mult=1.0, fade_ms=140):
        """Continuous loop on a reserved channel with distance attenuation and stereo panning."""
        if not self.audio_available:
            return
        if not active or source_pos is None or listener_pos is None or self.sfx_factor <= 0.003:
            self.set_loop(name, key, False, fade_ms=fade_ms)
            return

        dx = source_pos[0] - listener_pos[0]
        dy = source_pos[1] - listener_pos[1]
        dist = math.hypot(dx, dy)
        if dist >= max_range:
            self.set_loop(name, key, False, fade_ms=fade_ms)
            return

        dist_vol = (1.0 - dist / max_range) ** 1.35
        pan = max(-1.0, min(1.0, dx / 360.0)) * 0.8
        clip = self.sounds.get(key)
        if not clip:
            return

        current = self._loops.get(name)
        if current is None or current[0] != key:
            self.set_loop(name, key, True, vol_mult=vol_mult, fade_ms=fade_ms)
            current = self._loops.get(name)
        if current is None:
            return

        vol = clip[0][1] * vol_mult * dist_vol * self.sfx_factor
        channel = current[2]
        try:
            if self._channels >= 2:
                left = vol * (1.0 - max(0.0, pan))
                right = vol * (1.0 + min(0.0, pan))
                channel.set_volume(left, right)
            else:
                channel.set_volume(vol)
        except Exception:
            pass

    def stop_all_loops(self, fade_ms=120):
        for name in list(self._loops.keys()):
            self.set_loop(name, self._loops[name][0], False, fade_ms=fade_ms)

    def play_music(self, filename, loop=True, fade_ms=800):
        """Stream a music track from assets/sounds/music scaled by music_factor."""
        if not self.audio_available:
            return False
        path = os.path.join(MUSIC_DIR, filename)
        if not os.path.exists(path) and path.lower().endswith(".mp3"):
            ogg_path = path[:-4] + ".ogg"
            if os.path.exists(ogg_path):
                path = ogg_path
        if not os.path.exists(path):
            return False
        if self.current_music == filename and pygame.mixer.music.get_busy():
            return True
        try:
            pygame.mixer.music.load(path)
            pygame.mixer.music.set_volume(self.music_factor)
            pygame.mixer.music.play(-1 if loop else 0, fade_ms=fade_ms)
            self.current_music = filename
            return True
        except Exception:
            return False

    def stop_music(self, fade_ms=600):
        if not self.audio_available:
            return
        try:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.fadeout(fade_ms)
            self.current_music = None
        except Exception:
            pass

    def reset(self):
        self.active_waves.clear()
        self._step_timer = 0.0
        self.stop_all_loops(fade_ms=60)

    def emit_sound(self, sound_type, x, y, origin="PLAYER", listener_pos=None, play_audio=True):
        """Create a physical acoustic wave in the world and play its matching SFX."""
        cfg = self.DEFAULT_RADII.get(sound_type)
        if cfg is None:
            radius, desc, intensity, echo = (180.0, sound_type, 0.5, False)
        else:
            radius, desc, intensity, echo = cfg

        wave = SoundWave(
            x, y, radius, sound_type, desc,
            intensity=intensity, origin=origin, global_echo=echo
        )
        self.active_waves.append(wave)

        if play_audio and self.audio_available:
            audio_key = AUDIO_ALIAS.get(sound_type, sound_type)
            dist_vol = 1.0
            pan = 0.0
            if listener_pos is not None and not echo:
                dx = x - listener_pos[0]
                dy = y - listener_pos[1]
                max_range = AUDIO_RANGE.get(sound_type, 850.0)
                dist = math.hypot(dx, dy)
                if dist >= max_range:
                    return wave
                dist_vol = (1.0 - dist / max_range) ** 1.2
                pan = max(-1.0, min(1.0, dx / 450.0)) * 0.8
            self._play(audio_key, dist_vol, pan)

        return wave

    def update_player_steps(self, dt, player, is_moving):
        """Step cadence: walking (quieter, slower) vs sprinting (louder, faster)."""
        if not is_moving:
            self._step_timer = min(self._step_timer, 0.10)
            return

        self._step_timer -= dt
        if self._step_timer <= 0.0:
            if player.sprinting:
                self._step_timer = 0.31
                self.emit_sound("STEP_SPRINT", player.rect.centerx, player.rect.centery, origin="PLAYER")
            else:
                self._step_timer = 0.50
                self.emit_sound("STEP_WALK", player.rect.centerx, player.rect.centery, origin="PLAYER")

    def update(self, dt):
        for wave in self.active_waves:
            wave.update(dt)
        self.active_waves = [w for w in self.active_waves if w.active]

    def collect_audible_sounds_for_entity(self, entity_pos, game_map):
        """Return new PLAYER-origin sound waves that reach the entity's ears,
        applying mild attenuation if walls lie between the source and entity.
        """
        ex, ey = entity_pos
        heard = []

        for wave in self.active_waves:
            if wave.processed_by_ai or wave.origin != "PLAYER":
                continue

            dist = math.hypot(wave.x - ex, wave.y - ey)
            if wave.global_echo:
                wave.processed_by_ai = True
                heard.append((wave, dist, 1.0))
                continue

            if dist > wave.max_radius:
                continue

            attenuation = 1.0
            if self._has_wall_between((ex, ey), (wave.x, wave.y), game_map):
                attenuation = 0.72

            effective_radius = wave.max_radius * attenuation
            if dist <= effective_radius:
                wave.processed_by_ai = True
                perceived_strength = max(0.15, (1.0 - dist / max(1.0, effective_radius)) * wave.intensity)
                heard.append((wave, dist, round(perceived_strength, 3)))

        return heard

    @staticmethod
    def _has_wall_between(p1, p2, game_map):
        """Fast grid sampling to check if sound passed through walls."""
        x1, y1 = p1
        x2, y2 = p2
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist // (TILE_SIZE * 0.75)))
        grid = game_map.grid
        w_t, h_t = game_map.width_tiles, game_map.height_tiles

        for i in range(1, steps):
            frac = i / steps
            tx = int((x1 + (x2 - x1) * frac) // TILE_SIZE)
            ty = int((y1 + (y2 - y1) * frac) // TILE_SIZE)
            if 0 <= tx < w_t and 0 <= ty < h_t and grid[ty][tx] == 1:
                return True
        return False

    def draw_world_waves(self, surface, camera_offset):
        """Draw subtle acoustic rings on the floor for visual noise feedback."""
        cam_x, cam_y = camera_offset
        for wave in self.active_waves:
            if wave.sound_type == "STEP_WALK":
                continue
            prog = min(1.0, wave.age / max(0.01, wave.visual_duration))
            cur_radius = int(12 + min(wave.max_radius, 360.0) * prog)
            cx = int(wave.x + cam_x)
            cy = int(wave.y + cam_y)

            if wave.global_echo:
                color = (240, 85, 75)
            elif wave.origin == "ENTITY":
                color = (235, 60, 140)
            elif wave.origin == "WORLD":
                color = (150, 150, 165)
            elif wave.intensity >= 0.65:
                color = (235, 175, 75)
            else:
                color = (130, 185, 225)

            width = 2 if prog < 0.55 else 1
            pygame.draw.circle(surface, color, (cx, cy), cur_radius, width=width)
