import array
import math
import random
import pygame
from config import (
    QTE_RADIUS, QTE_NEEDLE_SPEED, QTE_ZONE_WIDTH_DEG,
    QTE_TOTAL_HITS, COLOR_QTE_ZONE, COLOR_QTE_NEEDLE,
    HEARTBEAT_PULSE_SPEED, COLOR_HEART,
)
from world.i18n import t
from world.sprites import SpriteManager


_BLIP_CACHE = {}


def _play_qte_blip(freq=880, duration_ms=90, volume=0.25):
    """Generate and play a short procedural sine-wave blip for QTE hit feedback."""
    try:
        mixer_init = pygame.mixer.get_init()
        if not mixer_init:
            return
        sample_rate, _size, channels = mixer_init
        key = (freq, duration_ms, sample_rate, channels)
        sound = _BLIP_CACHE.get(key)
        if sound is None:
            n_samples = max(1, int(sample_rate * (duration_ms / 1000.0)))
            buf = array.array("h")
            for i in range(n_samples):
                t_sec = i / sample_rate
                env = max(0.0, 1.0 - (i / n_samples))
                val = int(32767 * volume * env * math.sin(2.0 * math.pi * freq * t_sec))
                for _ in range(channels):
                    buf.append(val)
            sound = pygame.mixer.Sound(buffer=buf.tobytes())
            _BLIP_CACHE[key] = sound
        sound.play()
    except Exception:
        pass


class GeneratorMinigame:
    def __init__(self):
        self.active = False
        self.needle_angle = 0.0
        self.zone_start = 0.0
        self.zone_end = 0.0
        self.current_hits = 0
        self.generator_ref = None
        self._txt_cache = {}
        self._roll_new_zone()

    def start(self, generator):
        self.active = True
        self.generator_ref = generator
        self.needle_angle = 0.0
        self.current_hits = 0
        self._roll_new_zone()

    def _roll_new_zone(self):
        self.zone_start = random.uniform(45.0, 315.0)
        self.zone_end = self.zone_start + QTE_ZONE_WIDTH_DEG

    def update(self, dt):
        if not self.active:
            return None
        self.needle_angle = (self.needle_angle + QTE_NEEDLE_SPEED * dt) % 360.0

    def attempt_hit(self):
        if not self.active:
            return None
        if self.zone_start <= self.needle_angle <= self.zone_end:
            self.current_hits += 1
            if self.current_hits >= QTE_TOTAL_HITS:
                self.active = False
                if self.generator_ref:
                    self.generator_ref.turn_on()
                _play_qte_blip(1120, 140)
                return "COMPLETED"
            else:
                self._roll_new_zone()
                _play_qte_blip(880, 90)
                return "HIT"
        else:
            self.active = False
            return "FAIL"

    def draw(self, surface, font, key_label="SPACE"):
        if not self.active:
            return

        sw, sh = surface.get_size()
        cx = sw // 2
        cy = sh // 2

        pygame.draw.circle(surface, (25, 28, 35), (cx, cy), QTE_RADIUS + 10)
        pygame.draw.circle(surface, (70, 75, 90), (cx, cy), QTE_RADIUS + 10, width=3)
        pygame.draw.circle(surface, (40, 44, 55), (cx, cy), QTE_RADIUS, width=8)

        steps = 20
        arc_points = []
        for i in range(steps + 1):
            deg = self.zone_start + (self.zone_end - self.zone_start) * (i / steps)
            rad = math.radians(deg)
            px = cx + math.cos(rad) * (QTE_RADIUS - 4)
            py = cy + math.sin(rad) * (QTE_RADIUS - 4)
            arc_points.append((px, py))

        if len(arc_points) > 1:
            pygame.draw.lines(surface, COLOR_QTE_ZONE, False, arc_points, width=8)

        needle_rad = math.radians(self.needle_angle)
        tip_x = cx + math.cos(needle_rad) * (QTE_RADIUS + 4)
        tip_y = cy + math.sin(needle_rad) * (QTE_RADIUS + 4)
        pygame.draw.line(surface, COLOR_QTE_NEEDLE, (cx, cy), (tip_x, tip_y), width=3)
        pygame.draw.circle(surface, (220, 220, 220), (cx, cy), 5)

        bar_txt = t("mg.acertos", cur=self.current_hits, tot=QTE_TOTAL_HITS)
        bar_key = (id(font), bar_txt)
        if bar_key not in self._txt_cache:
            self._txt_cache[bar_key] = font.render(bar_txt, True, (240, 240, 240))
        bar_surf = self._txt_cache[bar_key]
        surface.blit(bar_surf, (cx - bar_surf.get_width() // 2, cy + QTE_RADIUS + 22))

        hit_txt = t("mg.acertar", tecla=key_label)
        hit_key = (id(font), hit_txt)
        if hit_key not in self._txt_cache:
            self._txt_cache[hit_key] = font.render(hit_txt, True, (180, 185, 200))
        hint_surf = self._txt_cache[hit_key]
        surface.blit(hint_surf, (cx - hint_surf.get_width() // 2, cy - QTE_RADIUS - 32))


class HeartbeatMinigame:
    """Panic heartbeat rhythm minigame inside a locker."""

    def __init__(self):
        self.active = False
        self.locker_ref = None
        self.progress = 0.0
        self.time_limit = 5.0
        self.time_remaining = 5.0
        self.wave_x = 0.0
        self.zone_pos = 0.5
        self.zone_width = 0.24
        self.zone_speed = 0.55
        self.zone_dir = 1.0
        self._warn_cache = None
        self._warn_surf = None

    def start(self, locker):
        self.active = True
        self.locker_ref = locker
        self.progress = 0.0
        self.time_remaining = self.time_limit
        self.wave_x = 0.0
        self.zone_pos = random.uniform(0.15, 0.60)
        self.zone_speed = 0.55
        self.zone_dir = random.choice((-1.0, 1.0))

    def update(self, dt):
        if not self.active:
            return None

        self.time_remaining -= dt
        self.wave_x += HEARTBEAT_PULSE_SPEED * dt

        # Move the green calm zone smoothly back and forth
        self.zone_pos += self.zone_dir * self.zone_speed * dt
        max_pos = 1.0 - self.zone_width - 0.04
        if self.zone_pos <= 0.04:
            self.zone_pos = 0.04
            self.zone_dir = 1.0
        elif self.zone_pos >= max_pos:
            self.zone_pos = max_pos
            self.zone_dir = -1.0

        if self.time_remaining <= 0:
            self.active = False
            return "EJECTED"
        return None

    def attempt_breathe(self):
        """Return 'CALMED', 'GOOD_RHYTHM', or 'EJECTED'."""
        if not self.active:
            return None

        marker_norm = (math.sin(self.wave_x) + 1.0) / 2.0
        if self.zone_pos <= marker_norm <= (self.zone_pos + self.zone_width):
            self.progress += 34.0
            if self.progress >= 100.0:
                self.active = False
                _play_qte_blip(1180, 140)
                return "CALMED"
            self.time_remaining = self.time_limit
            self.zone_pos = random.uniform(0.08, 1.0 - self.zone_width - 0.08)
            self.zone_speed = min(0.95, self.zone_speed + 0.12)
            _play_qte_blip(920, 90)
            return "GOOD_RHYTHM"
        else:
            self.active = False
            return "EJECTED"

    def draw(self, surface, font, key_label="SPACE"):
        if not self.active:
            return

        sw, sh = surface.get_size()
        cx = sw // 2
        cy = sh // 2 + 80
        box_w = 300
        box_h = 70
        bg_rect = pygame.Rect(cx - box_w // 2, cy - box_h // 2, box_w, box_h)

        pygame.draw.rect(surface, (15, 20, 22), bg_rect, border_radius=6)
        pygame.draw.rect(surface, COLOR_HEART, bg_rect, width=2, border_radius=6)

        track_x = bg_rect.x + 15
        track_w = box_w - 30
        sine = (math.sin(self.wave_x) + 1.0) / 2.0
        marker_x = track_x + int(sine * track_w)

        calm_x = track_x + int(self.zone_pos * track_w)
        calm_w = max(18, int(self.zone_width * track_w))
        calm_zone = pygame.Rect(calm_x, bg_rect.y + 12, calm_w, box_h - 24)
        pygame.draw.rect(surface, (40, 140, 80), calm_zone, border_radius=4)

        pygame.draw.line(surface, (255, 255, 255), (marker_x, bg_rect.y + 10), (marker_x, bg_rect.bottom - 10), width=4)

        # Countdown timer bar above the box
        t_ratio = max(0.0, min(1.0, self.time_remaining / self.time_limit))
        t_color = (235, 190, 50) if t_ratio > 0.35 else (235, 60, 60)
        t_rect = pygame.Rect(track_x, bg_rect.y - 8, int(t_ratio * track_w), 4)
        pygame.draw.rect(surface, t_color, t_rect, border_radius=2)

        warn_str = t("mg.calma", tecla=key_label)
        if self._warn_cache != warn_str:
            self._warn_cache = warn_str
            self._warn_surf = font.render(warn_str, True, (240, 240, 240))
        surface.blit(self._warn_surf, (cx - self._warn_surf.get_width() // 2, bg_rect.y - 30))

        bar_rect = pygame.Rect(track_x, bg_rect.bottom + 8, int((self.progress / 100.0) * track_w), 6)
        pygame.draw.rect(surface, (80, 210, 130), bar_rect, border_radius=3)


class LockerStealthMinigame:
    """First-Person Locker Evasion Minigame:
    When the Monster sees the player enter a locker, it peers through the slats
    from 7 possible positions (Top L/M/R, Center, Bottom L/M/R).
    - Move the MOUSE to lean and dodge the monster's gaze.
    - Includes Fade-In -> 5 peeks -> Retreat + Fade-Out (victory) or Door Rip -> Game Over (defeat).
    """

    PEEK_POSITIONS = (
        ("TOP_LEFT", -1.0, -1.0),
        ("TOP_MID", 0.0, -1.0),
        ("TOP_RIGHT", 1.0, -1.0),
        ("CENTER", 0.0, 0.0),
        ("BOT_LEFT", -1.0, 1.0),
        ("BOT_MID", 0.0, 1.0),
        ("BOT_RIGHT", 1.0, 1.0),
    )

    def __init__(self):
        self.active = False
        self.locker_ref = None
        self.phase = "INACTIVE"  # FADE_IN -> ACTIVE -> ANIM_SUCCESS -> FADE_OUT | ANIM_FAIL
        self.phase_timer = 0.0
        self.fade_alpha = 0.0

        self.lean_x = 0.0
        self.lean_y = 0.0

        self.total_peeks = 5
        self.current_peek = 0
        self.current_pos = self.PEEK_POSITIONS[3]
        self.origin_pos = self.PEEK_POSITIONS[3]
        self.monster_nx = 0.0
        self.monster_ny = 0.0

        self.peek_timer = 0.0
        self.eye_transition_dur = 0.42
        self.active_peek_dur = 1.65
        self.exposure = 0.0  # 0.0..1.0 (1.0 = spotted and caught)
        self.being_seen = False

        self.door_open_anim = 0.0
        self.monster_retreat_anim = 0.0
        self.grunt_event = False
        self._txt_cache = {}

    def start(self, locker):
        self.active = True
        self.locker_ref = locker
        self.phase = "FADE_IN"
        self.phase_timer = 0.0
        self.fade_alpha = 255.0

        self.lean_x = 0.0
        self.lean_y = 0.0
        self.total_peeks = 5
        self.current_peek = 1
        self.exposure = 0.0
        self.being_seen = False
        self.door_open_anim = 0.0
        self.monster_retreat_anim = 0.0

        self.origin_pos = self.PEEK_POSITIONS[3]
        self.current_pos = random.choice(self.PEEK_POSITIONS)
        self.monster_nx = self.current_pos[1]
        self.monster_ny = self.current_pos[2]
        self.peek_timer = 0.0
        self.grunt_event = True
        self._swap_fade = 0.0
        self._swap_dir = 0
        self._pending_pos = None

    def cancel(self):
        self.active = False
        self.locker_ref = None
        self.phase = "INACTIVE"

    def _roll_next_peek(self):
        candidates = [p for p in self.PEEK_POSITIONS if p[0] != self.current_pos[0]]
        self.origin_pos = self.current_pos
        self._pending_pos = random.choice(candidates)
        self._swap_dir = 1
        self.current_peek += 1
        self.peek_timer = 0.0
        self.grunt_event = True

    def consume_grunt_event(self):
        if self.grunt_event:
            self.grunt_event = False
            return True
        return False

    def _is_dodging_gaze(self):
        _, gx, gy = self.current_pos
        if gx == 0.0 and gy == 0.0:
            return math.hypot(self.lean_x, self.lean_y) >= 0.48
        if gx != 0.0 and gy != 0.0:
            return math.hypot(self.lean_x - gx, self.lean_y - gy) >= 1.50
        return math.hypot(self.lean_x - gx, self.lean_y - gy) >= 1.22

    def update(self, dt, mouse_pos=(400, 300), screen_size=(800, 600)):
        """Update locker animations and logic. Returns 'CAUGHT', 'SURVIVED', or None."""
        if not self.active:
            return None

        sw, sh = screen_size
        target_lx = max(-1.0, min(1.0, (mouse_pos[0] - sw * 0.5) / max(1.0, sw * 0.34)))
        target_ly = max(-1.0, min(1.0, (mouse_pos[1] - sh * 0.5) / max(1.0, sh * 0.34)))
        smooth = min(1.0, 10.5 * dt)
        self.lean_x += (target_lx - self.lean_x) * smooth
        self.lean_y += (target_ly - self.lean_y) * smooth

        if self.phase == "FADE_IN":
            self.phase_timer += dt
            self.fade_alpha = max(0.0, 255.0 * (1.0 - self.phase_timer / 0.42))
            if self.phase_timer >= 0.42:
                self.fade_alpha = 0.0
                self.phase = "ACTIVE"
                self.phase_timer = 0.0
        elif self._swap_dir == 1:
            self._swap_fade = min(1.0, self._swap_fade + dt / 0.22)
            self.fade_alpha = self._swap_fade * 255.0
            if self._swap_fade >= 1.0 and self._pending_pos is not None:
                self.current_pos = self._pending_pos
                self.origin_pos = self.current_pos
                self.monster_nx = self.current_pos[1]
                self.monster_ny = self.current_pos[2]
                self.peek_timer = self.eye_transition_dur
                self._pending_pos = None
                self._swap_dir = -1
        elif self._swap_dir == -1:
            self._swap_fade = max(0.0, self._swap_fade - dt / 0.22)
            self.fade_alpha = self._swap_fade * 255.0
            if self._swap_fade <= 0.0:
                self._swap_dir = 0

        elif self.phase == "ACTIVE":
            self.peek_timer += dt
            if self.peek_timer < self.eye_transition_dur:
                frac = self.peek_timer / self.eye_transition_dur
                smooth_f = frac * frac * (3.0 - 2.0 * frac)
                self.monster_nx = self.origin_pos[1] + (self.current_pos[1] - self.origin_pos[1]) * smooth_f
                self.monster_ny = self.origin_pos[2] + (self.current_pos[2] - self.origin_pos[2]) * smooth_f
                self.being_seen = False
                self.exposure = max(0.0, self.exposure - 0.25 * dt)
            else:
                self.monster_nx = self.current_pos[1]
                self.monster_ny = self.current_pos[2]
                dodged = self._is_dodging_gaze()
                self.being_seen = not dodged

                if self.being_seen:
                    self.exposure = min(1.0, self.exposure + 0.90 * dt)
                    if self.exposure >= 1.0:
                        self.phase = "ANIM_FAIL"
                        self.phase_timer = 0.0
                        self.door_open_anim = 0.0
                        return None
                else:
                    self.exposure = max(0.0, self.exposure - 0.52 * dt)

                if self.peek_timer >= (self.eye_transition_dur + self.active_peek_dur):
                    if self.current_peek >= self.total_peeks:
                        self.phase = "ANIM_SUCCESS"
                        self.phase_timer = 0.0
                        self.being_seen = False
                    else:
                        self._roll_next_peek()

        elif self.phase == "ANIM_SUCCESS":
            self.phase_timer += dt
            self.monster_retreat_anim = min(1.0, self.phase_timer / 1.05)
            if self.phase_timer >= 1.05:
                self.phase = "FADE_OUT"
                self.phase_timer = 0.0

        elif self.phase == "FADE_OUT":
            self.phase_timer += dt
            self.fade_alpha = min(255.0, 255.0 * (self.phase_timer / 0.42))
            if self.phase_timer >= 0.42:
                self.active = False
                self.phase = "INACTIVE"
                return "SURVIVED"

        elif self.phase == "ANIM_FAIL":
            self.phase_timer += dt
            self.door_open_anim = min(1.0, self.phase_timer / 0.72)
            if self.phase_timer >= 0.90:
                self.active = False
                self.phase = "INACTIVE"
                return "CAUGHT"

        return None

    def _txt(self, font, text, color):
        key = (id(font), text, color)
        surf = self._txt_cache.get(key)
        if surf is None:
            if len(self._txt_cache) >= 48:
                self._txt_cache.clear()
            surf = font.render(text, True, color)
            self._txt_cache[key] = surf
        return surf

    def draw(self, surface, font):
        if not self.active:
            return

        sw, sh = surface.get_size()
        cx, cy = sw // 2, sh // 2

        # 1. Dark corridor backdrop seen through locker slats
        surface.fill((12, 13, 18))

        # Camera parallax when leaning inside the locker
        par_x = -int(self.lean_x * 46)
        par_y = -int(self.lean_y * 34)

        # 2. Monster body and eyes outside
        retreat_scale = 1.0 - 0.58 * self.monster_retreat_anim
        attack_scale = 1.0 + 1.35 * self.door_open_anim
        final_scale = retreat_scale * attack_scale

        if final_scale > 0.15:
            exit_offset_x = int(self.monster_retreat_anim * 140)
            mx = cx + int(self.monster_nx * (sw * 0.22)) + par_x + exit_offset_x
            my = cy + int(self.monster_ny * (sh * 0.22)) + par_y

            pos_key = self.current_pos[0]
            face_raw = SpriteManager.get_character_sprite("monstro", f"qte_{pos_key}.png")
            if face_raw is None:
                face_raw = SpriteManager.get_character_sprite("monstro", "monstro_qte_rosto.png")
            if face_raw is not None:
                rw, rh = face_raw.get_size()
                face_h = max(48, int(sh * 0.92 * final_scale))
                face_w = max(36, int(rw * (face_h / max(1, rh))))
                face_surf = pygame.transform.smoothscale(face_raw, (face_w, face_h))
                if self.monster_retreat_anim > 0.05:
                    face_surf = face_surf.copy()
                    face_surf.set_alpha(max(80, int(255 * (1.0 - 0.6 * self.monster_retreat_anim))))
                draw_x = mx - face_w // 2
                draw_y = sh + 14 - face_h + (par_y // 2)
                surface.blit(face_surf, (draw_x, draw_y))
            else:
                head_size = int(170 * final_scale)
                monster_rect = pygame.Rect(mx - head_size // 2, my - head_size // 2, head_size, head_size)

                color_intensity = max(0.35, 1.0 - 0.6 * self.monster_retreat_anim)
                body_color = (int(195 * color_intensity), int(34 * color_intensity), int(62 * color_intensity))
                pygame.draw.rect(surface, body_color, monster_rect, border_radius=10)
                pygame.draw.rect(surface, (110, 20, 35), monster_rect, width=3, border_radius=10)

                eye_radius = max(4, int(18 * final_scale))
                eye_sep = int(38 * final_scale)
                eye_color = (255, 238, 110) if self.being_seen or self.phase == "ANIM_FAIL" else (235, 200, 75)
                for ox in (mx - eye_sep, mx + eye_sep):
                    pygame.draw.circle(surface, eye_color, (ox, my - int(10 * final_scale)), eye_radius)
                    pygame.draw.circle(surface, (255, 255, 220), (ox, my - int(10 * final_scale)), max(2, eye_radius // 3))

        # 3. Locker door slats (rips open outward during ANIM_FAIL)
        open_px = int((self.door_open_anim ** 1.4) * (sw * 0.55))
        if open_px < sw * 0.52:
            door_raw = SpriteManager.get_structure_sprite("armario_qte_porta.png")
            if door_raw is not None:
                cache_key = (sw, sh)
                if getattr(self, "_door_cache_key", None) != cache_key:
                    self._door_cache_key = cache_key
                    self._door_scaled = pygame.transform.smoothscale(door_raw, (sw + 64, sh + 48))
                door_surf = self._door_scaled
                dx_base = -32 + (par_x // 4)
                dy_base = -24 + (par_y // 4)
                if open_px <= 0:
                    surface.blit(door_surf, (dx_base, dy_base))
                else:
                    half_w = door_surf.get_width() // 2
                    full_h = door_surf.get_height()
                    surface.blit(door_surf, (dx_base - open_px, dy_base), area=pygame.Rect(0, 0, half_w, full_h))
                    surface.blit(door_surf, (dx_base + half_w + open_px, dy_base), area=pygame.Rect(half_w, 0, door_surf.get_width() - half_w, full_h))
            else:
                num_slats = 7
                v_margin = 56
                usable_h = sh - v_margin * 2
                step_y = usable_h // num_slats
                slat_h = max(18, int(step_y * 0.42))

                door_left = 48 - open_px
                door_right = sw - 48 + open_px

                pygame.draw.rect(surface, (20, 23, 28), (0, 0, max(0, door_left), sh))
                pygame.draw.rect(surface, (20, 23, 28), (min(sw, door_right), 0, sw, sh))
                pygame.draw.rect(surface, (20, 23, 28), (0, 0, sw, v_margin))
                pygame.draw.rect(surface, (20, 23, 28), (0, sh - v_margin, sw, v_margin))

                bar_w = max(0, (sw - 96) - open_px)
                bar_x = 48 - open_px // 2
                for i in range(num_slats + 1):
                    ry = v_margin + i * step_y - (step_y - slat_h) // 2 + (par_y // 3)
                    if bar_w > 0:
                        bar_r = pygame.Rect(bar_x, ry, bar_w, step_y - slat_h)
                        pygame.draw.rect(surface, (28, 32, 39), bar_r)
                        pygame.draw.rect(surface, (48, 54, 65), bar_r, width=1)

                if bar_w > 20:
                    col_x = cx + (par_x // 3) - 10 - open_px // 4
                    pygame.draw.rect(surface, (24, 28, 34), (col_x, v_margin, 20, usable_h))
                    pygame.draw.rect(surface, (45, 50, 60), (col_x, v_margin, 20, usable_h), width=1)

        # 4. Gaze exposure warning border + posture indicator
        if self.exposure > 0.04 and self.phase == "ACTIVE":
            danger_alpha = int(min(180, self.exposure * 175))
            danger_border = pygame.Surface((sw, sh), pygame.SRCALPHA)
            thickness = 14 + int(self.exposure * 18)
            pygame.draw.rect(danger_border, (220, 25, 45, danger_alpha), (0, 0, sw, sh), width=thickness)
            surface.blit(danger_border, (0, 0))

        if self.phase == "ACTIVE":
            hint = self._txt(font, t("mg.desviar_olhar"), (220, 225, 235))
            surface.blit(hint, (cx - hint.get_width() // 2, 18))

        # 5. Fade-In / Fade-Out overlay
        if self.fade_alpha > 0.0:
            fade_surf = pygame.Surface((sw, sh))
            fade_surf.fill((0, 0, 0))
            fade_surf.set_alpha(int(self.fade_alpha))
            surface.blit(fade_surf, (0, 0))
